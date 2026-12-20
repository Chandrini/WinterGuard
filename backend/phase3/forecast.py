"""Extreme event component sensitivities and an explicitly separate coupled LAB replay."""
from dataclasses import dataclass
from math import fsum

from backend.store import to_json_safe, utc_text
from physics.network.coupled import scale_aware_energy_tolerance_j, scale_aware_mass_tolerance_kg
from physics.thermal.model import (FREEZING_POINT_K, FUSION_LATENT_J_KG, LIQUID_WATER_CP_J_KG_K,
                                   solve_pool_enthalpy_implicit)
from simulation.engine import LabExperiment
from simulation import ScenarioId, run_synthetic_coupled_scenario, assess_risk, compare_interventions
from .model import digest, identifier, number
from .monitoring import signals, synced

MODEL = 'phase2-enthalpy-component-v1'
POOL_INPUTS = ('wall', 'liquid_mass', 'ice_mass', 'pool_temperature')
FORCINGS = {'baseline': None, 'cold': 'cold_wall', 'thaw': 'warm_wall', 'sensor_loss': None}


@dataclass(frozen=True)
class Option:
    action: str
    permitted: bool
    access_ref: str | None
    resources_ref: str | None
    impact: str | None
    removal_kg: float | None = None

    def __post_init__(self):
        if (self.action not in ('inspection', 'condensate_removal', 'maintenance') or type(self.permitted) is not bool
                or any(x is not None and not identifier(x) for x in (self.access_ref, self.resources_ref, self.impact))
                or self.removal_kg is not None and (self.action != 'condensate_removal'
                    or not number(self.removal_kg) or self.removal_kg <= 0)):
            raise ValueError('invalid option')


def _pool(liquid, ice, temp, wall, ua, dt, steps, removal=0.0):
    if (min(liquid, ice, removal) < 0 or liquid <= removal or ua <= 0 or wall <= 0
            or temp < FREEZING_POINT_K or ice > 0 and temp != FREEZING_POINT_K):
        raise ValueError('pool boundary or inventory outside supported domain')
    specific = FUSION_LATENT_J_KG + LIQUID_WATER_CP_J_KG_K * (temp - FREEZING_POINT_K)
    initial = liquid * specific
    removed_heat = removal * specific
    mass = liquid - removal + ice
    h = initial - removed_heat
    fluxes = []
    max_energy = max_mass = 0.0
    for _ in range(steps):
        t, h, ml, mi, q = solve_pool_enthalpy_implicit(mass, h, wall, ua, dt)
        fluxes.append(q * dt)
        e = abs(fsum((h, removed_heat, -initial, -fsum(fluxes))))
        m = abs(fsum((ml, mi, removal, -liquid, -ice)))
        if (not all(map(number, (t, h, ml, mi, q, e, m))) or min(ml, mi) < 0 or t <= 0
                or m > scale_aware_mass_tolerance_kg(liquid + ice)
                or e > scale_aware_energy_tolerance_j(max(abs(h), initial, abs(fsum(fluxes))))):
            raise ValueError('conservation rejection')
        max_energy, max_mass = max(max_energy, e), max(max_mass, m)
    return dict(wall_k=wall, end_temp_k=t, liquid_kg=ml, ice_kg=mi, initial_enthalpy_j=initial,
                end_enthalpy_j=h, wall_heat_j=fsum(fluxes), removed_kg=removal, removed_enthalpy_j=removed_heat,
                max_energy_residual_j=max_energy, max_mass_residual_kg=max_mass)


def refinement(args):
    """Compare common-horizon results; do not pad or interpolate short intervals."""
    *initial, dt, count = args
    horizon = dt * count
    if horizon % 120:
        return dict(status='UNAVAILABLE', reason='horizon not divisible by all comparison steps')
    samples = []
    for trial in (30, 60, 120):
        result = _pool(*initial, trial, horizon // trial)
        samples.append(dict(dt_s=trial, ice_kg=result['ice_kg'], end_temp_k=result['end_temp_k'],
                            energy_residual_j=result['max_energy_residual_j'],
                            mass_residual_kg=result['max_mass_residual_kg']))
    return dict(status='COMPUTED', horizon_s=horizon, samples=samples,
                ice_span_kg=max(x['ice_kg'] for x in samples) - min(x['ice_kg'] for x in samples),
                temperature_span_k=max(x['end_temp_k'] for x in samples) - min(x['end_temp_k'] for x in samples))


def _alternatives(options, inputs, result, confidence):
    evaluated = []
    for plan in options:
        feasible = bool(plan.permitted and plan.access_ref and plan.resources_ref and plan.impact)
        effect = alternative = None
        if plan.action == 'condensate_removal' and feasible:
            if not plan.removal_kg or plan.removal_kg >= inputs[0]:
                feasible = False
            else:
                alternative = _pool(*inputs, removal=plan.removal_kg)
                effect = result['ice_kg'] - alternative['ice_kg']
        priority = ('WITHHELD' if not feasible else 'EVIDENCE_FIRST' if plan.action == 'inspection'
                    else 'REVIEW_NO_ESTIMATE' if effect is None else 'REVIEW_POSSIBLE_BENEFIT' if effect > 0
                    else 'NO_ICE_BENEFIT')
        evaluated.append(dict(option=to_json_safe(plan), feasible_for_comparison=feasible, priority=priority,
                              ice_reduction_proxy_kg=effect, comparison=alternative, quality=confidence,
                              risk_reduction='UNAVAILABLE', human_approval_required=True,
                              uncertainty='Resource references require operator confirmation; no proof of benefit.'))
    # No numeric cost/impact preferences. Prefer a documented inspection to unsupported physical action.
    order = ('EVIDENCE_FIRST', 'REVIEW_POSSIBLE_BENEFIT', 'REVIEW_NO_ESTIMATE', 'NO_ICE_BENEFIT', 'WITHHELD')
    return sorted(evaluated, key=lambda r: (order.index(r['priority']), -(r['ice_reduction_proxy_kg'] or 0)))


def component(store, asset, now, parameters, options, scenario, dt, steps, *, stream='live', rows=None):
    if scenario not in FORCINGS or type(dt) is not int or dt not in (30, 60, 120) or type(steps) is not int or not 1 <= steps <= 40:
        raise ValueError('unsupported step or scenario')
    _, health, valid, conflicts = signals(store, asset, now, stream, rows)
    if scenario == 'sensor_loss':
        valid.pop('wall', None)
    readings = [valid[k] for k in POOL_INPUTS if k in valid]
    missing = sorted(set(POOL_INPUTS) - valid.keys())
    if not synced(readings, store.site.policy.sync_s):
        missing.append('synchronized measurements')
    if not parameters or (parameters.facility, parameters.asset) != (store.site.id, asset):
        missing.append('component parameter binding')
    result = dict(status='UNAVAILABLE', facility=store.site.id, asset=asset, issue=utc_text(now),
                  stream=stream, model=MODEL, parameter_version=parameters.version if parameters else None,
                  parameters=to_json_safe(parameters), provenance='SIMULATED', scenario=scenario,
                  configuration=dict(dt_s=dt, steps=steps, horizon_s=dt * steps),
                  inputs=[to_json_safe(r) for r in readings], missing=missing,
                  inconsistencies=conflicts, excluded_sensors=[sid for sid, q in health.items() if q not in ('VALID', 'WATCH')],
                  assumptions=['pure-water equilibrium, known retained inventory, no inflow or ongoing discharge',
                               'imposed constant wall and constant heat conductance over tested range',
                               'removal if evaluated is an instantaneous hypothetical mass and enthalpy debit'],
                  uncertainty='Not a probability or validated forecast. Input uncertainties where documented.',
                  limitations=['component only; no independent prediction of wall temperature, blockage or network flow',
                               'not a pump command or proof of safe access'],
                  alternatives=[], recommendation='inspect input evidence; no action authorized')
    if missing:
        return result
    scope = store.site.scope
    try:
        ua = parameters.require('pool_ua', 'thermal', 'W/K', scope)
        limit = parameters.require('retained_capacity', 'condensate', 'kg', scope)
        bottom = parameters.require('minimum_wall', 'thermal', 'K', scope)
        top = parameters.require('maximum_wall', 'thermal', 'K', scope)
        wall, liquid, ice, temp = [r.value for r in readings]
        forcing = FORCINGS[scenario]
        target = wall
        if forcing:
            # Only scenario forcing can be hypothetical in a field component calculation.
            target = parameters.require(forcing, 'environment', 'K', 'LAB')
            if (scenario == 'cold' and target >= min(FREEZING_POINT_K, wall)
                    or scenario == 'thaw' and target <= max(FREEZING_POINT_K, wall)):
                raise ValueError('invalid scenario boundary')
        if (liquid + ice > limit or not bottom <= target <= top or not bottom <= wall <= top
                or not bottom <= temp <= top):
            raise ValueError('unsupported operating envelope')
        base = _pool(liquid, ice, temp, wall, ua, dt, steps)
        args = (liquid, ice, temp, target, ua, dt, steps)
        trial = _pool(*args)
        sensitivity = refinement(args) if stream == 'live' else None
        options = _alternatives(options, args, trial, scope)
    except (ValueError, ArithmeticError):
        missing.append('valid inventory, conservation and documented operating envelope')
        return result
    advisory = next((o['option']['action'] for o in options if o['priority'] not in ('NO_ICE_BENEFIT', 'WITHHELD')),
                    'verify feasibility')
    result.update(status='SIMULATED', baseline=base, result=trial, alternatives=options, refinement=sensitivity,
                  recommendation='operator review only: ' + advisory, configuration_hash=digest(result['configuration']))
    return result


def regression_scenario(store, scenario, dt, steps, *, station_pressures=None, trace=None):
    """Intact/disrupted Phase 2 equations. The independent fixture never consumes site observations."""
    if store.site.scope != 'LAB' or scenario not in (*[f'S{i}' for i in range(6)], LabExperiment.SHUTDOWN.value):
        raise ValueError('LAB-only scenario')
    if type(steps) is not int or not 1 <= steps <= 10 or type(dt) is not int or dt not in (30, 60, 120):
        raise ValueError('unsupported time bounds')
    selection = (LabExperiment.SHUTDOWN if scenario == LabExperiment.SHUTDOWN.value
                 else list(ScenarioId)[int(scenario[1])])
    result = run_synthetic_coupled_scenario(selection, store.synthetic,
                                            steps=steps, dt_s=dt, station_pressures_pa=station_pressures)
    report = dict(facility=store.synthetic.facility_id, scope='SEPARATE_REGRESSION_NETWORK', inputs=[],
                  provenance='SIMULATED', model='phase2-coupled', parameter_version='phase2-ENG01-05',
                  configuration=dict(dt_s=dt, steps=steps, scenario=scenario), scenario=result.scenario_label,
                  assumptions=to_json_safe(result.hypothetical_inputs), missing=to_json_safe(result.unavailable_outputs),
                  uncertainty='hypothetical forcing only', limitations=['not a site prediction or operator approval'])
    sequence = result.baseline_steps + result.disrupted_steps
    if len(sequence) != 2 * steps or not all(s.converged and s.conservation_diagnostics.passed for s in sequence):
        return dict(report, status='UNAVAILABLE', reason='nonconvergence or conservation rejection')
    if trace is not None:
        report['series'] = trace(result)
    stats = [{'iterations': r.iterations, 'energy_j': r.conservation_diagnostics.system_energy_residual_j,
              'water_kg': r.conservation_diagnostics.system_mass_residual_kg,
              'gas_kg_s': r.conservation_diagnostics.gas_mass_residual_kg_s} for r in sequence]
    return dict(report, status='SIMULATED', residuals=stats, baseline=to_json_safe(result.baseline_observations),
                disrupted=to_json_safe(result.disrupted_observations), risk=to_json_safe(assess_risk(result)),
                alternatives=to_json_safe(compare_interventions(result)))


def closed_pool_reference(liquid_kg, temperature_k, wall_k, ua_w_k, dt_s, steps):
    """Explicit, isolated liquid parcel. Does not assert any live sensor eligibility."""
    if (type(dt_s) is not int or dt_s not in (30, 60, 120) or type(steps) is not int
            or not 1 <= steps <= 40 or not all(map(number, (liquid_kg, temperature_k, wall_k, ua_w_k)))):
        raise ValueError('unsupported pool inputs')
    args = (liquid_kg, 0, temperature_k, wall_k, ua_w_k, dt_s, steps)
    return _pool(*args), refinement(args)
