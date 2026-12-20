"""Explicit serial component sensitivities; never a Hansville network solve."""
import math
import json

from backend.phase3.forecast import closed_pool_reference
from backend.phase3.model import identifier
from backend.limits import encoded_size
from physics.data.provenance import DataClass
from physics.data.units import US_GALLONS_TO_M3
from physics.condensate.model import (humidity_ratio_kg_per_kg_dry, retention_pool_geometry,
                                      saturation_vapour_pressure_pa)
from physics.freezing.model import ICE_DENSITY_KG_M3, WATER_DENSITY_KG_M3
from physics.gas.hydraulics import simulate_component_hydraulic_sensitivity
from physics.gas.properties import compute_gas_properties
from physics.gas.scenario_composition import independent_test_mix
from physics.network.coupled import scale_aware_energy_tolerance_j, scale_aware_mass_tolerance_kg
from physics.thermal.model import (FREEZING_POINT_K, FUSION_LATENT_J_KG, LIQUID_WATER_CP_J_KG_K,
                                   solve_pool_enthalpy_implicit)
from .archive import SITE, canonical, fingerprint
from .parameters import UNKNOWN

MODEL = 'hansville-component-v1'
TF = FREEZING_POINT_K


class Unsupported(ValueError):
    """An experiment outside the supported domain, not a solver failure."""


def output_unit(name):
    units = {'kg_m3': 'kg/m3', 'kg_mol': 'kg/mol', 'kg_s': 'kg/s', 'kg': 'kg', 'j': 'J',
             'm2': 'm2', 'm': 'm', 'pa': 'Pa', 'gal': 'US gal', 'fraction': '1',
             'k': 'K', 's': 's', 'days': 'day'}
    return next(unit for suffix, unit in units.items() if name.endswith('_' + suffix))


def balance(residual, tolerance):
    if not math.isfinite(residual) or abs(residual) > tolerance:
        raise ArithmeticError('conservation failure')
    return dict(residual=abs(residual), tolerance=tolerance, passed=True)


def properties(t, p):
    return compute_gas_properties(independent_test_mix(p['mix']), t, p['pressure'],
                                  data_class=DataClass.SIMULATED)


def parcel(t, p):
    if not 0 <= p['outlet_c'] <= t - TF <= 50:
        raise Unsupported('liquid-only cooling outside applicability')
    props = properties(t, p)
    dry = p['dry_mass']
    args = p['pressure'], props.molar_mass_kg_mol
    inlet = dry * humidity_ratio_kg_per_kg_dry(t - TF, args[0], p['rh'], args[1])
    limit = dry * humidity_ratio_kg_per_kg_dry(p['outlet_c'], args[0], 1, args[1])
    vapour = min(inlet, limit)
    condensed = inlet - vapour
    captured = condensed * p['capture']
    bypass = condensed - captured
    total_in, total_out = dry + inlet, dry + vapour + captured + bypass
    checks = dict(water_kg=balance(inlet - vapour - captured - bypass, scale_aware_mass_tolerance_kg(inlet)),
                  parcel_kg=balance(total_in - total_out, scale_aware_mass_tolerance_kg(total_in)))
    return dict(dry_kg=dry, inlet_vapour_kg=inlet, outlet_vapour_kg=vapour, condensate_kg=condensed,
                captured_kg=captured, bypass_kg=bypass, density_kg_m3=props.density_kg_m3,
                molar_mass_kg_mol=props.molar_mass_kg_mol), checks


def forcing(p, schedule):
    if schedule['kind'] != 'thermal':
        return []
    return [TF + (p['second_wall_c'] if 'switch_s' in p and i * schedule['dt_s'] >= p['switch_s']
                  else p['wall_c']) for i in range(schedule['steps'])]


def phase(mass, p, dt, walls):
    if not mass:
        return dict(liquid_kg=0, ice_kg=0), {}, [], dict(status='NOT_APPLICABLE')
    initial = h = mass * (FUSION_LATENT_J_KG + LIQUID_WATER_CP_J_KG_K * p['outlet_c'])
    samples, energy = [], []
    worst = {}
    for step, wall in enumerate(walls, 1):
        t, h, liquid, ice, q = solve_pool_enthalpy_implicit(mass, h, wall, p['ua'], dt)
        if min(liquid, ice) < 0 or not t > 0:
            raise ArithmeticError('phase domain')
        energy.append(q * dt)
        heat = math.fsum(energy)
        checks = dict(pool_kg=balance(liquid + ice - mass, scale_aware_mass_tolerance_kg(mass)),
                      energy_j=balance(h - initial - heat, scale_aware_energy_tolerance_j(
                          max(initial, abs(h), abs(heat)))))
        for k, check in checks.items():
            if k not in worst or check['residual'] > worst[k]['residual']:
                worst[k] = check
        samples.append(dict(elapsed_s=step * dt, liquid_kg=liquid, ice_kg=ice, temperature_k=t,
                            enthalpy_j=h, wall_heat_j=heat))
    refinement = dict(status='UNAVAILABLE', reason='switched boundary')
    if len(set(walls)) == 1:
        reference, refinement = closed_pool_reference(mass, TF + p['outlet_c'], walls[0], p['ua'], dt, len(walls))
        if not math.isclose(reference['end_enthalpy_j'], h, abs_tol=1e-8):
            raise ArithmeticError('disagreement with closed pool')
    return dict(samples[-1], initial_enthalpy_j=initial), worst, samples, refinement


def loss(t, p, volume=0):
    gas = properties(t, p)
    length = p['length']
    pool = p.get('retention', length)
    bore = math.pi * p['diameter'] ** 2 / 4
    if volume >= 0.95 * bore * pool:
        raise Unsupported('near or beyond closure')
    geometry = retention_pool_geometry({'id': 'test_section', 'id_m': p['diameter']}, volume,
                                       override_length_m=pool)
    drop = 0
    losses = 0
    for segment, minor, area, diameter in (
            (pool, p['minor'], geometry['effective_area_m2'], geometry['hydraulic_diameter_m']),
            (length - pool, 0, bore, p['diameter'])):
        if segment <= 0:
            continue
        if p['roughness'] > 0.05 * diameter:
            raise Unsupported('relative roughness outside exercise')
        result = simulate_component_hydraulic_sensitivity(
            diameter_m=p['diameter'], length_m=segment, mass_flow_kg_s=p['flow'], gas_props=gas,
            roughness_m=p['roughness'], k_minor=minor, dz_m=p['rise'] * segment / length,
            effective_area_m2=area, hydraulic_diameter_m=diameter)
        if abs(result.velocity_m_s) >= 0.1 * math.sqrt(gas.gamma * gas.pressure_pa / gas.density_kg_m3):
            raise Unsupported('outside low-speed regime')
        losses += abs(result.pressure_drop_pa)
        drop += result.pressure_drop_pa
    if losses > 0.05 * gas.pressure_pa:
        raise Unsupported('pressure change outside small-drop regime')
    return dict(drop_pa=drop, open_area_m2=geometry['effective_area_m2'],
                hydraulic_diameter_m=geometry['hydraulic_diameter_m'], fixed_flow_kg_s=p['flow'])


def trial(family, fields, p, schedule, walls):
    if not all(x['eligible'] for x in fields.values()):
        raise Unsupported('missing or held evidence')
    values = {k: f['value'] for k, f in fields.items()}
    checks, series, refinement = {}, [], None
    origin = 'NONE'
    if family == 'tank_inventory':
        capacity = values['capacity_gal'] / US_GALLONS_TO_M3
        start = values['observed_volume_gal'] / US_GALLONS_TO_M3
        residuals = []
        for day in schedule['elapsed_days']:
            added = day * p['inflow']
            volume = start + added
            if volume > capacity + 1e-9:
                raise Unsupported('capacity exceeded; no overflow or disposal model')
            residuals.append(abs(volume - start - added))
            series.append(dict(elapsed_days=day, volume_gal=volume, headroom_gal=capacity - volume,
                               fill_fraction=volume / capacity))
        checks['inventory_gal'] = balance(max(residuals), 1e-9)
        out = dict(series[-1], initial_headroom_gal=capacity - start, initial_fill_fraction=start / capacity)
    elif family == 'blower_loss':
        out = dict(gauge_pa=values['system_pressure_inH2O'] * p['suction'])
    else:
        t = next(iter(values.values()))
        if family == 'masked_input':
            if p['mask']:
                raise Unsupported('temperature explicitly masked')
            out = dict(margin_k=t - TF)
        elif family == 'cooling':
            if p['outlet_c'] > t - TF:
                raise Unsupported('not a cooling step')
            out = dict(drop_k=t - TF - p['outlet_c'], margin_k=p['outlet_c'],
                       saturation_pa=saturation_vapour_pressure_pa(p['outlet_c']))
        elif family == 'imposed_restriction':
            out = loss(t, p)
            origin = 'IMPOSED'
        else:
            out, checks = parcel(t, p)
            if walls:
                end, phase_checks, series, refinement = phase(out['captured_kg'], p, schedule['dt_s'], walls)
                out.update(end)
                checks.update(phase_checks)
            if family == 'restriction_from_phase':
                origin = 'MODELLED_PHASE_IN_TEST_SECTION'
                volume = out['liquid_kg'] / WATER_DENSITY_KG_M3 + out['ice_kg'] / ICE_DENSITY_KG_M3
                out.update(loss(t, p, volume))
                out['dry_drop_pa'] = loss(t, p)['drop_pa']
                out['liquid_only_drop_pa'] = loss(t, p, out['captured_kg'] / WATER_DENSITY_KG_M3)['drop_pa']
    return dict(status='SIMULATED', outputs=out, checks=checks, series=series, refinement=refinement,
                restriction_origin=origin, ice_inference=False)


class Adapter:
    model = MODEL

    def __init__(self, archive, catalog):
        self.archive = archive
        self.catalog = catalog

    def describe(self):
        unknown = {k: dict(value=None, unit=v, provenance='UNAVAILABLE', status='NOT_VERIFIED',
                           uncertainty='unknown', component='actual_site', source=self.archive.revision)
                   for k, v in UNKNOWN.items()}
        return dict(self.archive.summary(), model_version=MODEL, experiment_catalog_version=self.catalog.version,
                    experiment_templates=self.catalog.templates(), unavailable_parameters=unknown,
                    provenance=['REAL', 'DERIVED', 'ASSUMED', 'GENERATED', 'SIMULATED', 'UNAVAILABLE'])

    def prepare(self, request):
        keys = {'operation_id', 'revision', 'target', 'anchors', 'scenario', 'parameter_version',
                'weather_id', 'schedule', 'variants'}
        if set(request) != keys or not all(identifier(request[k]) for k in ('scenario', 'target', 'weather_id')):
            raise ValueError('closed archive experiment request required')
        family, target, anchors = request['scenario'], request['target'], request['anchors']
        if (request['revision'] != self.archive.revision or target not in self.archive.site.active_asset_ids
                or type(anchors) is not list or not 1 <= len(anchors) <= 2
                or not all(isinstance(a, str) for a in anchors) or len(set(anchors)) != len(anchors)):
            raise ValueError('invalid historical reference')
        evidence = [self.archive.evidence(a) for a in anchors]
        item = evidence[0]
        kinds = {x['field']['kind'] for x in evidence}
        if item['asset_id'] != target or len({x['row_id'] for x in evidence}) != 1:
            raise ValueError('mixed anchors')
        if family == 'tank_inventory':
            valid = (item['family'] == 'condensate' and target == 'COND-TANK-1'
                     and kinds == {'capacity_gal', 'observed_volume_gal'})
        elif family == 'blower_loss':
            valid = item['port'] == 'Blower Inlet' and kinds == {'system_pressure_inH2O'}
        else:
            valid = kinds in ({'wellhead_temp_F'}, {'gas_temp_F'})
        if not valid:
            raise ValueError('wrong quantity or component')
        schedule = request['schedule']
        selected = self.catalog.select(family, request['parameter_version'], request['variants'], schedule)
        generated = {k: dict(provenance='GENERATED', method='prescribed_boundary_v1',
                             wall_k=forcing(p, schedule)) for k, p in selected['selections'].items()}
        intent = {k: v for k, v in request.items() if k not in ('operation_id', 'weather_id')}
        packet = dict(intent=intent, model=MODEL, evidence=evidence, template=selected, forcing=generated,
                      manifest=self.archive.summary()['source_manifest'], facility=SITE)
        if encoded_size(packet) > 65536:
            raise ValueError('experiment packet too large')
        return dict(kind='archive_experiment', target=target, scenario=family, weather_id=request['weather_id'],
                    parameter_version=self.catalog.version, schedule=schedule,
                    archive_packet=json.loads(canonical(packet)), input_digest=fingerprint(packet))

    def verify(self, config):
        packet = config['archive_packet']
        rebuilt = self.prepare(dict(packet['intent'], operation_id='verify', weather_id=config['weather_id']))
        if canonical(rebuilt) != canonical(config):
            raise ValueError('archive packet or revision mismatch')

    def execute(self, job):
        config = job['configuration']
        self.verify(config)
        packet = config['archive_packet']
        evidence = packet['evidence']
        fields = {r['field']['kind']: r['field'] for r in evidence}
        variants, comparisons = {}, []
        selections = packet['template']['selections']
        for label, p in selections.items():
            try:
                result = trial(config['scenario'], fields, p, config['schedule'], packet['forcing'][label]['wall_k'])
            except Unsupported as exc:
                result = dict(status='UNAVAILABLE', reason=str(exc), outputs={}, checks={}, series=[])
            result['not_evaluated'] = sorted({'inventory_gal', 'water_kg', 'parcel_kg',
                                               'pool_kg', 'energy_j'} - result['checks'].keys())
            result['changed'] = [k for k in p if p[k] != selections['control'][k]]
            variants[label] = result
        baseline = variants['control']['outputs']
        for label, result in variants.items():
            if label == 'control':
                continue
            for name, before in baseline.items():
                if name in result['outputs'] and not name.startswith('elapsed_'):
                    after = result['outputs'][name]
                    comparisons.append(dict(variant=label, quantity=name, unit=output_unit(name), before=before, after=after,
                                            delta=after - before, provenance='SIMULATED'))
        ranges = {}
        for name in sorted({k for result in variants.values() for k in result['outputs']}):
            sample = [r['outputs'][name] for r in variants.values() if name in r['outputs']]
            ranges[name] = dict(minimum=min(sample), maximum=max(sample), count=len(sample))
        status = 'SIMULATED' if baseline else 'UNAVAILABLE'
        scientific = dict(status=status, model=MODEL, scope_detail='HANSVILLE_COMPONENT_EXPERIMENT',
                          facility=SITE, target=config['target'], scenario=config['scenario'],
                          revision=self.archive.revision, input_digest=config['input_digest'],
                          inputs=packet['intent']['anchors'], input_evidence=evidence,
                          assumptions=packet['template'], generated_conditions=packet['forcing'],
                          variants=variants, comparisons=comparisons, tested_ranges=ranges,
                          output_units={name: output_unit(name) for name in ranges},
                          output_basis='SI except US gallons and elapsed days; signed gauge or differential pressure',
                          quality_flags=sorted({f for r in evidence for f in r['flags']}),
                          uncertainty='Discrete trial envelope only; observation precision unquantified',
                          limitations=['Isolated exercise, not site prediction or control.',
                                       'Only listed balances evaluated. Cooling duty and gas-wall coupling not solved.',
                                       'Fixed flow loss is not a throughput forecast. No safety inference.'],
                          unsupported=['network', 'blockage location', 'time to blockage', 'field validation'],
                          approval='NOT_GRANTED')
        # Presentation metadata derived from the already hashed variant statuses.
        # Keep the legacy control-based status and scientific digest stable on replay.
        completed = sum(v['status'] == 'SIMULATED' for v in variants.values())
        aggregate = ('COMPLETE' if completed == len(variants) else
                     'PARTIAL' if completed else 'UNAVAILABLE')
        return dict(scientific, scientific_digest=fingerprint(scientific),
                    aggregate_status=aggregate, run_id=job['id'])
