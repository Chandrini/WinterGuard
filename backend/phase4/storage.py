"""SQLite-backed, single-writer implementation of the Phase 3 repository.

Each outer operation replaces a bounded, typed, checksummed local checkpoint.
Never deserialize executable objects, persist a bearer, or restore a session.
"""
from contextlib import contextmanager
from dataclasses import fields, is_dataclass
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
from threading import BoundedSemaphore, Condition, Lock
from types import MappingProxyType

from backend.limits import CapacityError, AuditError
from backend.store import IncidentRecord, to_json_safe
from backend.phase3.ingestion import DevelopmentStore
from backend.phase3.model import Sensor, Calibration, Measurement, Validation, digest

SCHEMA = 1
MAX_CHECKPOINT = 32 * 1024 * 1024
TYPES = {cls.__name__: cls for cls in (Measurement, Sensor, Calibration, Validation, IncidentRecord)}
EXTRA = ('virtual', 'streams', 'frames', 'generated', 'diagnostics', 'diagnostic_history',
         'risk_log', 'snapshots', 'runs', 'tasks', 'submissions', 'timeline', 'task_changes')
V1_MAPS = ('incidents', 'weather_episodes', 'seen_observations', 'latest_by_stream',
           'latest_by_sensor', 'simulation_runs', 'reports', 'sim_idempotency', 'simulation_times')


def encode(value):
    if isinstance(value, datetime):
        return {'@date': value.isoformat()}
    if is_dataclass(value) and type(value).__name__ in TYPES:
        return {'@record': type(value).__name__, 'values': [encode(getattr(value, f.name)) for f in fields(value)]}
    if isinstance(value, tuple):
        return {'@tuple': [encode(v) for v in value]}
    if isinstance(value, list):
        return [encode(v) for v in value]
    if isinstance(value, dict):
        return {'@map': [[encode(k), encode(v)] for k, v in value.items()]}
    if value is not None and type(value) not in (str, int, float, bool):
        raise TypeError('unsupported checkpoint type')
    return value


def decode(value):
    if isinstance(value, list):
        return [decode(v) for v in value]
    if not isinstance(value, dict):
        return value
    if '@map' in value:
        return {decode(k): decode(v) for k, v in value['@map']}
    if '@date' in value:
        return datetime.fromisoformat(value['@date'])
    if '@tuple' in value:
        return tuple(decode(x) for x in value['@tuple'])
    return TYPES[value['@record']](*(decode(x) for x in value['values']))


class OperationsStore(DevelopmentStore):
    maps = DevelopmentStore.maps + EXTRA
    persisted = maps + V1_MAPS + ('active_weather_id', 'audit_log', 'outbox', 'security_log',
                                  'security_anchor', 'security_evictions', 'suppressed_failures')

    def __init__(self, path, facility, graph, sensors, *, parameters=(), choices=None,
                 policies=None, forms=None, max_events=20000, **kwargs):
        super().__init__(facility, graph, sensors, **kwargs)
        from .diagnostics import verify_policies
        self.changed = Condition(self.lock)
        self.listeners = BoundedSemaphore(8)
        self.runner = Lock()
        self.scheduler = Lock()
        if type(max_events) is not int or not 1 <= max_events <= 20000:
            raise ValueError('journal capacity must be between 1 and 20000')
        self.max_events = max_events
        self.parameters = tuple(parameters)
        self.choices = {k: tuple(v) for k, v in (choices or {}).items()}
        self.forms = {k: tuple(v) for k, v in (forms or {}).items()}
        self.policies = verify_policies(self.sensors, policies or {})
        self.base_sensors = self.sensors
        self.configuration = to_json_safe(dict(site=self.site, graph=graph, sensors=self.base_sensors,
                                          parameters=self.parameters, options=self.choices, forms=self.forms,
                                          policies=self.policies, retention=self.retention, max_events=max_events))
        self.binding = digest(self.configuration)
        self.db = sqlite3.connect(str(path), timeout=2, check_same_thread=False, isolation_level=None)
        self.generation = 0
        self._depth = 0
        try:
            self._open()
        except BaseException:
            self.db.close()
            raise

    def _open(self):
        self.db.execute('PRAGMA synchronous=FULL')
        self.db.execute('PRAGMA trusted_schema=OFF')
        tables = {r[0] for r in self.db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if not tables:
            with self._sql():
                self.db.execute('CREATE TABLE wg_version (singleton INTEGER PRIMARY KEY CHECK(singleton=1), '
                                'schema_id INTEGER, generation INTEGER, config TEXT, checksum TEXT)')
                self.db.execute('CREATE TABLE wg_sections (name TEXT PRIMARY KEY, payload BLOB NOT NULL)')
                self.db.execute('INSERT INTO wg_version VALUES(1,?,?,?,?)',
                                (SCHEMA, 0, json.dumps(self.configuration, allow_nan=False), ''))
                self._save()
            self.generation = 1
            return
        if tables != {'wg_version', 'wg_sections'}:
            raise ValueError('not a supported WinterGuard database')
        with self._sql():
            sql = 'SELECT schema_id,generation,config,checksum FROM wg_version'
            version, generation, config, checksum = self.db.execute(sql).fetchone()
            if version != SCHEMA or digest(json.loads(config)) != self.binding:
                raise ValueError('configuration or schema mismatch')
            self.generation = generation
            sections = dict(self.db.execute('SELECT name,payload FROM wg_sections'))
            if set(sections) != set(self.persisted) or checksum != self._checksum(sections):
                raise ValueError('incomplete or modified checkpoint')
            for name, raw in sections.items():
                setattr(self, name, decode(json.loads(raw)))
        if not self.verify_audit_chain()[0] or not self.verify_security_chain()[0]:
            raise ValueError('audit integrity failure')
        self.reload_sensors()
        self._recover()

    def reload_sensors(self):
        self.sensors = MappingProxyType({**self.base_sensors, **{k:r['sensor'] for k, r in self.virtual.items()}})

    def diagnostic_hold(self, sid, now):
        from .diagnostics import policy
        from backend.phase3.model import moment
        item = self.diagnostics.get(sid)
        if item is None or item['status'] != 'HEALTHY':
            return True
        last = item['last_communication']
        seconds = policy(self, sid).communication_s or 2*self.sensors[sid].freshness_s
        return not last or (now-moment(last)).total_seconds() > seconds

    def audit(self, event, actor, detail):
        super().audit(event, actor, detail)
        if event in ('WEATHER_DECLARE', 'WEATHER_CLEAR'):
            from .events import emit
            kind = 'WEATHER_DECLARED' if event == 'WEATHER_DECLARE' else 'WEATHER_CLEARED'
            emit(self, kind, None, 'weather', detail)

    def _recover(self):
        # Restart never resumes autonomous execution or a half-finished numerical job.
        pending = [(kind, k) for kind in ('streams', 'runs') for k, v in getattr(self, kind).items()
                   if v['state'] in ('RUNNING', 'QUEUED')]
        if not pending:
            return
        from .events import emit
        with self.transaction(*self.maps):
            for kind, key in pending:
                records = getattr(self, kind)
                old = records[key]
                state = 'PAUSED' if kind == 'streams' else 'INTERRUPTED'
                records[key] = dict(old, state=state, version=old['version']+1, reason='PROCESS_RESTART')
                emit(self, 'STREAM_RECOVERED' if kind == 'streams' else 'SIMULATION_FAILED',
                     None, 'recovery', dict(id=key, reason='PROCESS_RESTART'))
                self.audit('JOB_INTERRUPTED', None, dict(id=key, state=state))

    def _checksum(self, sections):
        return digest({k:sha256(v).hexdigest() for k, v in sections.items()})

    @contextmanager
    def _sql(self):
        self.db.execute('BEGIN IMMEDIATE')
        try:
            yield
            self.db.commit()
        except BaseException:
            self.db.rollback()
            raise

    def _save(self):
        sections = {}
        size = 0
        for name in self.persisted:
            raw = json.dumps(encode(getattr(self, name)), allow_nan=False, separators=(',', ':')).encode()
            size += len(raw)
            if size > MAX_CHECKPOINT:
                raise CapacityError('local checkpoint capacity')
            sections[name] = raw
        row = self.db.execute('UPDATE wg_version SET generation=generation+1, checksum=? WHERE generation=?',
                              (self._checksum(sections), self.generation))
        if row.rowcount != 1:
            raise AuditError('stale writer, reopen database')
        self.db.executemany('INSERT OR REPLACE INTO wg_sections VALUES(?,?)', sections.items())

    def _commit(self):
        try:
            with self._sql():
                self._save()
        except sqlite3.Error as exc:
            raise AuditError('database unavailable') from exc
        self.generation += 1
        self.changed.notify_all()

    @contextmanager
    def transaction(self, *maps):
        with self.lock:
            if self._depth:
                with super().transaction(*maps):
                    yield
                return
            previous = {name:getattr(self, name) for name in self.maps + V1_MAPS}
            old = (self.active_weather_id, self.sensors, self.sessions._by_id, self.sessions._by_token_hash)
            out, audit = len(self.outbox), len(self.audit_log)
            denials = self.security_log, self.suppressed_failures
            self._depth = 1
            try:
                with super().transaction(*dict.fromkeys((*maps, 'timeline'))):
                    yield
                # No publication to another reader until both memory checks and SQLite commit succeed.
                self._commit()
            except BaseException:
                for key, val in previous.items():
                    setattr(self, key, val)
                self.active_weather_id, self.sensors, self.sessions._by_id, self.sessions._by_token_hash = old
                del self.outbox[out:]
                del self.audit_log[audit:]
                # A roster denial is a separate security event, not a successful issuance.
                # Save only after undoing every business and session-side change.
                if self.security_log is not denials[0] or self.suppressed_failures != denials[1]:
                    self._commit()
                raise
            finally:
                self._depth = 0

    def authentication_failure(self, category):
        with self.lock:
            limited = super().authentication_failure(category)
            if not self._depth:
                self._commit()
            return limited

    def backup(self, path):
        target = Path(path)
        with self.lock:
            with target.open('xb'):
                pass
            dest = sqlite3.connect(target)
            try:
                self.db.backup(dest)
                if dest.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                    raise ValueError('backup failed')
            finally:
                dest.close()

    def close(self):
        with self.lock:
            self.db.close()
