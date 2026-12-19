"""Shared ingestion core. Call within a facility unit of work after principal checks."""
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Protocol
from types import MappingProxyType
import csv
import io
import math

from backend.limits import CapacityError, MAX_BODY_BYTES, decode_object, within_limits
from backend.store import LocalStore, utc_text
from .model import CHANNELS, Measurement, Validation, digest, identifier, moment, number

REQUIRED = frozenset(('sensor', 'event', 'observed_at', 'value', 'unit', 'basis', 'quality'))
MAX_BATCH = 48


@dataclass(frozen=True)
class Retention:
    # Append only, fail closed, explicit export/retention decision at capacity.
    measurements: int = 10000
    imports: int = 2000
    reports: int = 128
    cases: int = 1000
    actions: int = 5000
    requests_per_minute: int = 120

    def __post_init__(self):
        if any(type(x) is not int or not 1 <= x <= 100000 for x in vars(self).values()):
            raise ValueError('invalid local retention policy')


class Repository(Protocol):
    """Replace together with the atomic business/audit writer, never independently."""
    def transaction(self, *maps): ...
    def history(self, asset, stream, *, as_of=None): ...
    def insert(self, record: Measurement): ...
    def audit(self, event, actor, detail): ...


class DevelopmentStore(LocalStore):
    """One isolated facility, one process. Extend Phase 2 replace-only rollback maps."""
    maps = ('observations', 'events', 'slots', 'imports', 'cases', 'actions', 'studies', 'operation_ids')

    def __init__(self, facility, graph, sensors, *, retention=Retention(), **kwargs):
        super().__init__(**kwargs)
        self.site = facility
        self.graph = graph
        self.retention = retention
        self.sectors = MappingProxyType({s.id: s for s in facility.sectors})
        if facility.id == 'hansville-landfill' and facility.scope != 'ARCHIVE':
            raise ValueError('Hansville remains an archive')
        if graph.facility != facility.id or graph.inspect()['state'] == 'INVALID':
            raise ValueError('invalid graph or scope')
        if any(a.sector is not None and a.sector not in self.sectors for a in graph.targets.values()):
            raise ValueError('sensor routing needs an explicit sector')
        if any(a.provenance != ('SIMULATED' if facility.scope == 'LAB' else 'REAL') for a in (*graph.assets, *graph.links)):
            raise ValueError('mixed graph provenance')
        catalog = {}
        for sensor in sensors:
            asset = graph.targets.get(sensor.asset)
            if (sensor.id in catalog or not asset or asset.status != 'ACTIVE' or not asset.sector
                    or sensor.publisher not in facility.members or facility.scope == 'ARCHIVE'
                    or (sensor.provenance == 'REAL') != (facility.scope == 'FIELD')):
                raise ValueError('invalid sensor, source or asset registration')
            catalog[sensor.id] = sensor
        if len(catalog) > 512 or any(sum(s.asset == a.id for s in catalog.values()) > 32 for a in graph.targets.values()):
            raise ValueError('local sensor capacity')
        self.sensors = MappingProxyType(catalog)
        for name in self.maps:
            setattr(self, name, {})
        self.attempts = {}

    def history(self, asset, stream, *, as_of=None):
        """Current revisions only. Retrospective view ordered by observation, not arrival."""
        rows = (self.observations[ref] for (dataset, _, _), ref in self.slots.items() if dataset == stream)
        return sorted((r for r in rows if r.asset == asset and (as_of is None or r.time <= as_of)),
                      key=lambda r: (r.observed_at, r.id))

    def insert(self, record):
        if len(self.observations) >= self.retention.measurements:
            raise CapacityError('measurement capacity')
        event = (record.stream, record.sensor, record.event)
        if record.id in self.observations or event in self.events:
            raise ValueError('append conflict')
        self.observations[record.id] = record
        self.events[event] = record.id
        self.slots[record.stream, record.sensor, record.observed_at] = record.id

    def reserve(self, name):
        attr = 'studies' if name == 'reports' else name
        if len(getattr(self, attr)) >= getattr(self.retention, name):
            raise CapacityError('retention capacity')


def _result(status, flags=(), ref=None):
    return dict(status=status, flags=list(flags), id=ref)


def ingest(store, row, stream, adapter, now, *, correction=False):
    if not isinstance(row, dict) or not REQUIRED <= row.keys() or row.keys() - REQUIRED - {'replaces'}:
        return _result('REJECTED', ('ROW_SHAPE',))
    if (not all(identifier(row[k]) for k in ('sensor', 'event', 'basis'))
            or not isinstance(row['unit'], str) or not 0 < len(row['unit']) <= 24
            or not all(c.isascii() and (c.isalnum() or c in '/%_-') for c in row['unit'])
            or row['quality'] not in ('GOOD', 'SUSPECT', 'OFFLINE', 'MISSING')
            or (row['value'] is not None and not number(row['value']))):
        return _result('REJECTED', ('ROW_FORMAT',))
    sensor = store.sensors.get(row['sensor'])
    if not sensor:
        return _result('REJECTED', ('UNKNOWN_SENSOR',))
    try:
        observed = moment(row['observed_at'])
    except ValueError:
        return _result('REJECTED', ('TIMESTAMP',))
    key = (stream, sensor.id, row['event'])
    fingerprint = digest(row)
    previous = store.observations.get(store.events.get(key))
    if previous:
        if previous.payload_sha256 == fingerprint:
            return _result('DUPLICATE', ref=previous.id)
        return _result('REJECTED', ('EVENT_CONFLICT',))
    at = row['observed_at']
    incumbent = store.observations.get(store.slots.get((stream, sensor.id, at)))
    revised = 'replaces' in row
    if revised and (not correction or not incumbent or row['replaces'] != incumbent.id):
        return _result('REJECTED', ('REVISION_DENIED',))
    ch = CHANNELS[sensor.kind]
    flags = []
    raw = row['value']
    value = None
    if row['basis'] != ch.basis:
        flags.append('BASIS_MISMATCH')
    if raw is None:
        flags.append('MISSING')
        if row['unit'] not in ch.factors:
            flags.append('INVALID_UNIT')
    else:
        try:
            value = ch.normalize(raw, row['unit'])
        except ValueError as error:
            flags.append(str(error))
    if row['quality'] != 'GOOD':
        flags.append('DEVICE_' + row['quality'])
    age = (now - observed).total_seconds()
    if age < 0:
        flags.append('CLOCK_DRIFT' if -age > store.site.policy.drift_s else 'FUTURE')
    elif stream == 'live' and age > sensor.freshness_s:
        flags.append('STALE')
    cal = sensor.calibration
    if not cal:
        flags.append('NO_CALIBRATION')
    elif not cal.valid_from <= at < cal.expires:
        flags.append('CALIBRATION_INVALID')
    if value is not None and sensor.envelope and not sensor.envelope[0] <= value <= sensor.envelope[1]:
        flags.append('OUTSIDE_INSTRUMENT_RANGE')
    if incumbent and not revised:
        if (incumbent.value, incumbent.reported_quality, incumbent.validation.usable) == (value, row['quality'], True) and not flags:
            return _result('DUPLICATE', ref=incumbent.id)
        flags.append('CONFLICT')
    usable = not flags
    unusual = usable and ((sensor.low is not None and value < sensor.low)
                          or (sensor.high is not None and value > sensor.high))
    if unusual:
        flags.append('UNUSUAL')
    if any(d == stream and s == sensor.id and t > at
           and not {'FUTURE', 'CLOCK_DRIFT'}.intersection(store.observations[ref].validation.flags)
           for (d, s, t), ref in store.slots.items()):
        flags.append('OUT_OF_ORDER')
    quality = 'QUARANTINED' if not usable else 'WATCH' if unusual else 'VALID'
    validation = Validation(quality, tuple(flags), usable)
    mid = digest([store.site.id, *key, fingerprint])
    asset = store.graph.targets[sensor.asset]
    origin = sensor.provenance
    if value is None:
        origin = 'UNAVAILABLE'
    elif sensor.provenance == 'REAL' and row['unit'] != ch.unit:
        origin = 'DERIVED'
    record = Measurement(mid, store.site.id, asset.sector, asset.id, sensor.id, row['event'], stream,
                         sensor.kind, at, utc_text(now), raw, row['unit'], row['basis'], row['quality'],
                         value, ch.unit, ch.basis, sensor.provider, sensor.source, sensor.provenance, cal,
                         adapter, validation, incumbent.version + 1 if incumbent else 1,
                         row.get('replaces'), f"units-v1:{row['unit']}:{ch.unit}", fingerprint,
                         origin, mid, sensor.policy_ref)
    store.insert(record)
    return _result(quality, flags, mid)


@dataclass(frozen=True)
class CSVMapping:
    columns: dict
    timestamp_format: str

    def parse(self, data):
        """A whole file is one bounded job. Syntax errors reject that job before writes."""
        if (not isinstance(data, str) or len(data) > MAX_BODY_BYTES or len(data.encode()) > MAX_BODY_BYTES
                or not isinstance(self.columns, dict) or set(self.columns) != REQUIRED
                or not all(isinstance(v, str) and 0 < len(v) <= 64 for v in self.columns.values())
                or len(set(self.columns.values())) != len(REQUIRED)
                or self.timestamp_format not in ('UTC_SECONDS', 'ISO_OFFSET')):
            raise ValueError('invalid import contract')
        reader = csv.reader(io.StringIO(data, newline=''), strict=True)
        header = next(reader, [])
        if len(set(header)) != len(header) or not set(self.columns.values()) <= set(header):
            raise ValueError('missing or duplicate columns')
        rows = []
        for fields in reader:
            if len(rows) == MAX_BATCH:
                raise ValueError('split import')
            if len(fields) != len(header):
                rows.append({})
                continue
            values = dict(zip(header, fields))
            row = {key: values[col] for key, col in self.columns.items()}
            try:
                row['value'] = None if row['value'] == '' else float(row['value'])
                if row['value'] is not None and not math.isfinite(row['value']):
                    raise ValueError('nonfinite')
                if self.timestamp_format == 'ISO_OFFSET':
                    time = datetime.fromisoformat(row['observed_at'])
                    if time.tzinfo is None or time.microsecond:
                        raise ValueError('explicit offset and integral seconds required')
                    row['observed_at'] = utc_text(time.astimezone(timezone.utc))
            except (ValueError, OverflowError):
                row = {}
            rows.append(row)
        if not rows or not within_limits(rows):
            raise ValueError('empty or oversized CSV batch')
        return rows


class Broker(Protocol):
    def connect(self, address: str) -> None: ...
    def subscribe(self, topic: str) -> None: ...
    def disconnect(self) -> None: ...


class MQTTAdapter:
    """Offline connector. Peer identity must be attested by a trusted gateway, not JSON."""
    live_connectivity = 'UNAVAILABLE'

    def __init__(self, api, broker: Broker, address, topics):
        if (not identifier(address) or not 1 <= len(topics) <= 512
                or any(not isinstance(t, str) or not t.startswith('telemetry/') or len(t) > 256
                       or not all(identifier(part) for part in t.split('/'))
                       or sid not in api.store.sensors for t, sid in topics.items())):
            raise ValueError('exact telemetry bindings required')
        self.api, self.broker, self.address = api, broker, address
        self.topics = MappingProxyType(dict(topics))
        self.connected = False
        self.failures = 0

    def connect(self):
        # One attempt per explicit caller tick, never auto-publish or replay on reconnect.
        self.connected = False
        try:
            self.broker.connect(self.address)
            for topic in self.topics:
                self.broker.subscribe(topic)
        except OSError:
            self.disconnected()
            return False
        self.connected = True
        return True

    def disconnected(self):
        self.connected = False
        self.failures += 1
        try:
            self.broker.disconnect()
        except OSError:
            pass

    def receive(self, actor, topic, body):
        from backend.api import ApiResponse
        if not self.connected:
            return ApiResponse(503, {'code': 'DISCONNECTED', 'error': 'connector offline'})
        try:
            if type(body) is not bytes:
                raise ValueError('bytes required')
            row = decode_object(body)
        except (ValueError, RecursionError):
            return ApiResponse(422, {'code': 'INVALID_JSON', 'error': 'invalid telemetry'})
        if not isinstance(topic, str) or topic not in self.topics or row.get('sensor') != self.topics[topic]:
            return ApiResponse(403, {'code': 'NOT_AUTHORIZED', 'error': 'telemetry unavailable'})
        return self.api.receive_mqtt(actor, row)
