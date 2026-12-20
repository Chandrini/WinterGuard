"""Deterministic, finite LAB-only telemetry player. It never issues a plant command."""
from datetime import timedelta
from threading import Event, Thread
from uuid import uuid4

from backend.limits import within_limits
from backend.store import utc_text, to_json_safe
from backend.phase3.model import Sensor, Calibration, CHANNELS, number, identifier, moment, digest
from backend.phase3.incidents import require, monitor
from .diagnostics import Policy, evaluate, policy
from .events import emit

MAX_STREAMS = 16
MAX_SENSORS = 64
MAX_FRAMES = 2048
METHOD = 'piecewise-linear-v1'
FAULTS = ('drop', 'missing', 'stale', 'invalid', 'implausible', 'stuck', 'jump', 'disagreement', 'clear')


def valid_step(value, maximum):
    return type(value) is int and 1 <= value <= maximum


def register(api, actor, data, now):
    store = api.store
    require(set(data) == {'operation_id', 'sensors'} and type(data['sensors']) is list and 1 <= len(data['sensors']) <= 16)
    require(len(store.virtual)+len(data['sensors']) <= MAX_SENSORS, 507, 'VIRTUAL_CAPACITY')
    expected = {'sensor', 'kind', 'asset', 'unit', 'basis', 'interval_s', 'freshness_s', 'role', 'uncertainty_si',
                'calibration_s', 'points', 'low', 'high', 'diagnostics'}
    ids = []
    for spec in data['sensors']:
        require(isinstance(spec, dict) and set(spec) == expected)
        require(all(identifier(spec[k]) for k in ('sensor', 'kind', 'asset', 'role')))
        sid, kind = spec['sensor'], spec['kind']
        require(sid not in store.sensors and sid not in ids, 409, 'SENSOR_EXISTS')
        target = api._asset(actor, spec['asset'])
        require(target.sector and target.status == 'ACTIVE' and kind in CHANNELS)
        require(len(store.sensors) < 512 and sum(s.asset == target.id for s in store.sensors.values()) < 32,
                507, 'VIRTUAL_CAPACITY')
        channel = CHANNELS[kind]
        require(type(spec['unit']) is str and spec['unit'] in channel.factors and spec['basis'] == channel.basis)
        require(valid_step(spec['interval_s'], 3600) and valid_step(spec['freshness_s'], 86400)
                and valid_step(spec['calibration_s'], 31536000))
        require(number(spec['uncertainty_si']) and spec['uncertainty_si'] >= 0)
        pts = spec['points']
        require(isinstance(pts, list) and 1 <= len(pts) <= 12 and isinstance(spec['diagnostics'], dict))
        previous = -1
        try:
            for pair in pts:
                require(type(pair) is list and len(pair) == 2 and type(pair[0]) is int
                        and previous < pair[0] <= 1024 and number(pair[1]) and abs(pair[1]) <= 1e20)
                channel.normalize(pair[1], spec['unit'])
                previous = pair[0]
            require(pts[0][0] == 0)
            rule = Policy(role=spec['role'], reference='LAB-v1', **spec['diagnostics'])
            for other in store.sensors.values():
                if (other.asset, other.kind) == (target.id, kind):
                    require(policy(store, other.id).role == rule.role, 422, 'INCOMPATIBLE_ROLE')
            expires = now+timedelta(seconds=spec['calibration_s'])
            cal = Calibration('synthetic-window', utc_text(now), utc_text(expires), spec['uncertainty_si'])
            sensor = Sensor(sid, target.id, kind, 'virtual', actor.subject, 'SIMULATED', METHOD, cal,
                            spec['freshness_s'], 'LAB-only', spec['low'], spec['high'])
        except (ValueError, TypeError, OverflowError):
            require(False, 422, 'INVALID_SENSOR')
        store.virtual[sid] = dict(sensor=sensor, profile=spec, policy=to_json_safe(rule), registered=utc_text(now))
        store.reload_sensors()
        ids.append(sid)
        emit(store, 'VIRTUAL_REGISTERED', target.id, 'player', dict(sensor=sid, profile=digest(spec)))
    return dict(registered=ids, provenance='SIMULATED', method=METHOD)


def create(store, actor, data):
    require(set(data) == {'operation_id', 'id', 'scenario', 'sensors', 'speed', 'samples'})
    name, ids = data['id'], data['sensors']
    require(identifier(name) and identifier(data['scenario']) and type(ids) is list and 1 <= len(ids) <= 16
            and all(map(identifier, ids)) and len(set(ids)) == len(ids))
    require(len(store.streams) < MAX_STREAMS, 507, 'STREAM_CAPACITY')
    require(name not in store.streams, 409, 'STREAM_EXISTS')
    require(valid_step(data['samples'], 256))
    require(all(k in store.virtual and store.sensors[k].publisher == actor.subject for k in ids), 403, 'NOT_PUBLISHER')
    check_speed(store, ids, data['speed'])
    stream = dict(id=name, scenario=data['scenario'], sensors=ids, owner=actor.subject, version=1, state='CREATED',
                  speed=data['speed'], samples=data['samples'], cycle=0, counts={}, due={}, faults={}, last={},
                  profile_hash=digest([store.virtual[k]['profile'] for k in ids]), provenance='SIMULATED')
    return save(store, stream)


def check_speed(store, ids, speed):
    require(type(speed) is int and speed in (1, 2, 4)
            and all(store.virtual[sid]['profile']['interval_s']%speed == 0 for sid in ids))


def save(store, stream):
    store.streams[stream['id']] = stream
    receipt = {k:stream[k] for k in ('id', 'state', 'version', 'cycle', 'speed', 'provenance')}
    emit(store, 'STREAM_CHANGED', None, 'player', receipt)
    return receipt


def control(store, actor, key, action, data, now):
    stream = store.streams.get(key)
    require(stream and stream['owner'] == actor.subject, 403, 'UNAVAILABLE_RESOURCE')
    extra = {'fault':{'sensor', 'fault', 'value'}, 'speed':{'speed'}}.get(action, set())
    require(set(data) == {'operation_id', 'expected_version'} | extra and type(data['expected_version']) is int)
    require(data['expected_version'] == stream['version'], 409, 'STALE_VERSION')
    state = stream['state']
    allowed = {'start':('CREATED',), 'resume':('PAUSED',), 'pause':('RUNNING',),
               'stop':('RUNNING', 'PAUSED'), 'cancel':('CREATED', 'RUNNING', 'PAUSED'),
               'restart':('STOPPED', 'FINISHED'), 'speed':('CREATED', 'RUNNING', 'PAUSED'),
               'fault':('RUNNING', 'PAUSED')}
    require(state in allowed[action], 409, 'INVALID_STATE')
    new = dict(stream, version=stream['version']+1)
    if action in ('start', 'resume', 'restart'):
        for other in store.streams.values():
            require(other['id'] == key or other['state'] not in ('RUNNING', 'PAUSED')
                    or not set(other['sensors']).intersection(stream['sensors']), 409, 'CHANNEL_RESERVED')
        if action != 'resume':
            new.update(counts={k:0 for k in stream['sensors']}, cycle=stream['cycle']+1, last={}, faults={})
        # Neither a quick pause nor restarting a completed cycle creates an
        # extra UTC slot. The next due time survives a checkpoint and a pause.
        due = {}
        for sid in stream['sensors']:
            due[sid] = max([utc_text(now)] + [row['due'][sid] for row in store.streams.values()
                                                 if sid in row['due']])
        new.update(state='RUNNING', reason=None, active_since=utc_text(now), due=due)
    elif action == 'speed':
        check_speed(store, stream['sensors'], data['speed'])
        new['speed'] = data['speed']
    elif action == 'fault':
        sid, fault = data['sensor'], data['fault']
        require(identifier(sid) and sid in stream['sensors'] and fault in FAULTS)
        faults = stream['faults'].copy()
        if fault in ('jump', 'disagreement', 'implausible'):
            require(number(data['value']) and abs(data['value']) <= 1e20)
            if fault == 'implausible':
                sensor = store.sensors[sid]
                try:
                    CHANNELS[sensor.kind].normalize(data['value'], store.virtual[sid]['profile']['unit'])
                except ValueError:
                    pass
                else:
                    require(False, 422, 'VALUE_NOT_IMPLAUSIBLE')
        else:
            require(data['value'] is None)
        if fault == 'clear':
            faults.pop(sid, None)
        else:
            require(fault != 'stuck' or sid in stream['last'], 409, 'NO_PRIOR_SAMPLE')
            faults[sid] = dict(fault=fault, value=data['value'])
        new['faults'] = faults
    else:
        new['state'] = {'pause':'PAUSED', 'stop':'STOPPED', 'cancel':'CANCELLED'}[action]
    return save(store, new)


def waveform(profile, index):
    points = profile['points']
    for (a, x), (b, y) in zip(points, points[1:]):
        if index < b:
            if profile['kind'] == 'blower_state':
                return x
            return x+(y-x)*(index-a)/(b-a)
    return points[-1][1]


def tick(api, actor, key, now):
    """At most one due sample per channel; missed wall-clock slots are not fabricated."""
    store = api.store
    old = store.streams.get(key)
    require(old and old['owner'] == actor.subject, 403, 'UNAVAILABLE_RESOURCE')
    require(old['state'] == 'RUNNING', 409, 'INVALID_STATE')
    stream = dict(old, counts=old['counts'].copy(), due=old['due'].copy(), last=old['last'].copy())
    rows, origins, silent = [], [], set()
    for sid in stream['sensors']:
        count = stream['counts'][sid]
        if count >= stream['samples'] or moment(stream['due'][sid]) > now:
            continue
        profile = store.virtual[sid]['profile']
        sensor = store.sensors[sid]
        require(sensor.publisher == actor.subject and sensor.provenance == 'SIMULATED', 403, 'NOT_PUBLISHER')
        dt = profile['interval_s']//stream['speed']
        stream['due'][sid] = utc_text(now+timedelta(seconds=dt))
        stream['counts'][sid] += 1
        fault = stream['faults'].get(sid, {})
        mode = fault.get('fault')
        if mode == 'drop':
            silent.add(sensor.asset)
            continue
        value = waveform(profile, count)
        at, unit, quality = now, profile['unit'], 'GOOD'
        if mode == 'missing':
            value, quality = None, 'MISSING'
        elif mode == 'invalid':
            unit = 'INVALID'
        elif mode == 'stale':
            at = now-timedelta(seconds=sensor.freshness_s+1)
        elif mode == 'stuck':
            value = stream['last'][sid]
        elif mode in ('jump', 'disagreement', 'implausible'):
            value = fault['value']
        if value is not None:
            stream['last'][sid] = value
        origin = dict(scenario=stream['scenario'], stream=key, cycle=stream['cycle'], index=count,
                      method=METHOD, configuration=stream['profile_hash'], fault=mode, provenance='SIMULATED',
                      uncertainty_si=profile['uncertainty_si'], speed=stream['speed'])
        origins.append(origin)
        rows.append(dict(sensor=sid, event=digest([key, stream['cycle'], sid, count]), observed_at=utc_text(at),
                         value=value, unit=unit, basis=profile['basis'], quality=quality))
    if not rows and not silent:
        require(False, 409, 'NOT_DUE')
    require(len(store.frames) < MAX_FRAMES, 507, 'FRAME_CAPACITY')
    job = None
    if rows:
        packet = dict(operation_id=digest(['frame-v1', key, stream['cycle'], stream['counts']]), rows=rows)
        require(within_limits(packet))
        # This is the canonical Phase 3 batch route, including publisher and idempotency checks.
        reply = api.ingest_virtual(actor, packet, now)
        job = reply['job']
        for result, origin in zip(reply['results'], origins):
            if result['id'] and result['status'] != 'DUPLICATE':
                store.generated[result['id']] = origin
    for asset in sorted(silent - {store.sensors[row['sensor']].asset for row in rows}):
        evaluate(store, asset, now)
        monitor(store, actor, asset, now)
    if all(count >= stream['samples'] for count in stream['counts'].values()):
        stream['state'] = 'FINISHED'
    stream['version'] += 1
    receipt = save(store, stream)
    frame = dict(receipt, at=utc_text(now), job=job, counts=stream['counts'], faults=stream['faults'],
                 transmitted=len(rows), scenario=stream['scenario'])
    store.frames[len(store.frames)+1] = frame
    return frame


class Playback:
    """One bounded cooperative scheduler per store; no task is auto-restarted."""
    def __init__(self, api, actor, cycles=60, period=1.):
        if not valid_step(cycles, 300) or not number(period) or not .1 <= period <= 60:
            raise ValueError('invalid job limits')
        self.api, self.actor = api, actor
        self.cycles, self.period = cycles, period
        self.stop = Event()
        self.outcomes = []
        self.thread = Thread(target=self._run, daemon=True, name='winterguard-playback')

    def start(self):
        if not self.api.store.scheduler.acquire(blocking=False):
            raise RuntimeError('player busy')
        try:
            self.thread.start()
        except BaseException:
            self.api.store.scheduler.release()
            raise
        return self

    def _run(self):
        store = self.api.store
        try:
            for iteration in range(self.cycles):
                if self.stop.is_set():
                    break
                with store.lock:
                    now = store.now()
                    due = [key for key, s in store.streams.items() if s['owner'] == self.actor.subject
                           and s['state'] == 'RUNNING' and any(s['counts'][k] < s['samples']
                           and moment(t) <= now for k, t in s['due'].items())]
                for key in due:
                    if self.stop.is_set():
                        break
                    reply = self.api.v2(self.actor, 'POST', self.api.base+'streams/'+key+'/tick',
                                        {'operation_id':uuid4().hex})
                    self.outcomes.append((key, reply.status_code))
                    if reply.status_code not in (201, 409):
                        return
                if iteration+1 < self.cycles and self.stop.wait(self.period):
                    break
        finally:
            store.scheduler.release()

    def cancel(self):
        self.stop.set()
        self.thread.join(timeout=5)
        return not self.thread.is_alive()
