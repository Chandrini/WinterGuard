"""Local versioned incident, session, audit, outbox and simulation store (Member 3 ownership).

Local demonstration only. Sessions are issued server-side from the synthetic
operator registry as a stand-in for a deployment identity provider; this is not
production authentication.
"""
from contextlib import contextmanager
from copy import deepcopy
from dataclasses import dataclass, is_dataclass, replace
from datetime import datetime, timedelta, timezone
from enum import Enum
import hashlib
import hmac
import json
from math import isfinite
import secrets
from threading import Lock, RLock
from typing import Any, Callable

from .limits import AuditError, CapacityError, MAX_RECORD_BYTES, encoded_size, within_limits
from physics.data import DataClass, UnavailableResult
from physics.network.operations import config as load_operations_config
from physics.network.partial import (
    CapabilityMatrix,
    PartialFacility,
    SyntheticRegressionFacility,
    assess_capabilities,
    build_hansville_partial_facility,
    build_synthetic_regression_facility,
)

DEFAULT_SESSION_TTL_S = 900
GENESIS_HASH = "0" * 64


def to_json_safe(obj: Any) -> Any:
    """Serialize Phase 2 dataclasses, enums, UnavailableResult, and proxies cleanly to JSON."""
    if isinstance(obj, float) and not isfinite(obj):
        return None  # Failed-step sentinels are not measurements or valid JSON numbers.
    if isinstance(obj, Enum):
        return obj.value  # before str: str-based enums must serialize to their plain value
    if obj is None or isinstance(obj, (bool, int, float, str)):
        return obj
    if isinstance(obj, UnavailableResult):
        return {
            "status": "UNAVAILABLE",
            "subject": obj.subject,
            "reason": obj.reason,
            "missing_fields": list(obj.missing_fields),
            "required_documents": list(obj.required_documents),
        }
    if is_dataclass(obj):
        return {k: to_json_safe(getattr(obj, k)) for k in obj.__dataclass_fields__}
    if hasattr(obj, "items"):
        return {str(k): to_json_safe(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple, set, frozenset)):
        return [to_json_safe(x) for x in obj]
    if isinstance(obj, datetime):
        return obj.isoformat()
    return str(obj)


def utc_text(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_utc(text: str) -> datetime:
    return datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


@dataclass(frozen=True)
class ActorSession:
    """Server-issued session identity. Only objects matching an active issued session authenticate."""

    subject: str
    department: str
    sectors: tuple[str, ...]
    authenticated: bool = True
    expired: bool = False
    is_human: bool = True
    session_id: str = ""


@dataclass
class IncidentRecord:
    """Versioned incident record kept separate from simulation flags."""

    incident_id: str
    asset_id: str
    sensor_id: str
    department: str
    lead_sector: str
    sectors: tuple[str, ...]
    owner: str
    state: str
    version: int
    opened_at: str
    run_id: str
    variant: str
    reason: str
    synthetic_fixture: bool
    inspection_ref: str | None = None
    review_snapshot: dict | None = None


class SessionManager:
    """Issue, verify, expire and revoke local sessions bound to the operator registry."""

    def __init__(self, store: "LocalStore", ttl_s: int = DEFAULT_SESSION_TTL_S):
        self._store = store
        self.ttl_s = int(ttl_s)
        self._by_id: dict[str, dict] = {}
        self._by_token_hash: dict[str, str] = {}

    @staticmethod
    def _hash(token: str) -> str:
        return hashlib.sha256(token.encode("utf-8")).hexdigest()

    def _registry_identity(self, subject: str) -> tuple[str, tuple[str, ...]]:
        roles = [(d, s) for (d, s), subj in self._store.roster.items() if subj == subject]
        if not roles:
            raise ValueError(f"subject {subject!r} holds no rostered role; session not issued")
        departments = {d for d, _ in roles}
        if len(departments) != 1:
            raise ValueError(f"subject {subject!r} has ambiguous departments {sorted(departments)}")
        department = departments.pop()
        sectors = {s for _, s in roles}
        if "*" in sectors:
            sectors = set(self._store.ops_config["sectors"])
        return department, tuple(sorted(sectors))

    @contextmanager
    def _transaction(self):
        with self._store.transaction():
            old = self._by_id, self._by_token_hash
            try:
                self._by_id = self._by_id.copy()
                self._by_token_hash = self._by_token_hash.copy()
                yield
            except BaseException:
                self._by_id, self._by_token_hash = old
                raise

    def deny_issuance(self, category='INVALID_CREDENTIALS'):
        """Trusted adapter hook for a negative identity decision, never a password API."""
        if category not in ('INVALID_CREDENTIALS', 'DISABLED', 'ROSTER_DENIED'):
            raise ValueError('unsupported category')
        if self._store.authentication_failure(category):
            raise CapacityError('authentication rate limited')
        raise ValueError('authentication failed')

    def issue(self, subject: str, *, is_human: bool = True, ttl_s: int | None = None) -> tuple[str, ActorSession]:
        """Issue a session for a currently rostered subject. Returns (bearer token, actor)."""
        with self._transaction():
            try:
                department, sectors = self._registry_identity(subject)
            except ValueError:
                self.deny_issuance('ROSTER_DENIED')
            for sid, row in list(self._by_id.items()):
                if row['revoked'] or self._store.now() >= row['expires_at']:
                    del self._by_token_hash[row['token_hash']]
                    del self._by_id[sid]
            if len(self._by_id) >= self._store.max_sessions:
                raise CapacityError('session capacity')
            session_id = secrets.token_hex(16)
            token = secrets.token_urlsafe(32)
            now = self._store.now()
            actor = ActorSession(subject=subject, department=department, sectors=sectors,
                                 is_human=bool(is_human), session_id=session_id)
            self._by_id[session_id] = {
                "actor": actor,
                "token_hash": self._hash(token),
                "issued_at": now,
                "expires_at": now + timedelta(seconds=self.ttl_s if ttl_s is None else int(ttl_s)),
                "revoked": False,
            }
            self._by_token_hash[self._hash(token)] = session_id
            self._store.audit("SESSION_ISSUED", subject, {"is_human": bool(is_human)})
            return token, actor

    def check(self, actor) -> str:
        """Return 'ok', 'unauthenticated' or 'expired' for an actor object."""
        with self._store.lock:
            return self._check(actor)

    def _check(self, actor):
        if not isinstance(actor, ActorSession) or not actor.session_id:
            return "unauthenticated"
        record = self._by_id.get(actor.session_id)
        if record is None or record["revoked"]:
            return "unauthenticated"
        if replace(actor, expired=False) != record["actor"] or actor.authenticated is not True:
            return "unauthenticated"  # forged or altered identity claims
        if actor.expired or self._store.now() >= record["expires_at"]:
            return "expired"
        return "ok"

    def resolve_token(self, token: str) -> ActorSession | None:
        with self._store.lock:
            return self._resolve(token)

    def _resolve(self, token):
        if not isinstance(token, str) or not token or len(token) > 256:
            return None
        token_hash = self._hash(token)
        session_id = self._by_token_hash.get(token_hash)
        if session_id is None:
            return None
        record = self._by_id[session_id]
        if not hmac.compare_digest(record["token_hash"], token_hash):
            return None
        return record["actor"]

    def revoke(self, session_id: str, *, by: str | None = None) -> bool:
        with self._transaction():
            record = self._by_id.get(session_id)
            if record is None or record["revoked"]:
                return False
            self._by_id[session_id] = dict(record, revoked=True)
            self._store.audit("SESSION_REVOKED", by, {"subject": record['actor'].subject})
            return True


class LocalStore:
    """In-memory versioned store for incidents, deduplication, weather episodes, sessions and runs."""

    def __init__(
        self,
        *,
        clock: Callable[[], datetime] | None = None,
        max_observations: int = 10_000,
        max_operations: int = 10_000,
        max_audit_records: int = 100_000,
        max_clock_skew_s: int = 300,
        max_sessions: int = 512,
        max_outbox: int = 20_000,
        max_incidents: int = 10_000,
        max_weather: int = 1000,
        security_capacity: int = 2048,
        failure_limit: int = 30,
    ):
        self.lock = RLock()
        self.simulation_lock = Lock()
        self.clock = clock or (lambda: datetime.now(timezone.utc))
        self.max_observations = int(max_observations)
        self.max_operations = int(max_operations)
        self.max_audit_records = int(max_audit_records)
        self.max_clock_skew_s = int(max_clock_skew_s)
        self.max_sessions = max_sessions
        self.max_outbox = max_outbox
        self.max_incidents = max_incidents
        self.max_weather = max_weather
        if security_capacity < 1 or failure_limit < 1:
            raise ValueError('security limits must be positive')
        self.security_capacity = security_capacity
        self.failure_limit = failure_limit
        self.security_log = []
        self.security_anchor = GENESIS_HASH
        self.security_evictions = 0
        self._failure_times = []
        self.suppressed_failures = 0
        self.ops_config = load_operations_config()
        self.roster = {
            (r["department"], r["sector"]): r["subject"]
            for r in self.ops_config["operator_roles"]["assignments"]
        }
        self.duty_subject = self.ops_config["alert_routing"]["fallback"]
        self.hansville: PartialFacility = build_hansville_partial_facility()
        self.hansville_matrix: CapabilityMatrix = assess_capabilities(self.hansville)
        self.synthetic: SyntheticRegressionFacility = build_synthetic_regression_facility()

        self.seen_observations: dict[tuple[str, str, str, int], dict] = {}
        self.latest_by_sensor: dict[tuple[str, str, str], dict] = {}
        self.latest_by_stream: dict[tuple[str, str, str], tuple[int, str]] = {}
        self.incidents: dict[str, IncidentRecord] = {}
        self.outbox: list[dict] = []
        self.audit_log: list[dict] = []
        self.weather_episodes: dict[str, dict] = {}
        self.active_weather_id: str | None = None
        self.operation_ids: dict[tuple[str, str], dict] = {}
        self.sim_idempotency: dict[tuple[str, str], tuple[dict, str]] = {}
        self.simulation_runs: dict[str, dict] = {}
        self.simulation_times: dict[str, list[datetime]] = {}
        self.reports: dict[str, dict] = {}
        self.sessions = SessionManager(self)

    def now(self) -> datetime:
        moment = self.clock()
        if moment.tzinfo is None:
            raise ValueError("store clock must return timezone-aware UTC datetimes")
        return moment.astimezone(timezone.utc)

    @property
    def current_duty_subject(self) -> str:
        return self.roster.get(("supervision", "*"), self.duty_subject)

    @contextmanager
    def transaction(self, *maps):
        """Serialized undo boundary. Rows are replace-only, lists append-only.

        Only touched indexes are copied. Never copy physics histories or the
        audit chain. All readers use this same lock. No I/O inside commit.
        """
        with self.lock:
            old = {key: getattr(self, key) for key in maps}
            weather = self.active_weather_id
            out, seq = len(self.outbox), len(self.audit_log)
            try:
                for key, mapping in old.items():
                    setattr(self, key, mapping.copy())
                yield
                if len(self.outbox) > self.max_outbox or len(self.incidents) > self.max_incidents:
                    raise CapacityError('incident delivery capacity')
                if len(self.weather_episodes) > self.max_weather:
                    raise CapacityError('weather capacity')
                if len(self.operation_ids) > self.max_operations or len(self.seen_observations) > self.max_observations:
                    raise CapacityError('deduplication capacity')
            except BaseException:
                for key, mapping in old.items():
                    setattr(self, key, mapping)
                self.active_weather_id = weather
                del self.outbox[out:]
                del self.audit_log[seq:]
                raise

    def audit(self, event, actor, detail):
        """A missing append (even a silent writer failure) aborts commit."""
        with self.lock:
            seq = len(self.audit_log)
            previous = self.audit_log[-1]['hash'] if seq else GENESIS_HASH
            try:
                self.record_audit(event, actor, detail)
                if len(self.audit_log) != seq + 1:
                    raise AuditError('missing append')
                record = self.audit_log[-1]
                if (record['seq'] != seq or record['prev_hash'] != previous or record['event'] != event
                        or record['actor'] != actor or record['detail'] != to_json_safe(detail)
                        or record['hash'] != _audit_hash(record)):
                    raise AuditError('invalid append')
            except BaseException as exc:
                del self.audit_log[seq:]
                if isinstance(exc, CapacityError) or not isinstance(exc, Exception):
                    raise
                raise AuditError('audit unavailable') from exc

    def authentication_failure(self, category):
        """Private bounded chain distinct from non-evictable business history.

        No caller-supplied identity, request data, credentials or session IDs.
        One overflow marker per continuous burst; subsequent denials counted.
        """
        if category not in {'INVALID_SESSION', 'EXPIRED', 'INVALID_CREDENTIALS', 'DISABLED', 'ROSTER_DENIED'}:
            raise ValueError('invalid failure category')
        with self.lock:
            now = self.now()
            recent = [t for t in self._failure_times if (now - t).total_seconds() < 60]
            limited = len(recent) >= self.failure_limit
            if limited and self.security_log and self.security_log[-1]['category'] == 'RATE_LIMITED':
                self.suppressed_failures += 1
                return True
            history = self.security_log
            record = dict(seq=self.security_evictions + len(history), at=utc_text(now),
                          event='AUTHENTICATION_FAILED', outcome='DENIED',
                          category='RATE_LIMITED' if limited else category,
                          correlation=secrets.token_hex(12),
                          prev_hash=history[-1]['hash'] if history else self.security_anchor)
            try:
                record['hash'] = _audit_hash(record)
                updated = history + [record]
                if len(updated) > self.security_capacity:
                    self.security_anchor = updated.pop(0)['hash']
                    self.security_evictions += 1
                self.security_log = updated
            except Exception as exc:
                raise AuditError('security audit unavailable') from exc
            if not limited:
                recent.append(now)
            self._failure_times = recent
            return limited

    def verify_security_chain(self):
        with self.lock:
            previous = self.security_anchor
            for i, row in enumerate(self.security_log, self.security_evictions):
                if row.get('seq') != i or row.get('prev_hash') != previous or row.get('hash') != _audit_hash(row):
                    return False, i
                previous = row['hash']
            return True, None

    def record_audit(self, event: str, actor: str | None, detail: dict) -> None:
        """Append a hash-chained audit record (tamper-evident, not tamper-proof)."""
        with self.lock:
            if len(self.audit_log) >= self.max_audit_records:
                raise CapacityError("audit store capacity reached; refusing unaudited mutation")
            if not within_limits(detail) or encoded_size(detail) > MAX_RECORD_BYTES:
                raise CapacityError('audit detail limit')
            prev_hash = self.audit_log[-1]["hash"] if self.audit_log else GENESIS_HASH
            record = {
                "seq": len(self.audit_log),
                "at": utc_text(self.now()),
                "event": event,
                "actor": actor,
                "detail": deepcopy(to_json_safe(detail)),
                "prev_hash": prev_hash,
            }
            record["hash"] = _audit_hash(record)
            if encoded_size(record) > MAX_RECORD_BYTES:
                raise CapacityError('audit record limit')
            self.audit_log.append(record)

    def verify_audit_chain(self) -> tuple[bool, int | None]:
        """Recompute the chain; return (intact, first_bad_seq)."""
        with self.lock:
            return self._verify_audit_chain()

    def _verify_audit_chain(self):
        prev = GENESIS_HASH
        for index, record in enumerate(self.audit_log):
            body = {k: v for k, v in record.items() if k != "hash"}
            if record.get("seq") != index or record.get("prev_hash") != prev or _audit_hash(body) != record.get("hash"):
                return False, index
            prev = record["hash"]
        return True, None

    def resolve_owner_and_recipients(self, asset_id: str, department: str) -> tuple[str, str, tuple[str, ...], tuple[str, ...]]:
        assets = self.ops_config["asset_registry"]
        target = assets[asset_id]
        lead = target["lead"]
        sectors = tuple(target["sectors"])
        owner = self.roster.get((department, lead), self.current_duty_subject)
        recipients = tuple(sorted({self.roster.get((department, sec), self.current_duty_subject) for sec in sectors}))
        return lead, owner, sectors, recipients


def _audit_hash(record: dict) -> str:
    body = {k: v for k, v in record.items() if k != "hash"}
    canonical = json.dumps(body, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
