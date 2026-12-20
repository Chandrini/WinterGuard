"""Local backend API: session auth, roster authorization, versioned incidents, weather gate, provenance.

Local demonstration only. Identity comes from server-issued sessions
(LocalStore.sessions) standing in for a deployment identity provider; this is
not production authentication. Every error body is {"error": message, "code": CODE}.
"""
from copy import deepcopy
from dataclasses import dataclass, replace
from datetime import timedelta
from functools import wraps
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from math import isfinite
import re
import secrets
import socket
from threading import BoundedSemaphore
from time import monotonic
from inspect import signature
from .limits import (AuditError, CapacityError, MAX_BODY_BYTES, MAX_RUN_BYTES,
                     decode_object, encoded_size, within_limits)
from typing import Any, Callable

from physics.network.partial import CapabilityStatus
from simulation import (
    ScenarioId,
    assess_risk,
    compare_interventions,
    run_hansville_scenario,
    run_synthetic_coupled_scenario,
)

from .contract import OBSERVATION_METRICS as VALID_FIELDS
from .contract import validate_observation
from .store import ActorSession, IncidentRecord, LocalStore, parse_utc, to_json_safe

API_VERSION = "v1"
SOCKET_TIMEOUT_S = 10
# Local HTTP/1.0 teardown budgets, not additional accepted JSON capacity.
CLOSE_GRACE_S = 0.5
MAX_DISCARD_BYTES = 2 * MAX_BODY_BYTES
MAX_CLOSING_READERS = 16
HYPOTHETICAL_LIMITS = {
    "hypothetical_tank_rate_gal_day": (0.0, 1000.0),
    "hypothetical_ambient_c": (-60.0, 20.0),
    "hypothetical_k_restriction": (0.0, 1000.0),
    "hypothetical_suction_fraction": (0.0, 1.0),
}
REVIEW_FIELDS = frozenset({"operation_id", "expected_version", "inspection_ref", "disposition", "at",
                           "safe", "stable", "fresh", "consistent"})
REASSIGN_FIELDS = frozenset({"operation_id", "expected_version", "new_owner", "reason", "at"})


@dataclass(frozen=True)
class ApiResponse:
    """Framework-agnostic HTTP response container."""

    status_code: int
    body: dict[str, Any]


def _err(status_code: int, code: str, message: str, **extra) -> ApiResponse:
    return ApiResponse(status_code, {"error": message, "code": code, **extra})


def _identifier(value):
    return isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_-]{1,64}", value) is not None


def _utc(value):
    if not isinstance(value, str):
        return False
    try:
        return parse_utc(value).strftime("%Y-%m-%dT%H:%M:%SZ") == value
    except ValueError:
        return False


_WRITES = {
    'post_observation': ('seen_observations', 'latest_by_stream', 'latest_by_sensor', 'incidents'),
    'post_weather': ('weather_episodes',),
    'post_incident_ack': ('incidents', 'operation_ids'),
    'post_incident_review': ('incidents', 'operation_ids'),
    'post_incident_reassign': ('incidents', 'operation_ids'),
}


def _boundary(method):
    parameters = signature(method)

    @wraps(method)
    def call(self, *args, **kwargs):
        try:
            supplied = parameters.bind(self, *args, **kwargs).arguments
            payload = supplied.get('payload')
            if not within_limits(payload):
                return _err(422, 'INVALID_PAYLOAD', 'request exceeds v1 limits')
            if 'payload' in supplied:
                supplied['payload'] = deepcopy(payload)
            for name in ('incident_id', 'run_id'):
                if name in supplied and not _identifier(supplied[name]):
                    return _err(422, 'INVALID_PAYLOAD', 'invalid resource identifier')
            return method(**supplied)
        except CapacityError:
            return _err(507, 'STORE_FULL', 'local storage limit reached')
        except AuditError:
            return _err(503, 'AUDIT_UNAVAILABLE', 'audit unavailable')
        except Exception:
            return _err(500, 'INTERNAL_ERROR', 'request failed')
    return call


def _atomic(method):
    @wraps(method)
    def apply(self, *args, **kwargs):
        maps = _WRITES.get(method.__name__)
        with self.store.lock if maps is None else self.store.transaction(*maps):
            return method(self, *args, **kwargs)
    return _boundary(apply)


class BackendAPI:
    """Local backend service implementing WinterGuard Phase 2 API endpoints."""

    def __init__(
        self,
        store: LocalStore | None = None,
        *,
        max_simulations_per_run_limit: int = 25,
        simulation_window_s: int = 60,
        max_simulations_per_window: int = 5,
    ):
        self.store = LocalStore() if store is None else store
        self.max_simulations_limit = int(max_simulations_per_run_limit)
        self.simulation_window_s = int(simulation_window_s)
        self.max_simulations_per_window = int(max_simulations_per_window)

    # ---- identity and authorization -------------------------------------------------
    def _authenticate(self, actor) -> ApiResponse | None:
        state = self.store.sessions.check(actor)
        if state != 'ok':
            category = 'EXPIRED' if state == 'expired' else 'INVALID_SESSION'
            if self.store.authentication_failure(category):
                return _err(429, 'RATE_LIMITED', 'authentication rate limit reached')
        if state == "unauthenticated":
            return _err(401, "AUTHENTICATION_REQUIRED", "valid server-issued session required")
        if state == "expired":
            return _err(403, "SESSION_EXPIRED", "session expired")
        return None

    def _duty(self, actor) -> bool:
        return (actor.is_human is True and actor.department == "supervision"
                and actor.subject == self.store.current_duty_subject)

    def _rostered(self, actor, department: str, sector: str) -> bool:
        """Explicit current roster assignment; a vacant slot authorizes nobody."""
        return (actor.department == department and sector in actor.sectors
                and self.store.roster.get((department, sector)) == actor.subject)

    def _can_read_sectors(self, actor, sectors) -> bool:
        return self._duty(actor) or any(self._rostered(actor, actor.department, s) for s in sectors)

    def _owner_still_authorized(self, subject: str, incident: IncidentRecord) -> bool:
        if subject == self.store.current_duty_subject:
            return True
        return any(self.store.roster.get((incident.department, s)) == subject for s in incident.sectors)

    def _can_act(self, actor, incident: IncidentRecord) -> bool:
        """Only the current owner, still holding a qualifying role, may act on an incident."""
        if actor.is_human is not True or actor.subject != incident.owner:
            return False
        if self._duty(actor):
            return True
        return actor.department == incident.department and any(
            self._rostered(actor, incident.department, s) for s in incident.sectors
        )

    def _operation_capacity(self) -> ApiResponse | None:
        if len(self.store.operation_ids) >= self.store.max_operations:
            return _err(507, "OPERATION_STORE_FULL", "operation-id store capacity reached; replay protection cannot be extended")
        return None

    def _not_future(self, text: str) -> bool:
        return parse_utc(text) <= self.store.now() + timedelta(seconds=self.store.max_clock_skew_s)

    # ---- endpoints -------------------------------------------------------------------
    @_atomic
    def get_hansville_facility(self, actor: ActorSession | None) -> ApiResponse:
        err = self._authenticate(actor)
        if err is not None:
            return err
        mat = self.store.hansville_matrix
        return ApiResponse(
            200,
            {
                "facility_id": self.store.hansville.facility_id,
                "dataset_scope": self.store.hansville.dataset_scope,
                "is_synthetic": self.store.hansville.is_synthetic,
                "connectivity_known": self.store.hansville.connectivity_known,
                "active_assets_count": len(self.store.hansville.active_asset_ids),
                "decommissioned_assets": list(self.store.hansville.decommissioned_asset_ids),
                "monitoring_points_count": len(self.store.hansville.monitoring_points),
                "capabilities": {
                    status.value: [e.capability_id for e in mat.by_status(status)]
                    for status in CapabilityStatus
                },
                "unavailable_topology": to_json_safe(self.store.hansville.require_surveyed_topology()),
            },
        )

    @_atomic
    def post_observation(self, actor: ActorSession | None, payload: dict) -> ApiResponse:
        err = self._authenticate(actor)
        if err is not None:
            return err
        try:
            validate_observation(payload)
        except (ValueError, TypeError, OverflowError):
            return _err(422, "INVALID_OBSERVATION", "invalid synthetic observation v1")
        if not _utc(payload["observed_at"]):
            return _err(422, "INVALID_TIMESTAMP", "canonical UTC observation time required")
        if not self._not_future(payload["observed_at"]):
            return _err(422, "FUTURE_TIMESTAMP", "observation time is beyond the allowed clock skew",
                        max_clock_skew_s=self.store.max_clock_skew_s)
        asset_id = payload["asset_id"]
        if asset_id not in self.store.ops_config["asset_registry"]:
            return _err(422, "UNREGISTERED_ASSET", f"unregistered asset_id: {asset_id!r}")
        target_asset = self.store.ops_config["asset_registry"][asset_id]
        if not self._duty(actor) and not any(
            self._rostered(actor, actor.department, sector) for sector in target_asset["sectors"]
        ):
            return _err(403, "NOT_ROSTERED_FOR_ASSET", "actor holds no current roster assignment for the asset sector")

        dedup_key = (payload["run_id"], payload["variant"], asset_id, payload["step"])
        if dedup_key in self.store.seen_observations:
            if self.store.seen_observations[dedup_key] == payload:
                return ApiResponse(200, {"status": "DUPLICATE_NOOP", "dedup_key": list(dedup_key)})
            return _err(409, "CONFLICTING_DUPLICATE", "conflicting duplicate observation", dedup_key=list(dedup_key))
        if len(self.store.seen_observations) >= self.store.max_observations:
            return _err(507, "OBSERVATION_STORE_FULL",
                        "observation store capacity reached; entries are never evicted because that would re-enable replay")
        stream = dedup_key[:3]
        previous = self.store.latest_by_stream.get(stream)
        if previous and (payload["step"] <= previous[0] or payload["observed_at"] <= previous[1]):
            return _err(409, "OUT_OF_ORDER", "out-of-order observation")
        self.store.latest_by_stream[stream] = (payload["step"], payload["observed_at"])
        self.store.seen_observations[dedup_key] = deepcopy(payload)

        opened_incidents = []
        rules = self.store.ops_config["monitoring_rules"]
        sensor_reg = self.store.ops_config["sensor_registry"]
        field_to_sensor = {s["field"]: sid for sid, s in sensor_reg.items() if s["asset"] == asset_id}
        for field in sorted(VALID_FIELDS):
            sid = field_to_sensor.get(field)
            if sid is None:
                continue
            self.store.latest_by_sensor[(*stream[:2], sid)] = {
                "sensor": sid,
                "asset": asset_id,
                "field": field,
                "at": payload["observed_at"],
                "value": payload[field],
                "synthetic_fixture": bool(payload["synthetic"]),
            }

        # New evidence invalidates any READY_FOR_REVIEW snapshot for this stream.
        invalidated = []
        for inc in self.store.incidents.values():
            if (inc.run_id, inc.variant, inc.asset_id) == stream and inc.state == "READY_FOR_REVIEW":
                self.store.incidents[inc.incident_id] = replace(
                    inc, state='ACKNOWLEDGED', review_snapshot=None,
                    inspection_ref=None, version=inc.version + 1)
                invalidated.append(inc.incident_id)

        for field in sorted(payload["missing"]):
            sid = field_to_sensor.get(field, f"{asset_id}-{field}")
            dept = rules[field]["department"]
            lead, owner, sectors, recipients = self.store.resolve_owner_and_recipients(asset_id, dept)
            inc_id = "inc-" + secrets.token_hex(16)
            self.store.incidents[inc_id] = IncidentRecord(
                incident_id=inc_id, asset_id=asset_id, sensor_id=sid, department=dept, lead_sector=lead,
                sectors=sectors, owner=owner, state="OPEN", version=1, opened_at=payload["observed_at"],
                run_id=payload["run_id"], variant=payload["variant"], reason="MISSING",
                synthetic_fixture=bool(payload["synthetic"]),
            )
            self.store.outbox.append({"incident_id": inc_id, "recipients": list(recipients), "owner": owner,
                                      "reason": "MISSING", "twin_triggered": False})
            opened_incidents.append(inc_id)

        # Bound each record, never truncate a large set of invalidated reviews.
        for start in range(0, len(invalidated), 64):
            self.store.audit('REVIEWS_INVALIDATED', actor.subject, {
                'stream_step': list(dedup_key), 'incidents': invalidated[start:start + 64]})
        self.store.audit('INGEST_OBSERVATION', actor.subject, {
            'asset_id': asset_id, 'opened': opened_incidents, 'stream_step': list(dedup_key)})
        return ApiResponse(201, {"status": "INGESTED", "opened_incidents": opened_incidents})

    @_atomic
    def post_weather(self, actor: ActorSession | None, payload: dict) -> ApiResponse:
        err = self._authenticate(actor)
        if err is not None:
            return err
        if not self._duty(actor):
            return _err(403, "DUTY_REQUIRED", "duty supervision required to declare or clear weather")
        if not isinstance(payload, dict) or set(payload) != {"event_id", "action", "at"}:
            return _err(422, "INVALID_WEATHER", "invalid weather declaration")
        event_id, action, at = payload["event_id"], payload["action"], payload["at"]
        if not _identifier(event_id) or action not in ("declare", "clear") or not _utc(at):
            return _err(422, "INVALID_WEATHER", "event_id, action ('declare'|'clear'), and canonical UTC at required")
        if not self._not_future(at):
            return _err(422, "FUTURE_TIMESTAMP", "weather time is beyond the allowed clock skew")
        if action == "declare":
            if self.store.active_weather_id is not None and self.store.active_weather_id != event_id:
                return _err(409, "WEATHER_ALREADY_ACTIVE", "another extreme weather episode is already active")
            if event_id in self.store.weather_episodes:
                if self.store.weather_episodes[event_id]["end"] is not None:
                    return _err(409, "WEATHER_CLEARED", "cleared weather episode cannot be redeclared")
                return ApiResponse(200, {"status": "ALREADY_DECLARED", "event_id": event_id})
            self.store.weather_episodes[event_id] = {"start": at, "end": None, "declared_by": actor.subject}
            self.store.active_weather_id = event_id
            self.store.audit("WEATHER_DECLARE", actor.subject, {"event_id": event_id, "at": at})
            return ApiResponse(201, {"status": "DECLARED", "active_event_id": event_id})
        if self.store.active_weather_id != event_id:
            return _err(409, "WEATHER_NOT_ACTIVE", "cannot clear inactive weather episode")
        if at < self.store.weather_episodes[event_id]["start"]:
            return _err(422, "INVALID_WEATHER", "clear time precedes declaration")
        self.store.weather_episodes[event_id] = dict(self.store.weather_episodes[event_id], end=at)
        self.store.active_weather_id = None
        self.store.audit("WEATHER_CLEAR", actor.subject, {"event_id": event_id, "at": at})
        return ApiResponse(200, {"status": "CLEARED", "active_event_id": None})

    @_atomic
    def get_incident(self, actor: ActorSession | None, incident_id: str) -> ApiResponse:
        err = self._authenticate(actor)
        if err is not None:
            return err
        inc = self.store.incidents.get(incident_id)
        if inc is None or not (self._can_read_sectors(actor, inc.sectors) or self._can_act(actor, inc)):
            return _err(403, 'INCIDENT_UNAVAILABLE', 'incident unavailable')
        return ApiResponse(200, to_json_safe(inc))

    def _mutation_preamble(self, actor, incident_id, payload, fields):
        err = self._authenticate(actor)
        if err is not None:
            return None, err
        inc = self.store.incidents.get(incident_id)
        if inc is None or not self._can_read_sectors(actor, inc.sectors):
            return None, _err(403, 'INCIDENT_UNAVAILABLE', 'incident unavailable')
        if not isinstance(payload, dict) or type(payload.get("expected_version")) is not int:
            return None, _err(422, "INVALID_PAYLOAD", "integer expected_version required")
        return replace(inc), None

    def _replay_or_stale(self, actor, inc, payload):
        op_id = payload.get("operation_id")
        if (actor.subject, op_id) in self.store.operation_ids:
            return _err(409, "REPLAY", "duplicate operation_id replay rejected")
        if payload["expected_version"] != inc.version:
            return _err(409, "STALE_VERSION", "stale expected_version", current_version=inc.version)
        return self._operation_capacity()

    @_atomic
    def post_incident_ack(self, actor: ActorSession | None, incident_id: str, payload: dict) -> ApiResponse:
        inc, err = self._mutation_preamble(actor, incident_id, payload, None)
        if err is not None:
            return err
        if not self._can_act(actor, inc):
            return _err(403, "NOT_ASSIGNED", "current assigned human operator required")
        if not _identifier(payload.get("operation_id")) or set(payload) != {"operation_id", "expected_version"}:
            return _err(422, "INVALID_PAYLOAD", "operation_id and expected_version only")
        err = self._replay_or_stale(actor, inc, payload)
        if err is not None:
            return err
        if inc.state != "OPEN":
            return _err(409, "INVALID_STATE", f"cannot ack incident in state {inc.state}")
        inc.state = "ACKNOWLEDGED"
        inc.version += 1
        self.store.incidents[incident_id] = inc
        self.store.operation_ids[actor.subject, payload["operation_id"]] = {"incident_id": incident_id, "action": "ack"}
        self.store.audit("INCIDENT_ACK", actor.subject, {"incident_id": incident_id, "version": inc.version})
        return ApiResponse(200, to_json_safe(inc))

    @_atomic
    def post_incident_reassign(self, actor: ActorSession | None, incident_id: str, payload: dict) -> ApiResponse:
        """Duty supervision reassigns ownership; the incident returns to OPEN for the new owner."""
        inc, err = self._mutation_preamble(actor, incident_id, payload, REASSIGN_FIELDS)
        if err is not None:
            return err
        if not self._duty(actor):
            return _err(403, "DUTY_REQUIRED", "only current duty supervision may reassign incidents")
        if set(payload) != REASSIGN_FIELDS or not _identifier(payload.get("operation_id")) or not _utc(payload.get("at")):
            return _err(422, "INVALID_PAYLOAD", "operation_id, expected_version, new_owner, reason and UTC at required")
        reason = payload.get("reason")
        new_owner = payload.get("new_owner")
        if not isinstance(reason, str) or not reason.strip() or len(reason) > 500 or not _identifier(new_owner):
            return _err(422, "INVALID_PAYLOAD", "non-empty reason and new_owner required")
        if not self._not_future(payload["at"]):
            return _err(422, "FUTURE_TIMESTAMP", "reassignment time is beyond the allowed clock skew")
        if not self._owner_still_authorized(new_owner, inc):
            return _err(422, "INELIGIBLE_ASSIGNEE", "new owner holds no current role for the incident department and sectors")
        err = self._replay_or_stale(actor, inc, payload)
        if err is not None:
            return err
        if new_owner == inc.owner:
            return _err(409, "NO_CHANGE", "incident is already owned by new_owner")
        previous = inc.owner
        inc.owner = new_owner
        inc.state = "OPEN"  # the new owner must acknowledge and review afresh
        inc.inspection_ref = None
        inc.review_snapshot = None
        inc.version += 1
        self.store.incidents[incident_id] = inc
        self.store.operation_ids[actor.subject, payload["operation_id"]] = {"incident_id": incident_id, "action": "reassign"}
        self.store.outbox.append({"incident_id": incident_id, "recipients": [new_owner], "owner": new_owner,
                                  "reason": "REASSIGNED", "twin_triggered": False})
        self.store.audit("INCIDENT_REASSIGN", actor.subject, {
            "incident_id": incident_id, "from": previous, "to": new_owner, "reason": reason,
            "at": payload["at"], "version": inc.version,
        })
        return ApiResponse(200, to_json_safe(inc))

    @_atomic
    def post_incident_review(self, actor: ActorSession | None, incident_id: str, payload: dict) -> ApiResponse:
        inc, err = self._mutation_preamble(actor, incident_id, payload, REVIEW_FIELDS)
        if err is not None:
            return err
        if not self._can_act(actor, inc):
            return _err(403, "NOT_ASSIGNED", "current assigned human operator required")
        if payload.get("disposition") != "READY_FOR_REVIEW":
            return _err(403, "CLOSURE_FORBIDDEN", "automated or review API closure forbidden; disposition must be READY_FOR_REVIEW")
        inspection_ref = payload.get("inspection_ref")
        if set(payload) != REVIEW_FIELDS or not _utc(payload.get("at")):
            return _err(422, "INVALID_PAYLOAD", "invalid review fields or timestamp")
        if not _identifier(payload.get("operation_id")) or not isinstance(inspection_ref, str) or not inspection_ref.strip() or len(inspection_ref) > 512:
            return _err(422, "INVALID_PAYLOAD", "operation_id and non-empty inspection_ref required")
        if not self._not_future(payload["at"]):
            return _err(422, "FUTURE_TIMESTAMP", "review time is beyond the allowed clock skew")
        err = self._replay_or_stale(actor, inc, payload)
        if err is not None:
            return err
        if inc.state != "ACKNOWLEDGED":
            return _err(409, "INVALID_STATE", f"incident must be ACKNOWLEDGED before review (state={inc.state})")

        rules = self.store.ops_config["recovery_rules"]
        core = set(rules["required"])
        samples = [
            sample for (run, variant, _), sample in self.store.latest_by_sensor.items()
            if (run, variant, sample["asset"]) == (inc.run_id, inc.variant, inc.asset_id)
        ]
        if any(not inc.opened_at < s["at"] <= payload["at"] for s in samples):
            return _err(422, "STALE_EVIDENCE", "review needs evidence from this run observed after the incident opened")
        max_age = rules.get("maximum_age_seconds")
        if max_age is not None and any(
            (parse_utc(payload["at"]) - parse_utc(s["at"])).total_seconds() > float(max_age) for s in samples
        ):
            return _err(422, "STALE_EVIDENCE", "evidence older than the site-defined maximum age")
        if any(s["value"] is None for s in samples) or not core <= {s["field"] for s in samples}:
            return _err(422, "INCOMPLETE_EVIDENCE", "missing or incomplete recovery signals")
        if not all(payload.get(k) is True for k in ("safe", "stable", "fresh", "consistent")):
            return _err(422, "PREDICATES_FALSE", "all verification predicates (safe, stable, fresh, consistent) must be true")

        inc.state = "READY_FOR_REVIEW"
        inc.version += 1
        inc.inspection_ref = inspection_ref
        inc.review_snapshot = {
            "by": actor.subject,
            "inspection_ref": inspection_ref,
            "at": payload["at"],
            "evidence_at": sorted({s["at"] for s in samples}),
            "freshness_window": ("SITE_DEFINED" if max_age is not None else
                                 "NOT_SITE_DEFINED: evidence must postdate incident opening; no maximum age configured"),
            "predicates_self_attested": True,
        }
        self.store.incidents[incident_id] = inc
        self.store.operation_ids[actor.subject, payload["operation_id"]] = {"incident_id": incident_id, "action": "review"}
        self.store.audit("INCIDENT_READY_FOR_REVIEW", actor.subject, {"incident_id": incident_id, "version": inc.version})
        return ApiResponse(200, to_json_safe(inc))

    @_atomic
    def post_session_revoke(self, actor: ActorSession | None, payload: dict | None = None) -> ApiResponse:
        err = self._authenticate(actor)
        if err is not None:
            return err
        if payload is not None and payload != {}:
            return _err(422, 'INVALID_PAYLOAD', 'empty object required')
        self.store.sessions.revoke(actor.session_id, by=actor.subject)
        return ApiResponse(200, {"status": "REVOKED"})

    @_boundary
    def post_simulation(self, actor: ActorSession | None, payload: dict) -> ApiResponse:
        with self.store.lock:
            err = self._authenticate(actor)
            if err is not None:
                return err
            if not self._duty(actor):
                return _err(403, "DUTY_REQUIRED", "duty supervision required for forecast simulations")
        allowed = {"idempotency_key", "target", "scenario_id", "forecast_twin", "steps",
                   "prior_ineffective_actions", "prior_spent_energy_j", "hypothetical_params"}
        if not isinstance(payload, dict) or not set(payload) <= allowed:
            return _err(422, "INVALID_PAYLOAD", "unexpected simulation fields")
        idem = payload.get("idempotency_key")
        if not _identifier(idem):
            return _err(422, "INVALID_PAYLOAD", "idempotency_key required")
        if payload.get("forecast_twin", True) is not True:
            return _err(403, "TWIN_GATE", "forecast twin cannot be bypassed")
        target = payload.get("target", "hansville")
        try:
            scenario_id = ScenarioId(payload.get("scenario_id", ScenarioId.SCENARIO_0_NORMAL_WINTER_BASELINE.value))
        except (TypeError, ValueError):
            return _err(422, "UNKNOWN_SCENARIO", "unknown scenario_id")
        steps = payload.get("steps", 2)
        prior = payload.get("prior_ineffective_actions", [])
        spent = payload.get("prior_spent_energy_j", 0.0)
        params = payload.get("hypothetical_params", {})
        numeric = lambda value: type(value) in (int, float) and isfinite(value)
        if (target not in ("hansville", "synthetic_regression") or type(steps) is not int or not 1 <= steps <= 25
                or not isinstance(prior, list) or len(prior) > 20 or not all(_identifier(a) for a in prior)
                or not numeric(spent) or spent < 0.0 or not isinstance(params, dict)
                or not set(params) <= set(HYPOTHETICAL_LIMITS) or not all(numeric(v) for v in params.values())):
            return _err(422, "INVALID_PARAMETERS", "invalid simulation parameters")
        if target != "hansville" and params:
            return _err(422, "INVALID_PARAMETERS", "hypothetical_params apply only to Hansville sensitivity")
        for name, value in params.items():
            low, high = HYPOTHETICAL_LIMITS[name]
            if not low <= value <= high:
                return _err(422, "INVALID_PARAMETERS", f"{name} outside approved sensitivity range")

        idem = (actor.subject, idem)
        with self.store.lock:
            err = self._authenticate(actor)
            if err is not None:
                return err
            if not self._duty(actor):
                return _err(403, 'DUTY_REQUIRED', 'duty supervision required')
            if idem in self.store.sim_idempotency:
                prev_payload, prev_run_id = self.store.sim_idempotency[idem]
                if prev_payload == payload:
                    return ApiResponse(200, deepcopy(self.store.simulation_runs[prev_run_id]))
                return _err(409, "IDEMPOTENCY_CONFLICT", "idempotency_key reused with conflicting parameters")
            if self.store.active_weather_id is None:
                return _err(403, "NO_EXTREME_WEATHER", "active extreme-weather declaration required for forecast simulations")
            if len(self.store.simulation_runs) >= self.max_simulations_limit:
                return _err(429, "RUN_LIMIT", "simulation store limit reached")
            now = self.store.now()
            window = [t for t in self.store.simulation_times.get(actor.subject, [])
                      if (now - t).total_seconds() < self.simulation_window_s]
            if len(window) >= self.max_simulations_per_window:
                return _err(429, "RATE_LIMITED", "simulation rate limit for the time window reached",
                            window_s=self.simulation_window_s, limit=self.max_simulations_per_window)
            if not self.store.simulation_lock.acquire(blocking=False):
                return _err(409, "SIMULATION_RUNNING", "simulation already running")
            weather_id = self.store.active_weather_id
        try:
            # Charge actual computation attempts, even if physics or commit fails.
            with self.store.lock:
                window.append(now)
                self.store.simulation_times = {
                    k: v for k, v in self.store.simulation_times.items()
                    if v and (now - v[-1]).total_seconds() < self.simulation_window_s
                }
                self.store.simulation_times[actor.subject] = window
            return self._compute(actor, payload, weather_id, target, scenario_id, steps, params, prior, spent, idem)
        finally:
            self.store.simulation_lock.release()

    def _compute(self, actor, payload, weather_id, target, scenario_id, steps, params, prior, spent, idem):
        try:
            if target == "hansville":
                sim_res = run_hansville_scenario(scenario_id, self.store.hansville, self.store.hansville_matrix,
                                                 hypothetical_params=params)
            else:
                sim_res = run_synthetic_coupled_scenario(scenario_id, self.store.synthetic, steps=steps)
                for sequence in (sim_res.baseline_steps, sim_res.disrupted_steps):
                    if not sequence or not sequence[-1].converged:
                        reason = sequence[-1].unavailable_reason if sequence else None
                        with self.store.lock:
                            self.store.audit('SIMULATION_UNAVAILABLE', actor.subject, {'reason': to_json_safe(reason)})
                        return _err(503, 'SIMULATION_UNAVAILABLE', 'unaccepted physics interval; no run saved',
                                    status='UNAVAILABLE', detail=to_json_safe(reason))
            risk = assess_risk(sim_res)
            interventions = compare_interventions(
                sim_res, prior_ineffective_actions=tuple(prior), prior_spent_energy_j=float(spent)
            )
        except (ArithmeticError, ValueError) as exc:
            with self.store.lock:
                self.store.audit("SIMULATION_UNAVAILABLE", actor.subject, {"error": type(exc).__name__})
            return _err(503, "SIMULATION_UNAVAILABLE", "simulation failed; monitoring continues", status="UNAVAILABLE")

        with self.store.transaction('simulation_runs', 'reports', 'sim_idempotency'):
            err = self._authenticate(actor)
            if err is not None:
                return err
            if not self._duty(actor):
                return _err(403, 'DUTY_REQUIRED', 'duty supervision required')
            if self.store.active_weather_id != weather_id:
                return _err(409, "WEATHER_CHANGED", "weather declaration changed during simulation")
            run_id = f"run-{len(self.store.simulation_runs) + 1}"
            run_record = {
                "run_id": run_id,
                "target": target,
                "scenario_id": scenario_id.value,
                "weather_event_id": weather_id,
                "result": to_json_safe(sim_res),
                "risk_assessment": to_json_safe(risk),
                "interventions": to_json_safe(interventions),
            }
            report = self._build_provenance_report(run_id, target, sim_res, risk, interventions)
            if encoded_size(run_record) + encoded_size(report) > MAX_RUN_BYTES:
                raise CapacityError('run storage limit')
            self.store.simulation_runs[run_id] = run_record
            self.store.reports[run_id] = report
            self.store.sim_idempotency[idem] = (deepcopy(payload), run_id)
            self.store.audit("RUN_SIMULATION", actor.subject, {"run_id": run_id, "target": target, "scenario_id": scenario_id.value})
            return ApiResponse(201, deepcopy(run_record))

    @_atomic
    def get_report(self, actor: ActorSession | None, run_id: str) -> ApiResponse:
        err = self._authenticate(actor)
        if err is not None:
            return err
        if not self._duty(actor):
            return _err(403, "DUTY_REQUIRED", "duty supervision required")
        rep = self.store.reports.get(run_id)
        if rep is None:
            return _err(404, "NOT_FOUND", "report not found")
        return ApiResponse(200, deepcopy(rep))

    def _build_provenance_report(self, run_id: str, target: str, sim_res, risk, interventions) -> dict:
        if target == "hansville":
            return {
                "run_id": run_id,
                "facility_id": sim_res.facility_id,
                "scope": sim_res.scope,
                "real_data": to_json_safe(sim_res.real_anchors),
                "derived_diagnostics": to_json_safe(sim_res.derived_diagnostics),
                "generated_inputs": to_json_safe(sim_res.generated_inputs),
                "simulated_outputs": to_json_safe(sim_res.simulated_sensitivity),
                "unavailable_capabilities": to_json_safe(sim_res.unavailable_calculations),
                "risk_assessment": to_json_safe(risk),
                "interventions": to_json_safe(interventions),
                "limitations": sim_res.limitations,
            }
        return {
            "run_id": run_id,
            "facility_id": sim_res.facility_id,
            "scope": "SYNTHETIC_REGRESSION_COUPLED_COMPARISON",
            "real_data": {},
            "derived_diagnostics": {},
            "generated_inputs": to_json_safe(getattr(sim_res, "hypothetical_inputs", {})),
            "simulated_outputs": to_json_safe(sim_res),
            "unavailable_capabilities": to_json_safe(sim_res.unavailable_outputs),
            "risk_assessment": to_json_safe(risk),
            "interventions": to_json_safe(interventions),
            "limitations": "Synthetic regression simulation only; never represents Hansville physical state.",
        }


def create_http_server(
    api: BackendAPI,
    host: str = "127.0.0.1",
    port: int = 0,
    *,
    header_feed=None,
    session_resolver: Callable[[str], ActorSession | None] | None = None,
) -> ThreadingHTTPServer:
    """Create a loopback-only stdlib server. Bearer tokens resolve to server-issued sessions."""
    if host not in ("127.0.0.1", "localhost", "::1"):
        raise ValueError("local backend must bind to loopback")
    resolver = session_resolver or api.store.sessions.resolve_token
    closing_readers = BoundedSemaphore(MAX_CLOSING_READERS)

    class Handler(BaseHTTPRequestHandler):
        timeout = SOCKET_TIMEOUT_S
        _body_started = False

        def _content_length(self):
            values = self.headers.get_all('Content-Length', ['0'])
            if 'Transfer-Encoding' in self.headers or len(values) != 1 or not re.fullmatch('[0-9]{1,9}', values[0]):
                raise ValueError('invalid framing')
            return int(values[0])

        def _body_chunks(self, remaining, budget):
            # read1 includes prefetched bytes and performs at most one raw read.
            # A trickle cannot reset the absolute deadline on every read.
            deadline = monotonic() + budget
            try:
                while remaining:
                    left = deadline - monotonic()
                    if left <= 0:
                        raise TimeoutError('body deadline')
                    self.connection.settimeout(left)
                    chunk = self.rfile.read1(min(8192, remaining))
                    if not chunk:
                        break
                    remaining -= len(chunk)
                    yield chunk
            finally:
                self.connection.settimeout(self.timeout)

        def _finish_unread_body(self):
            # AV-01: a Windows peer can still be sending after we reply. Send
            # EOF in our direction first, then allow bounded receive-only time.
            if self._body_started or not hasattr(self, 'headers'):
                return
            try:
                length = self._content_length()
            except ValueError:
                return  # no trustworthy extent: never interpret a second request
            if not length or not closing_readers.acquire(blocking=False):
                return
            try:
                self.wfile.flush()
                self.connection.shutdown(socket.SHUT_WR)
                for _ in self._body_chunks(min(length, MAX_DISCARD_BYTES), CLOSE_GRACE_S):
                    pass  # discard only, never decode or dispatch
            except OSError:
                pass  # EOF, disconnect or deadline after reply: no second response
            finally:
                closing_readers.release()

        def send_error(self, code, message=None, explain=None):
            # Includes unknown method dispatch and base-class protocol failures.
            if code == 501:
                return self._send(_err(405, 'METHOD_NOT_ALLOWED', 'method not allowed'))
            return self._send(_err(code, 'HTTP_ERROR', 'invalid HTTP request'))

        def _send(self, resp: ApiResponse):
            raw = json.dumps(resp.body, allow_nan=False).encode('utf-8')
            self.send_response_only(resp.status_code)
            if resp.status_code == 405:
                self.send_header('Allow', self._allowed() or '')
            self.send_header("Content-Type", "application/json")
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            if self.command != 'HEAD':
                self.wfile.write(raw)
            self.close_connection = True
            self._finish_unread_body()

        def _allowed(self):
            path = self.path.strip('/')
            if path.startswith('v2/') and hasattr(api, 'v2_method'):
                return api.v2_method(path.split('/'))
            if re.fullmatch(r'v1/(facilities/hansville|(?:reports|incidents)/[^/]+)', path):
                return 'GET'
            if re.fullmatch(r'v1/(observations|weather|simulations|sessions/revoke|incidents/[^/]+/(?:ack|review|reassign))', path):
                return 'POST'
            return None

        def _actor(self) -> ActorSession | None:
            token = self.headers.get("Authorization", "")
            if len(self.headers.get_all('Authorization', [])) != 1 or len(token) > 263 or not token.startswith("Bearer "):
                return None
            actor = resolver(token[7:])
            return actor if isinstance(actor, ActorSession) else None

        def _read_json(self) -> dict:
            if self.headers.get("Content-Type", "").split(";")[0].strip() != "application/json":
                raise ValueError("JSON content type required")
            length = self._content_length()
            if length > MAX_BODY_BYTES:
                raise OverflowError('request too large')
            self._body_started = True
            raw = bytearray()
            for chunk in self._body_chunks(length, self.timeout):
                raw.extend(chunk)
            if len(raw) != length:
                raise ValueError('incomplete request')
            return decode_object(raw or b'{}')

        def do_GET(self):
            try:
                if self._allowed() not in (None, self.command):
                    return self._send(_err(405, 'METHOD_NOT_ALLOWED', 'method not allowed'))
                if self.command == 'GET':
                    return self._get()
                return self._post()
            except (TimeoutError, ConnectionError):
                self.close_connection = True
            except Exception:
                self._send(_err(500, 'INTERNAL_ERROR', 'request failed'))

        do_POST = do_GET

        def _header_replay(self, actor, payload=None):
            with api.store.lock:
                failure = api._authenticate(actor)
                if failure is None and (not api._duty(actor) or api.store.site.scope != 'LAB'):
                    failure = _err(403, 'FORBIDDEN', 'LAB gateway only')
            if failure is not None:
                return self._send(failure)
            if self.command == 'GET':
                return self._send(ApiResponse(200, header_feed.latest()))
            status, data = header_feed.receive(payload)
            return self._send(ApiResponse(status, data))

        def _get(self):
            actor = self._actor()
            if header_feed is not None and self.path == '/v1/header-replay':
                return self._header_replay(actor)
            parts = self.path.strip("/").split("/")
            if parts[0] == 'v2' and hasattr(api, 'v2'):
                if len(parts) == 4 and parts[2] == 'feed' and hasattr(api, 'serve_feed'):
                    return api.serve_feed(self, actor)
                return self._send(api.v2(actor, 'GET', self.path))
            if parts == ["v1", "facilities", "hansville"]:
                return self._send(api.get_hansville_facility(actor))
            if len(parts) == 3 and parts[:2] == ["v1", "incidents"]:
                return self._send(api.get_incident(actor, parts[2]))
            if len(parts) == 3 and parts[:2] == ["v1", "reports"]:
                return self._send(api.get_report(actor, parts[2]))
            return self._send(_err(404, "NOT_FOUND", "not found"))

        def _post(self):
            try:
                payload = self._read_json()
            except OverflowError:
                return self._send(_err(413, 'BODY_TOO_LARGE', 'request body too large'))
            except (ValueError, RecursionError):
                return self._send(_err(422, "INVALID_JSON", "invalid JSON request"))
            actor = self._actor()
            if header_feed is not None and self.path == '/v1/header-replay':
                return self._header_replay(actor, payload)
            parts = self.path.strip("/").split("/")
            if parts[0] == 'v2' and hasattr(api, 'v2'):
                return self._send(api.v2(actor, 'POST', self.path, payload))
            if parts == ["v1", "observations"]:
                return self._send(api.post_observation(actor, payload))
            if parts == ["v1", "weather"]:
                return self._send(api.post_weather(actor, payload))
            if parts == ["v1", "simulations"]:
                return self._send(api.post_simulation(actor, payload))
            if parts == ["v1", "sessions", "revoke"]:
                return self._send(api.post_session_revoke(actor, payload))
            if len(parts) == 4 and parts[:2] == ["v1", "incidents"]:
                handlers = {"ack": api.post_incident_ack, "review": api.post_incident_review,
                            "reassign": api.post_incident_reassign}
                if parts[3] in handlers:
                    return self._send(handlers[parts[3]](actor, parts[2], payload))
            return self._send(_err(404, "NOT_FOUND", "not found"))

        def log_message(self, format, *args):
            return

    server_type = getattr(api, 'http_server_class', ThreadingHTTPServer)
    return server_type((host, port), Handler)
