"""Offline Phase 3 demonstration. All LAB values, roles and policies are hypothetical."""
from datetime import timedelta
import json

from backend.store import utc_text
from .calibration import Parameter, ParameterSet
from .forecast import Option
from .ingestion import DevelopmentStore
from .model import Calibration, CHANNELS, Facility, Policy, Sector, Sensor, moment
from .service import Phase3API
from .topology import Asset, Graph, completeness

T0 = moment('2026-12-18T12:00:00Z')
DUTY, OWNER, OTHER = 'demo-duty', 'demo-gas-A', 'demo-gas-B'
VALUES = {'flow': .02, 'pressure': -400, 'wall': 276., 'level': .05, 'methane': .4,
          'atmosphere': 100000., 'pool_temperature': 274., 'liquid_mass': 2., 'ice_mass': 0.,
          'pressure_drop': 4.}


class Clock:
    def __init__(self):
        self.time = T0

    def __call__(self):
        return self.time

    def advance(self, seconds):
        self.time += timedelta(seconds=seconds)


def channel(kind, *, sensor=None, asset='station', publisher=DUTY):
    limits = {'flow': (.01, .05), 'pressure': (-1000, -50), 'level': (0, .1), 'wall': (273.15, 310)}
    lab_cal = Calibration('LAB-only', '2026-01-01T00:00:00Z', '2027-01-01T00:00:00Z')
    return Sensor(sensor or kind, asset, kind, 'bench', publisher, 'SIMULATED',
                  'fixture', lab_cal, 90, 'lab-only', *limits.get(kind, (None, None)))


def parameters():
    def test_param(group, key, value, unit, low, high):
        return Parameter(group, key, value, unit, 'LAB-only', 'SIMULATED', low, high, None, 'ASSUMED', 'p1')
    return ParameterSet('lab', 'station', 'p1', (
        test_param('thermal', 'pool_ua', 25., 'W/K', 1, 100),
        test_param('condensate', 'retained_capacity', 10., 'kg', .5, 20),
        test_param('thermal', 'minimum_wall', 240., 'K', 230, 260),
        test_param('thermal', 'maximum_wall', 310., 'K', 300, 330),
        test_param('environment', 'cold_wall', 253., 'K', 240, 270),
        test_param('environment', 'warm_wall', 290., 'K', 280, 305)))


def laboratory(*, sensors=None, policy=None, **storage):
    lab = Facility('lab', 'LAB', (Sector('A', 'gas'), Sector('B', 'gas')), (DUTY, OWNER, OTHER),
                   policy or Policy('lab-only', 5, 10, 120, 60, ('pressure', 'flow', 'level', 'wall')))
    graph = Graph('lab', (Asset('station', 'trap', 'A', 'SIMULATED', 'LAB-only'),
                          Asset('control', 'monitor', 'B', 'SIMULATED', 'LAB-only')), ())
    clock = Clock()
    registry = tuple(map(channel, VALUES)) if sensors is None else sensors
    store = DevelopmentStore(lab, graph, registry, clock=clock, **storage)
    choices = {'station': [Option('inspection', True, 'lab-access', 'lab-crew', 'site-review'),
                           Option('maintenance', False, None, None, None),
                           Option('condensate_removal', True, 'lab-access', 'lab-cart', 'site-review', 1.)]}
    return Phase3API(store, (parameters(),), choices), clock


def reading(kind, value, at=T0, *, event=None, **changes):
    c = CHANNELS[kind]
    row = dict(event=event or kind + '-' + str(int(at.timestamp())), sensor=kind,
               unit=c.unit, basis=c.basis, value=value, quality='GOOD', observed_at=utc_text(at))
    return dict(row, **changes)


def batch(label, at, **changes):
    return dict(operation_id=label, rows=[reading(k, v, at) for k, v in dict(VALUES, **changes).items()])


def forecast_config(scenario='cold', dt=60, steps=4):
    return dict(operation_id='trial-' + scenario, weather_id='exercise', parameter_version='p1',
                asset='station', scenario=scenario, dt_s=dt, steps=steps)


def demonstrate():
    api, clock = laboratory()
    store = api.store
    _, duty = store.sessions.issue(DUTY)
    _, owner = store.sessions.issue(OWNER)

    def call(actor, endpoint, data=None):
        response = api.v2(actor, 'POST' if data else 'GET', api.base + endpoint, data)
        if response.status_code not in (200, 201):
            raise RuntimeError((endpoint, response.status_code, response.body))
        return response.body

    job = call(duty, 'batches', batch('anomaly', clock(), flow=.004))
    case = 'cases/' + job['incidents'][0]
    assessment = call(owner, 'assessment/station')
    call(owner, case + '/ack', dict(operation_id='ack', expected_version=1))
    weather = api.post_weather(duty, dict(action='declare', event_id='exercise', at=utc_text(clock())))
    if weather.status_code != 201:
        raise RuntimeError('weather gate')
    receipt = call(duty, 'forecast', forecast_config())
    forecast = call(duty, 'studies/' + receipt['study'])['report']
    for step in range(3):
        clock.advance(60)
        restored = call(duty, 'batches', batch('restored-' + str(step), clock()))
    refs = [r['id'] for r in restored['results']]
    call(owner, case + '/inspect', dict(operation_id='inspection', expected_version=2,
             safe=True, reference='LAB-drill', evidence=refs))
    ready = call(owner, case + '/propose', dict(operation_id='review', expected_version=3, resolution='LAB-plan'))
    return dict(scope='SIMULATED LAB ONLY', phase2_acceptance='UNCHANGED', risk=assessment,
                forecast=forecast, state=ready['incident']['state'], audit_ok=store.verify_audit_chain()[0],
                audit_events=[r['event'] for r in store.audit_log], live_broker='UNAVAILABLE',
                pilot=call(duty, 'readiness')['status'], hansville=completeness()['graph']['state'])


if __name__ == '__main__':
    print(json.dumps(demonstrate(), sort_keys=True, indent=2, allow_nan=False))
