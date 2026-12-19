"""Conservative remote evidence states. No equipment failure is inferred as fact."""
from dataclasses import dataclass

from backend.limits import CapacityError
from backend.store import utc_text
from backend.phase3.model import identifier, moment, number
from backend.phase3.monitoring import _agree, synced, assess
from .events import emit


@dataclass(frozen=True)
class Policy:
    role: str
    reference: str
    expected_variation: bool = False
    resolution: float | None = None
    minimum: int = 5
    window_s: int = 120
    jump_per_s: float | None = None
    recovery_count: int = 3
    recovery_s: int = 60
    communication_s: int | None = None

    def __post_init__(self):
        if (not identifier(self.role) or not identifier(self.reference)
                or type(self.expected_variation) is not bool
                or any(type(x) is not int or not 1 <= x <= 86400 for x in
                       (self.minimum, self.window_s, self.recovery_s, self.recovery_count))
                or not 4 <= self.minimum <= 32 or not 2 <= self.recovery_count <= 32
                or self.expected_variation and self.resolution is None
                or any(x is not None and (not number(x) or x <= 0) for x in (self.resolution, self.jump_per_s))
                or self.communication_s is not None and (type(self.communication_s) is not int or not 1 <= self.communication_s <= 86400)):
            raise ValueError('invalid diagnostic policy')


def verify_policies(catalog, policies):
    groups = {}
    if set(policies) - set(catalog):
        raise ValueError('unregistered policy')
    for sid, s in catalog.items():
        p = policies.get(sid)
        if not isinstance(p, Policy):
            raise ValueError('explicit per-sensor policy required')
        if groups.setdefault((s.asset, s.kind), p.role) != p.role:
            raise ValueError('use separate monitoring assets for unlike measurement roles')
    return dict(policies)


def policy(store, sid):
    if sid not in store.virtual:
        return store.policies[sid]
    return Policy(**store.virtual[sid]['policy'])


def _basic(sensor, p, rows, now, old, arrival):
    latest = rows[-1] if rows else None
    good = [r for r in rows if r.validation.usable]
    last_good = good[-1] if good else None
    contact = old.get('last_communication')
    if arrival:
        contact = utc_text(now)
    if not contact and rows:
        contact = max(r.ingested_at for r in rows)
    reasons = []
    status = 'HEALTHY'
    if not latest:
        status, reasons = 'UNKNOWN', ['NO_OBSERVATION']
    elif not latest.validation.usable:
        reasons = list(latest.validation.flags)
        status = 'UNAVAILABLE' if latest.raw is None else 'SUSPECT'
        if 'DEVICE_OFFLINE' in reasons:
            status = 'FAILED'
        elif 'STALE' in reasons:
            status = 'STALE'
        elif set(reasons) & {'NO_CALIBRATION', 'CALIBRATION_INVALID'}:
            status = 'UNAVAILABLE'
    elif latest.stale(sensor, now):
        status, reasons = 'STALE', ['OBSERVATION_TOO_OLD']
    elif not sensor.calibration or not sensor.calibration.valid_from <= utc_text(now) < sensor.calibration.expires:
        status, reasons = 'UNAVAILABLE', ['CALIBRATION_INVALID']
    if contact and (now-moment(contact)).total_seconds() > (p.communication_s or 2*sensor.freshness_s):
        status = 'FAILED'
        reasons.append('COMMUNICATION_TIMEOUT')
    if status == 'HEALTHY':
        recent = []
        for r in reversed(rows):
            if not r.validation.usable or recent and (recent[-1].time-r.time).total_seconds() > sensor.freshness_s:
                break
            recent.append(r)
            if len(recent) >= p.minimum and (latest.time-r.time).total_seconds() >= p.window_s:
                break
        if len(recent) >= 2 and p.jump_per_s:
            elapsed = (latest.time-recent[1].time).total_seconds()
            if elapsed > 0 and abs(latest.value-recent[1].value) > p.jump_per_s*elapsed:
                status, reasons = 'SUSPECT', ['RAPID_CHANGE']
        if (p.expected_variation and len(recent) >= p.minimum
                and (latest.time-recent[-1].time).total_seconds() >= p.window_s
                and max(r.value for r in recent)-min(r.value for r in recent) <= p.resolution):
            status = 'SUSPECT'
            reasons.append('STUCK_PATTERN')
    if not reasons and status == 'HEALTHY':
        reasons = ['FRESH_VALID_SIGNAL']
    window = None
    if 'STUCK_PATTERN' in reasons:
        window = dict(first=recent[-1].id, last=recent[0].id, count=len(recent),
                      seconds=(recent[0].time-recent[-1].time).total_seconds(),
                      range_si=max(x.value for x in recent)-min(x.value for x in recent),
                      resolution_si=p.resolution)
    return dict(sensor=sensor.id, asset=sensor.asset, at=utc_text(now), status=status, reasons=reasons,
                last_valid=last_good.id if last_good else None,
                last_valid_at=last_good.observed_at if last_good else None,
                last_communication=contact, evidence=[r.id for r in rows[-max(2, p.minimum):]],
                policy=p.reference, provenance=sensor.provenance, window=window,
                uncertainty='Remote signal evidence only. No assertion of hardware damage or ground truth.')


def channel_rows(channel):
    # Future quarantine is the current problem until a newer receipt supersedes it.
    latest_ingest = max((r.ingested_at for r in channel), default=None)
    return [r for r in channel if not {'FUTURE', 'CLOCK_DRIFT'}.intersection(r.validation.flags)
            or r.ingested_at == latest_ingest]


def evaluate(store, asset, now, arrivals=None):
    arrivals = arrivals or {}
    sensors = [s for s in store.sensors.values() if s.asset == asset]
    rows = {s.id:[] for s in sensors}
    for r in store.history(asset, 'live'):
        rows[r.sensor].append(r)
    reports, groups = {}, {}
    for s in sensors:
        sid = s.id
        p = policy(store, sid)
        old = store.diagnostics.get(sid, {})
        channel = channel_rows(rows[sid])
        rows[sid] = channel
        report = _basic(s, p, channel, now, old, arrivals.get(sid))
        if not channel and not report['last_communication']:
            if any(st['state'] == 'RUNNING' and sid in st['sensors']
                   and (now-moment(st['active_since'])).total_seconds() > (p.communication_s or 2*s.freshness_s)
                   for st in store.streams.values()):
                report.update(status='FAILED', reasons=['NO_INITIAL_COMMUNICATION'])
        reports[sid] = report
        if report['status'] == 'HEALTHY':
            r = channel[-1]
            groups.setdefault((s.kind, r.basis, r.unit, p.role), []).append(r)
    for group in groups.values():
        if len(group) < 2:
            continue
        issue = None
        if not synced(group, store.site.policy.sync_s):
            issue = 'UNALIGNED_PEERS'
        elif all(r.calibration.uncertainty_si is not None for r in group):
            if not _agree(group, [r.value for r in group]):
                issue = 'PEER_DISAGREEMENT'
        else:
            issue = 'PEER_UNCERTAINTY_MISSING'
        if issue:
            for r in group:
                reports[r.sensor].update(status='SUSPECT' if issue == 'PEER_DISAGREEMENT' else 'UNKNOWN',
                                          reasons=[issue], peers=[other.id for other in group])
    for s in sensors:
        sid, p = s.id, policy(store, s.id)
        old = store.diagnostics.get(sid, {})
        report = reports[sid]
        updates = arrivals.get(sid, [])
        flags = sorted({flag for row in updates for flag in row['flags']})
        report['arrival_flags'] = flags
        if any(row['status'] == 'DUPLICATE' for row in updates):
            report['arrival_flags'] = flags + ['DUPLICATE_IGNORED']
        if 'EVENT_CONFLICT' in flags or any(r['status'] == 'REJECTED' for r in updates):
            report.update(status='SUSPECT', reasons=['INPUT_REJECTED'])
        elif 'STALE' in flags and report['status'] == 'HEALTHY':
            report.update(status='STALE', reasons=['STALE_ARRIVAL'])
        elif 'OUT_OF_ORDER' in flags and report['status'] == 'HEALTHY':
            report.update(status='SUSPECT', reasons=['LATE_OBSERVATION'])
        streak = list(old.get('recovery', []))
        latest = rows[sid][-1] if rows[sid] else None
        # An unswept gap still interrupts availability. Duplicates and sweeps
        # do not increment the streak; only a distinct fresh observation can.
        contact = old.get('last_communication')
        last = old.get('last_valid_at')
        gap = bool(old.get('status') == 'HEALTHY' and (
            contact and (now-moment(contact)).total_seconds() > (p.communication_s or 2*s.freshness_s)
            or last and (now-moment(last)).total_seconds() > s.freshness_s))
        if report['status'] != 'HEALTHY':
            streak = []
        elif old and (old['status'] != 'HEALTHY' or gap):
            if latest and any(r['id'] == latest.id and r['status'] in ('VALID', 'WATCH') for r in updates):
                if streak and (latest.time-moment(streak[-1])).total_seconds() > s.freshness_s:
                    streak = []
                if not streak or latest.observed_at > streak[-1]:
                    streak.append(latest.observed_at)
                    if len(streak) > 64:
                        streak = streak[:1]+streak[-63:]
            if len(streak) < p.recovery_count or (moment(streak[-1])-moment(streak[0])).total_seconds() < p.recovery_s:
                report.update(status='SUSPECT', reasons=['RECOVERY_HOLD'])
                if gap:
                    report['reasons'].append('UNOBSERVED_GAP')
            else:
                report['reasons'] = ['RECOVERY_VERIFIED']
        report['recovery'] = streak if report['status'] != 'HEALTHY' else []
        changed = old.get('status') != report['status']
        if len(store.diagnostic_history) >= 40000:
            raise CapacityError('diagnostic history')
        store.diagnostic_history[len(store.diagnostic_history)+1] = report
        store.diagnostics[sid] = report
        if changed:
            data = dict(sensor=sid, status=report['status'], reasons=report['reasons'])
            emit(store, 'DIAGNOSTIC_CHANGED', asset, 'diagnostics', data)
            if report['status'] == 'STALE':
                emit(store, 'SENSOR_STALE', asset, 'diagnostics', data)
            if report['status'] not in ('HEALTHY', 'UNKNOWN'):
                emit(store, 'ALERT_GENERATED', asset, 'diagnostics', data)
    risk = assess(store, asset, now)
    key = (risk['severity'], tuple(risk['triggers']))
    if store.risk_log.get(asset) != key:
        store.risk_log[asset] = key
        emit(store, 'ASSET_RISK_CHANGED', asset, 'rules', dict(severity=key[0], triggers=list(key[1])))
    return reports


def as_known(store, sid, now, rows, old):
    """Read-only aging; transitions become durable on the next tick/ingestion/sweep."""
    probe = _basic(store.sensors[sid], policy(store, sid), rows, now, old, None)
    if old and (old['at'] == utc_text(now) or probe['status'] == 'HEALTHY' or old['status'] == 'FAILED'):
        return dict(old, at=utc_text(now))
    return probe


def current(store, sid, now):
    rows = [r for r in store.history(store.sensors[sid].asset, 'live') if r.sensor == sid]
    return as_known(store, sid, now, channel_rows(rows), store.diagnostics.get(sid, {}))
