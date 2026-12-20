"""Decision surfaces only see currently eligible measurements, never hidden state."""
from collections import defaultdict
from datetime import timedelta
from math import fsum

from backend.store import utc_text
from physics.condensate.model import saturation_vapour_pressure_pa
from .model import derived, moment

HYPOTHESES = ('condensate accumulation', 'frozen condensate', 'blower failure', 'pump failure',
              'high liquid level', 'pipe deformation', 'obstruction', 'air intrusion', 'instrument failure')


def synced(items, tolerance):
    return bool(items) and (max(r.time for r in items) - min(r.time for r in items)).total_seconds() <= tolerance


def _agree(items, values):
    uncertainties = [r.calibration.uncertainty_si for r in items]
    if None in uncertainties:
        return max(values) == min(values)
    # Overlapping stated intervals; never interpret a missing uncertainty as an accuracy claim.
    return max(v - u for v, u in zip(values, uncertainties)) <= min(v + u for v, u in zip(values, uncertainties))


def signals(store, asset, now, stream='live', history=None):
    rows = store.history(asset, stream) if history is None else history
    latest = {}
    invalid_clock = {}
    for r in rows:
        if 'CLOCK_DRIFT' in r.validation.flags or 'FUTURE' in r.validation.flags:
            if r.sensor not in invalid_clock or r.ingested_at >= invalid_clock[r.sensor].ingested_at:
                invalid_clock[r.sensor] = r
        elif r.time <= now:
            latest[r.sensor] = r
    # A bad future timestamp must neither mask the outage with an old good value
    # nor monopolize the channel indefinitely. Require a later received replacement.
    if stream == 'live':
        for key, bad in invalid_clock.items():
            if key not in latest or latest[key].ingested_at <= bad.ingested_at:
                latest[key] = bad
    by_kind = defaultdict(list)
    health, issues = {}, []
    for sid, s in store.sensors.items():
        if s.asset != asset:
            continue
        r = latest.get(sid)
        if not r:
            health[sid] = 'MISSING'
        elif not r.validation.usable:
            health[sid] = 'QUARANTINED'
        elif r.stale(s, now):
            health[sid] = 'STALE'
        elif not s.calibration or not s.calibration.valid_from <= utc_text(now) < s.calibration.expires:
            health[sid] = 'CALIBRATION_INVALID'
        elif (stream == 'live' and hasattr(store, 'diagnostic_hold')
              and store.diagnostic_hold(sid, now)):
            health[sid] = 'DIAGNOSTIC_HOLD'
        else:
            health[sid] = r.validation.quality
            by_kind[s.kind].append(r)
    valid = {}
    sync = store.site.policy.sync_s
    for kind, group in by_kind.items():
        if not synced(group, sync) or not _agree(group, [r.value for r in group]):
            issues.append(f'{kind}:inconsistent redundant channels')
        else:
            valid[kind] = max(group, key=lambda r: (r.time, r.sensor))
    gases = [valid[k] for k in ('methane', 'carbon_dioxide', 'oxygen') if k in valid]
    if gases and (not synced(gases, sync) or fsum(r.value for r in gases) > 1.0):
        issues.append('composition:inconsistent time or partial sum')
        for r in gases:
            valid.pop(r.kind)
    if {'pressure', 'atmosphere'} <= valid.keys():
        pressure = [valid['pressure'], valid['atmosphere']]
        absolute = fsum(r.value for r in pressure)
        consistent = synced(pressure, sync) and absolute > 0
        if 'absolute_pressure' in valid:
            pressure.append(valid['absolute_pressure'])
            widths = [r.calibration.uncertainty_si for r in pressure]
            consistent = (consistent and synced(pressure, sync) and
                          abs(absolute - pressure[-1].value) <= (0 if None in widths else fsum(widths)))
        if not consistent:
            issues.append('pressure:inconsistent local reference')
            for r in pressure:
                valid.pop(r.kind)
    if {'liquid_mass', 'pool_temperature'} <= valid.keys():
        if valid['liquid_mass'].value and valid['pool_temperature'].value < 273.15:
            issues.append('pool:subcooled liquid not supported')
            valid.pop('pool_temperature')
    return latest, health, valid, issues


def assess(store, asset, now, stream='live', history=None):
    latest, health, valid, issues = signals(store, asset, now, stream, history)
    computed = []
    sync = store.site.policy.sync_s
    for a, b, name, unit, method in (
        ('flow', 'methane', 'methane_delivery', 'm3/s', 'dry_actual_flow_x_dry_mole_fraction_ideal_gas'),
        ('pressure', 'atmosphere', 'gas_absolute_pressure', 'Pa', 'co_located_gauge_plus_station')):
        if a in valid and b in valid:
            pair = [valid[a], valid[b]]
            if synced(pair, sync):
                value = pair[0].value * pair[1].value if a == 'flow' else pair[0].value + pair[1].value
                computed.append(derived(name, value, unit, method, pair))
            else:
                issues.append(name + ':unsynchronized')
    if 'temperature' in valid:
        r = valid['temperature']
        try:
            sat = saturation_vapour_pressure_pa(r.value - 273.15)
            computed.append(derived('saturation_limit', sat, 'Pa', 'Buck1996_phase2', [r]))
        except ValueError:
            issues.append('temperature:outside Buck validity')
    watch = [k for k, v in health.items() if v == 'WATCH']
    missing = [k for k, v in health.items() if v not in ('WATCH', 'VALID')]
    if not health:
        missing.append('NO_REGISTERED_CHANNELS')
    reasons = [*watch, *missing, *issues]
    unbounded = [sid for sid in health if store.sensors[sid].low is store.sensors[sid].high is None]
    severity = 'WATCH' if watch else 'UNCERTAIN' if missing or issues or len(unbounded) == len(health) else 'NOMINAL'
    observed = {k: dict(id=v.id, value=v.value, unit=v.unit, basis=v.basis, observed_at=v.observed_at,
                        provenance=v.value_provenance, source_provenance=v.provenance,
                        policy_ref=v.policy_ref, method=v.method, quality=health[k], flags=list(v.validation.flags))
                for k, v in latest.items()}
    return dict(asset=asset, sector=store.graph.targets[asset].sector, at=utc_text(now),
                facility=store.site.id, scope=store.site.scope, stream=stream,
                policy=store.site.policy.source, health=health, observed=observed, derived=computed,
                missing=missing, inconsistencies=issues, no_limits=unbounded, triggers=reasons,
                severity=severity, confidence='LIMITED' if missing or issues or unbounded else 'LOCAL_SIGNALS_ONLY',
                possible_causes=list(HYPOTHESES) if watch else ['instrument or communication failure'] if reasons else [],
                impact='extraction or observability may be impaired' if reasons else 'no configured excursion established',
                inspection='verify instrument, suction, liquid route and equipment locally per site procedure' if reasons else None,
                limitations=['Local signals only; no confirmed cause or time-to-blockage.',
                             'Unmonitored or unbounded failure modes cannot be ruled out.'])


def recovery(store, incident, now):
    """Require a clean suffix spanning the hold; no interpolation across outages."""
    policy = store.site.policy
    required = set(policy.recovery)
    if not {'pressure', 'flow', 'wall', 'level'} <= required:
        return None
    asset = incident.asset_id
    check = assess(store, asset, now)
    if check['triggers'] or check['severity'] != 'NOMINAL':
        return None
    sensors = [s for s in store.sensors.values() if s.asset == asset]
    if not required <= {s.kind for s in sensors}:
        return None
    rows = store.history(asset, 'live')
    hold = timedelta(seconds=policy.hold_s)
    cutoff = now - hold
    latest, evidence = [], []
    for s in sensors:
        if s.kind not in required:
            continue
        if (s.low is None and s.high is None) or policy.max_gap_s > s.freshness_s:
            return None
        series = [r for r in rows if r.sensor == s.id and moment(incident.opened_at) < r.time <= now]
        window = []
        for r in reversed(series):
            if r.validation.quality != 'VALID':
                break
            window.append(r)
            if (window[0].time - r.time >= hold and r.time <= cutoff):
                break
        if (len(window) < 2 or window[0].time - window[-1].time < hold
                or (now - window[0].time).total_seconds() > policy.max_gap_s
                or any((x.time - y.time).total_seconds() > policy.max_gap_s for x, y in zip(window, window[1:]))):
            return None
        latest.append(window[0])
        evidence.extend(window)
    if not synced(latest, policy.sync_s) or len(evidence) > 512:
        return None
    # Cross-signal evidence must agree throughout, not only at the final instant.
    for at in {r.time for r in evidence}:
        selection = [r for r in rows if r.time <= at]
        _, _, _, conflicts = signals(store, asset, at, history=selection)
        if conflicts:
            return None
    return dict(policy=policy.source, hold_s=policy.hold_s, at=utc_text(now),
                inputs=sorted(r.id for r in evidence))
