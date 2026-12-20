"""Versioned host-selected recipes, never installed as facility measurements."""
import json

from backend.phase3.calibration import Parameter, ParameterSet
from backend.phase3.model import identifier
from physics.gas.scenario_composition import independent_test_mix
from .archive import SITE, canonical, fingerprint

# Bounds constrain software exercises, not field uncertainty or safe operating limits.
SPECS = {
    'outlet_c': ('thermal', 'degC', -80, 50), 'pressure': ('gas', 'Pa absolute', 50000, 150000),
    'rh': ('gas', 'fraction', 0, 1), 'dry_mass': ('gas', 'kg', 0.001, 1000),
    'capture': ('condensate', 'fraction', 0, 1), 'ua': ('thermal', 'W/K', 0.001, 100),
    'wall_c': ('thermal', 'degC', -60, 50), 'second_wall_c': ('thermal', 'degC', -60, 50),
    'switch_s': ('thermal', 's', 30, 4770), 'inflow': ('condensate', 'US gal/day', 0, 1000),
    'suction': ('equipment', 'fraction', 0, 1), 'length': ('pipe', 'm', 0.1, 1000),
    'retention': ('pipe', 'm', 0.01, 1000), 'diameter': ('pipe', 'm', 0.01, 2),
    'roughness': ('hydraulic', 'm', 0, 0.01), 'flow': ('gas', 'kg/s', 0, 5),
    'minor': ('hydraulic', '1', 0, 1000), 'rise': ('pipe', 'm', -1000, 1000),
    'mask': ('equipment', 'binary', 0, 1),
}
GAS = ('mix', 'pressure')
PARCEL = GAS + ('rh', 'dry_mass', 'outlet_c', 'capture')
PHASE = PARCEL + ('wall_c', 'ua')
PIPE = ('diameter', 'roughness', 'flow', 'length', 'rise', 'minor')
FAMILIES = {
    'cooling': ('point', ('outlet_c',)), 'moisture': ('point', PARCEL),
    'tank_inventory': ('inventory', ('inflow',)), 'blower_loss': ('point', ('suction',)),
    'freeze_hold': ('thermal', PHASE), 'recovery': ('thermal', PHASE + ('second_wall_c', 'switch_s')),
    'restriction_from_phase': ('thermal', PHASE + PIPE + ('retention',)),
    'imposed_restriction': ('point', GAS + PIPE), 'masked_input': ('point', ('mask',)),
}
UNKNOWN = {'pipe_routing': 'survey', 'true_bore': 'm', 'elevation_profile': 'm NAVD88',
           'roughness': 'm', 'insulation': 'm', 'wall_conductivity': 'W/(m K)',
           'gas_RH': 'fraction', 'absolute_pressure': 'Pa', 'standard_flow_basis': 'P,T,moisture',
           'dry_composition': 'mole fraction', 'wall_temperature': 'K', 'pool_UA': 'W/K',
           'sump_capacity': 'm3', 'tank_transfers': 'm3', 'blower_curve': 'Pa vs m3/s'}


def validate(family, values):
    if type(values) is not dict or set(values) != set(FAMILIES[family][1]):
        raise ValueError('explicit complete recipe required')
    scalars = []
    for name, value in values.items():
        if name == 'mix':
            independent_test_mix(value)
            continue
        group, unit, lower, upper = SPECS[name]
        scalars.append(Parameter(group, name, value, unit, 'exercise', 'SIMULATED', lower, upper,
                                 None, 'ASSUMED', 'v1'))
    ParameterSet(SITE, 'isolated_component', 'v1', tuple(scalars))
    if ('mask' in values and values['mask'] not in (0, 1) or
            'retention' in values and values['retention'] > values['length'] or
            'length' in values and abs(values['rise']) > values['length'] or
            'rh' in values and values['outlet_c'] < 0):
        raise ValueError('unsupported recipe')


class Catalog:
    def __init__(self, recipes, reference, rationale):
        if not identifier(reference) or not isinstance(rationale, str) or not 1 <= len(rationale) <= 256:
            raise ValueError('exercise source and reason required')
        descriptions = {}
        for family, bundles in recipes.items():
            if family not in FAMILIES or not 2 <= len(bundles) <= 8:
                raise ValueError('unsupported experiment')
            for key, settings in bundles.items():
                if not identifier(key):
                    raise ValueError('selection id')
                validate(family, settings)
            specs = {}
            for name in FAMILIES[family][1]:
                group, unit, low, high = (SPECS[name] if name != 'mix' else
                                         ('gas', 'dry mole fractions', 0, 1))
                specs[name] = dict(group=group, unit=unit, bounds=[low, high], provenance='ASSUMED',
                                   uncertainty='unquantified; discrete sensitivity only',
                                   status='EXERCISE_ONLY', component=family, source=reference)
            anchors = {'tank_inventory': ['observed_volume_gal', 'capacity_gal'],
                       'blower_loss': ['system_pressure_inH2O (inlet)']}
            descriptions[family] = dict(schedule=FAMILIES[family][0], specs=specs,
                                        anchors=anchors.get(family, ['wellhead_temp_F or gas_temp_F']),
                                        selections=bundles, rationale=rationale)
        self._content = canonical(descriptions)
        self.version = fingerprint(descriptions)

    def templates(self):
        return json.loads(self._content)

    def select(self, family, version, variants, schedule):
        if version != self.version or family not in self.templates():
            raise ValueError('catalog or family unavailable')
        template = self.templates()[family]
        if type(schedule) is not dict or schedule.get('kind') != template['schedule']:
            raise ValueError('wrong schedule')
        kind = schedule['kind']
        if kind == 'thermal':
            dt, n = schedule.get('dt_s'), schedule.get('steps')
            if (len(schedule) != 3 or type(dt) is not int or dt not in (30, 60, 120)
                    or type(n) is not int or not 1 <= n <= 40):
                raise ValueError('thermal schedule')
        elif kind == 'inventory':
            days = schedule.get('elapsed_days')
            if (len(schedule) != 2 or type(days) is not list or not 1 <= len(days) <= 40
                    or any(type(d) is not int or not 1 <= d <= 365 for d in days)
                    or sorted(set(days)) != days):
                raise ValueError('inventory schedule')
        elif len(schedule) != 1:
            raise ValueError('point schedule')
        if type(variants) is not list or not 2 <= len(variants) <= 8:
            raise ValueError('paired trials required')
        selected = {}
        for item in variants:
            if type(item) is not dict or set(item) != {'id', 'selection'}:
                raise ValueError('invalid variant')
            label, key = item['id'], item['selection']
            if (not identifier(label) or label in selected or not selected and label != 'control'
                    or not identifier(key) or key not in template['selections']):
                raise ValueError('variant id or recipe')
            values = template['selections'][key]
            if family == 'recovery' and (values['switch_s'] % dt or values['switch_s'] >= dt * n):
                raise ValueError('unaligned switch')
            if selected:
                changes = [k for k in values if values[k] != selected['control'][k]]
                required = {'masked_input': 'mask', 'recovery': 'second_wall_c',
                            'imposed_restriction': 'minor'}
                if len(changes) != 1 or changes[0] != required.get(family, changes[0]):
                    raise ValueError('one matched input change required')
            selected[label] = values
        template['selections'] = selected
        return template


def demonstration_catalog():
    """Not a default. The host must deliberately opt into these non-site recipes."""
    gas = dict(mix={'CH4': 0.5, 'CO2': 0.5}, pressure=101325)
    parcel = dict(gas, rh=1.0, dry_mass=10, outlet_c=0, capture=1)
    pool = dict(parcel, wall_c=-10, ua=1)
    pipe = dict(length=10, diameter=0.05, roughness=0.00001, minor=0, flow=0.005, rise=0)
    pairs = {
        'cooling': (dict(outlet_c=5), dict(outlet_c=-10)),
        'moisture': (dict(parcel, rh=0), parcel),
        'tank_inventory': (dict(inflow=0), dict(inflow=50)),
        'blower_loss': (dict(suction=1), dict(suction=0.5)),
        'freeze_hold': (dict(pool, wall_c=0), pool),
        'recovery': (dict(pool, second_wall_c=-10, switch_s=600),
                     dict(pool, second_wall_c=10, switch_s=600)),
        'restriction_from_phase': (dict(pool, **pipe, retention=0.2, wall_c=0),
                                   dict(pool, **pipe, retention=0.2)),
        'imposed_restriction': (dict(gas, **pipe), dict(gas, **dict(pipe, minor=20))),
        'masked_input': (dict(mask=0), dict(mask=1)),
    }
    return Catalog({k: dict(reference=a, challenge=b) for k, (a, b) in pairs.items()},
                   'controlled_demo_v1', 'Isolate a single mechanism in a small test parcel or '
                   'component; illustrative forcing, not estimated Hansville conditions.')
