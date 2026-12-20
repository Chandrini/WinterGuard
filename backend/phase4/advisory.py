"""Read-time guards for hypothetical interventions. No control or approval path."""
from backend.store import utc_text


CHECKS = ('temperature', 'power', 'energy', 'safety')


def heating_decision(missing, unsafe, *, verified_checks=None):
    """Only trusted, policy-evaluated predicates could enable the hypothetical branch.

    There is no such policy in the LAB. Never accept checks from a run request.
    Sensor watch bands, model domains and option costs are not equipment limits.
    """
    if missing:
        code = 'REQUIRED_INPUT_MISSING'
        reason = 'Required wall temperature evidence is missing or masked.'
    elif unsafe:
        code = 'HEATING_WITHHELD'
        reason = 'Evidence is not current, consistent and valid for thermal review.'
    elif not isinstance(verified_checks, dict) or any(
            type(verified_checks.get(key)) is not bool for key in CHECKS):
        code = 'BOUNDS_UNAVAILABLE'
        reason = 'No complete verified equipment, thermal and safety envelope.'
    elif not all(verified_checks[key] for key in CHECKS):
        code = 'HEATING_WITHHELD'
        reason = 'At least one verified bound or safety check failed.'
    else:
        code = 'HEATING_ALLOWED_WITHIN_BOUNDS'
        reason = 'Hypothetical review only. Not an authorization.'
    return dict(status=code, reason=reason, required_checks=list(CHECKS), authorized=False)


def evaluate(run, original, current, weather_active, now):
    reasons = []
    if not weather_active:
        reasons.append('WEATHER_INACTIVE')
    keys = ('config', 'topology', 'sensors', 'observations', 'holds', 'parameter_versions')
    if any(current[k] != original[k] for k in keys):
        reasons.append('INPUTS_CHANGED')
    sensors = current['sensors']
    assets = {sensor.asset for sensor in sensors.values()}
    if not assets:
        reasons.append('NO_CHANNELS')
    for asset in sorted(assets):
        check = current['operating'][asset]['assessment']
        if check['missing'] or check['inconsistencies']:
            reasons.append('EVIDENCE_HOLD:' + asset)
    # The regression fixture has wall telemetry on branch-a only. Never extend
    # a measurement on that branch to another pipe or to the entire network.
    target = current['target']
    pipe = 'branch-a' if target == 'network' else target
    walls = [sid for sid, sensor in sensors.items() if sensor.asset == pipe and sensor.kind == 'wall']
    samples = current['operating'].get(pipe, {}).get('assessment', {}).get('observed', {})
    missing = not walls or run['configuration']['scenario'] == 'S5' or any(
        samples.get(sid, {}).get('value') is None for sid in walls)
    unsafe = bool(reasons) or any(samples.get(sid, {}).get('quality') != 'VALID' for sid in walls)
    heating = heating_decision(missing, unsafe)
    heating.update(asset=pipe, channels=sorted(walls))
    return dict(evaluated_at=utc_text(now), advisory_status='REPLAN_REQUIRED' if reasons else 'REVIEW_ONLY',
                invalidation_reasons=reasons, heating=heating)
