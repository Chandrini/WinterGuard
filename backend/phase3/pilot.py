"""Event-time retrospective replay. No prospective evidence, equipment or pilot claims."""
from datetime import timedelta
from .calibration import metrics
from .forecast import component
from .model import digest, identifier, moment
from .monitoring import assess
from backend.store import to_json_safe, utc_text

SCENARIOS = {
    'normal winter': 'S0', 'extreme cold': 'S2', 'high humidity': 'S1 saturated gas boundary',
    'condensate accumulation': 'S1', 'freezing': 'cold / S3', 'hydraulic restriction': 'S3',
    'blower failure': 'S4', 'sensor failure': 'S5 / sensor_loss',
    'missing observations': 'freshness sweep', 'conflicting observations': 'quarantine and consistency',
    'recovery and thawing': 'thaw and separate human hold workflow',
}
REQUIREMENTS = {
    'offline_fixture_replay': ('READY', 'LAB only, local regression evidence'),
    'data_pipeline': ('CONDITIONAL', 'approved channel mappings, timestamp basis and site limits'),
    'site_survey': ('UNAVAILABLE', 'asset IDs, topology, elevations, geometry, drain surveys, equipment curves'),
    'instrumentation': ('UNAVAILABLE', 'calibrated synchronized gas, pressure, temperature, water and meteorology'),
    'hardware_gateway': ('UNAVAILABLE', 'operator approved read-only isolated gateway'),
    'communications': ('UNAVAILABLE', 'authenticated telemetry, UTC synchronization, outage and replay drill'),
    'calibration': ('UNAVAILABLE', 'traceable certificates and regime-specific field comparisons'),
    'validation': ('UNAVAILABLE', 'independent winters, event logs and prospective pilot assessment'),
    'procedures': ('CONDITIONAL', 'site approval of access, escalation, inspection, review and fallback'),
    'security': ('UNAVAILABLE', 'identity, transport security, durable transaction and audit, backup drill'),
    'training': ('UNAVAILABLE', 'qualified operator and duty lead exercises'),
    'authorization': ('UNAVAILABLE', 'independent reviews and written project and operator approvals'),
}


def readiness():
    return dict(status='UNAVAILABLE', pilot_started=False, advisory_only=True,
                requirements={k: dict(status=v[0], needs=v[1]) for k, v in REQUIREMENTS.items()},
                matrix=[dict(scenario=k, exercise=v, provenance='SIMULATED', field_evidence='UNAVAILABLE')
                        for k, v in SCENARIOS.items()])


def event_score(detections, labels, start, end, observed=None):
    if labels is None:
        return dict(status='UNAVAILABLE', reason='no independent event log; absence is not a negative label')
    if (not isinstance(labels, dict) or set(labels) != {'source', 'complete', 'events', 'sensor'}
            or not identifier(labels['sensor'])
            or not identifier(labels['source']) or labels['complete'] is not True
            or not isinstance(labels['events'], list) or len(labels['events']) > 32):
        raise ValueError('explicit event coverage required')
    intervals = []
    for record in labels['events']:
        if not isinstance(record, dict) or set(record) != {'start', 'end'}:
            raise ValueError('event interval required')
        left, right = moment(record['start']), moment(record['end'])
        if not start <= left <= right <= end or intervals and left <= intervals[-1][1]:
            raise ValueError('disjoint ordered windows in coverage period required')
        intervals.append((left, right))
    delays, missed, unobservable = [], [], []
    for left, right in intervals:
        if observed is not None and not any(left <= at <= right for at in observed):
            unobservable.append(utc_text(left))
            continue
        hit = next((d for d in detections if left <= d <= right), None)
        if hit is None:
            missed.append(utc_text(left))
        else:
            delays.append((hit - left).total_seconds())
    false = [utc_text(d) for d in detections if not any(l <= d <= r for l, r in intervals)]
    return dict(status='RETROSPECTIVE', labels=labels, false_positives=false, missed=missed,
                delays_s=delays, covered_events=len(intervals) - len(unobservable), no_coverage=unobservable,
                assumption='Caller asserts complete independent label coverage; not independently verified.')


def backtest(store, asset, stream, parameters, dt, labels=None):
    if stream == 'live' or not identifier(stream) or type(dt) is not int or dt not in (30, 60, 120):
        raise ValueError('bounded retrospective dataset required')
    rows = store.history(asset, stream)
    epochs = sorted({r.time for r in rows})
    if not 2 <= len(epochs) <= 96 or len(rows) > 512:
        raise ValueError('need 2..96 observation times and at most 512 rows per job')
    if labels is not None:
        if not isinstance(labels, dict) or not identifier(labels.get('sensor')):
            raise ValueError('explicit monitored sensor needed for event attribution')
        target = labels['sensor']
        if not any(r.sensor == target for r in rows):
            raise ValueError('unknown historical target')
    else:
        target = None
    series, detections, comparisons, observed = [], [], [], []
    alarming = False
    for at in epochs:
        past = [r for r in rows if r.time <= at]
        assessment = assess(store, asset, at, stream, past)
        # Score only the named channel's actual sampling instants. A simultaneous
        # persistent alarm on a different channel must not advance detection time.
        if target is None or any(r.time == at and r.sensor == target and r.validation.usable for r in past):
            observed.append(at)
            watch = (assessment['severity'] == 'WATCH' if target is None
                     else assessment['health'][target] == 'WATCH')
            if watch and not alarming:
                detections.append(at)
            alarming = watch
        replay = component(store, asset, at, parameters, (), 'baseline', dt, 1, stream=stream, rows=past)
        step = dict(at=utc_text(at), severity=assessment['severity'], triggers=assessment['triggers'],
                    status=replay['status'], missing=replay['missing'],
                    input_ids=[r['id'] for r in replay['inputs']])
        if replay['status'] == 'SIMULATED':
            step['prediction'] = replay['result']
            next_time = at + timedelta(seconds=dt)
            targets = [r for r in rows if r.kind == 'ice_mass' and r.time == next_time and r.validation.usable]
            if len(targets) == 1:
                pair = step['prediction']['ice_kg'], targets[0].value
                comparisons.append(pair)
                step.update(target_id=targets[0].id, error_kg=pair[0] - pair[1])
        series.append(step)
    scores = event_score(detections, labels, epochs[0], epochs[-1], observed)
    result = dict(facility=store.site.id, asset=asset, stream=stream, mode='RETROSPECTIVE',
                  scope=store.site.scope, output_provenance='SIMULATED', dt_s=dt,
                  model=replay['model'], parameter_set=to_json_safe(parameters),
                  policy=to_json_safe(store.site.policy), input_ids=sorted(r.id for r in rows),
                  observations=[r.provenance for r in rows], steps=series, ice_kg=metrics(comparisons),
                  detection_onsets=list(map(utc_text, detections)), detection=scores,
                  limitations=['Current revisions replayed in event time, not original arrival order.',
                               'WATCH onsets, not confirmed diagnoses. Unlabelled periods are not scored.',
                               'No interpolation; unknown input windows and missing next-step targets are not scored.',
                               'Closed pool, constant wall; no live forecast, no holdout or field claim.'])
    result['replay_sha256'] = digest(result)
    return result
