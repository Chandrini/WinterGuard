"""A disposable, explicitly SIMULATED loopback exercise, not a human or field sign-off."""
from collections import Counter
from dataclasses import replace
from hashlib import sha256
from http.client import HTTPConnection
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread

from backend import LocalStore, create_http_server
from backend.store import utc_text
from backend.phase3.demo import Clock, DUTY, OWNER, OTHER, parameters
from backend.phase3.model import Sector, Facility, Policy, CHANNELS, digest
from backend.phase3.forecast import Option
from backend.phase3.topology import fixture_graph
from .storage import OperationsStore
from .service import Phase4API

WORKER, BACKUP = 'demo-mechanical-A', 'demo-thermal-A'
ACTORS = (DUTY, OWNER, WORKER, BACKUP, OTHER)
PIPE = 'branch-a'
FORM = ('access', 'instrument', 'drainage')


def laboratory(path=':memory:', *, clock=None, **kwargs):
    clock = clock or Clock()
    graph = fixture_graph(LocalStore())
    site = Facility(graph.facility, 'LAB', (Sector('A', 'gas'), Sector('B', 'gas')), ACTORS,
                    Policy('LAB-only', 5, 10, 120, 60, ('wall', 'pressure', 'flow', 'level')))
    setting = replace(parameters(), facility=site.id, asset=PIPE)
    options = {PIPE:(Option('inspection', True, 'lab', 'lab', 'review'),
                    Option('condensate_removal', True, 'lab', 'lab', 'review', 1.),
                    Option('maintenance', False, None, None, None))}
    store = OperationsStore(path, site, graph, (), clock=clock, parameters=(setting,), choices=options,
                            forms={PIPE:FORM}, **kwargs)
    return Phase4API(store), clock


def sensor(kind, values, *, sid=None, asset=PIPE, diagnostics=None, **kwargs):
    c = CHANNELS[kind]
    low, high = {'flow':(.01, .05), 'pressure':(-1000., -50.), 'wall':(273.15, 310.),
                 'level':(0, .1), 'blower_state':(1., None)}.get(kind, (None, None))
    spec = dict(sensor=sid or kind, asset=asset, kind=kind, unit=c.unit, basis=c.basis, interval_s=60,
                freshness_s=90, role='lab-coincident', uncertainty_si=.0001, calibration_s=7200,
                points=[[i, v] for i, v in enumerate(values)], low=low, high=high,
                diagnostics=diagnostics or {'recovery_count':3, 'recovery_s':120, 'communication_s':150})
    return dict(spec, **kwargs)


def profiles():
    # Synthetic input script, not surveyed pipe or site boundary observations.
    return [sensor('flow', [.02, .019, .005, .021]), sensor('pressure', [-400, -480, -230, -400]),
            sensor('wall', [276, 274, 270, 276]), sensor('level', [.05, .07, .09, .05]),
            sensor('methane', [.45]), sensor('carbon_dioxide', [.35]), sensor('oxygen', [.02]),
            sensor('atmosphere', [101325, 101300, 101280], asset='blower'),
            sensor('blower_state', [1], asset='blower'), sensor('weather', [268, 258, 248, 269]),
            sensor('soil', [278, 277, 276]), sensor('temperature', [295, 294, 293]),
            sensor('liquid_mass', [1., 1.5, 2.]), sensor('ice_mass', [0.]),
            sensor('pool_temperature', [274.]), sensor('humidity', [.65, .8, .95, .7])]


def plan(specs, key='winter', samples=20):
    return dict(id=key, scenario='LAB-cold-transition', sensors=[v['sensor'] for v in specs], speed=1, samples=samples)


def run_data(scenario, initial='current', steps=3):
    network = scenario.startswith('S')
    return dict(initial=initial, target='network' if network else PIPE, scenario=scenario, weather_id='winter',
                parameter_version='phase2-ENG01-05' if network else 'p1', dt_s=60, steps=steps)


def visit(now, refs, safe=True, resolved=False):
    note = 'Simulated follow-up' if resolved else 'Simulated first visit'
    content = note.encode()
    return dict(at=utc_text(now), safe=safe, observation=note, measurements=refs,
                answers={k:'OK' if resolved else 'NOT_OBSERVED' for k in FORM},
                readings=[dict(kind='level', value=.05, unit='m', basis='condensate_invert')] if resolved else [],
                evidence=dict(ref='LAB-followup' if resolved else 'LAB-first', type='FIELD_NOTE',
                              sha256=sha256(content).hexdigest(), bytes=len(content)))


class Client:
    def __init__(self, api, server):
        self.address = server.server_address
        self.base = '/'+api.base
        self.sessions = {role:api.store.sessions.issue(role)[0] for role in ACTORS}
        self.calls = []

    def call(self, endpoint, payload=None, actor=DUTY):
        path = endpoint if endpoint.startswith('/') else self.base+endpoint
        method = 'GET' if payload is None else 'POST'
        if method == 'POST' and not path.startswith('/v1/'):
            payload = dict(payload, operation_id=f'lab-{len(self.calls)}')
        connection = HTTPConnection(*self.address, timeout=4)
        try:
            headers = {'Authorization':'Bearer '+self.sessions[actor], 'Content-Type':'application/json'}
            connection.request(method, path, None if payload is None else json.dumps(payload), headers)
            response = connection.getresponse()
            raw = response.read()
            if len(raw) != int(response.getheader('Content-Length')):
                raise RuntimeError('incomplete body')
            self.calls.append((method, endpoint, response.status))
            if response.status not in (200, 201):
                raise RuntimeError((endpoint, response.status, raw[:120]))
            if endpoint.startswith('feed/'):
                return [json.loads(line[6:]) for line in raw.decode().splitlines() if line.startswith('data: ')]
            return json.loads(raw)
        finally:
            connection.close()


def exercise(c, clock):
    api = c.call
    specs = profiles()
    topology = api('topology')
    api('virtual', {'sensors':specs})
    stream = api('streams', plan(specs))
    def control(action, **kw):
        nonlocal stream
        stream = api('streams/winter/'+action, dict(expected_version=stream['version'], **kw))
    def sample(seconds=60):
        nonlocal stream
        clock.advance(seconds)
        stream = api('streams/winter/tick', {})
    control('start')
    sample(0)
    baseline = api('twin/'+PIPE)
    sample()
    api('/v1/weather', dict(event_id='winter', action='declare', at=utc_text(clock())))
    sample()
    risk = api('assessment/'+PIPE, actor=OWNER)
    snap = api('snapshots', dict(target='network', as_of=None))['snapshot']
    def solve(scenario):
        spec = run_data(scenario, snap if scenario.startswith('S') else 'current')
        receipt = api('runs', spec)
        route = 'runs/'+receipt['id']
        api(route+'/start', {'expected_version':1})
        execution = api(route)
        if execution['state'] != 'COMPLETED':
            raise RuntimeError((scenario, execution['state'], execution.get('result')))
        return execution
    healthy = solve('S0')
    cold = solve('S3')
    pressure = api('runs/'+healthy['id']+'/compare/'+cold['id'])
    trial = solve('cold')
    evaluated = api('runs/'+trial['id']+'/interventions')
    incident = next(i for i in api('cases/0/20', actor=OWNER)['items'] if i['asset_id'] == PIPE)
    route = 'cases/'+incident['incident_id']
    links = api(route+'/analyses/0/10', actor=OWNER)['items']
    if not any(link['run'] == trial['id'] and link['shared_inputs'] for link in links):
        raise RuntimeError('missing common component evidence')
    ack = api(route+'/ack', {'expected_version':incident['version']}, OWNER)['incident']
    task = api('tasks', dict(case=incident['incident_id'], worker=WORKER, due=None, expected_version=ack['version']))
    path = 'tasks/'+task['id']
    def work(action, actor=WORKER, **kw):
        nonlocal task
        task = api(path+'/'+action, dict(expected_version=task['version'], **kw), actor)
    work('accept')
    work('begin')
    first_visit = api(path, actor=WORKER)['current_evidence']
    work('submit', **visit(clock(), [row['id'] for row in first_visit if row['kind'] == 'flow']))
    control('fault', sensor='flow', fault='drop', value=None)
    sample()
    sample()
    stale = api('diagnostics/flow')['status']
    sample()
    failed = api('diagnostics/flow')['status']
    work('review', OWNER)
    work('return', OWNER, reason_ref='fresh-evidence-needed')
    work('begin')
    control('fault', sensor='flow', fault='clear', value=None)
    restored = []
    for _ in range(3):
        sample()
        restored.append(api('diagnostics/flow')['status'])
    recovered = api('assessment/'+PIPE, actor=OWNER)
    if recovered['severity'] != 'NOMINAL':
        raise RuntimeError('no monitored recovery')
    current = api(path, actor=WORKER)['current_evidence']
    work('submit', **visit(clock(), [x['id'] for x in current], resolved=True))
    work('review', OWNER)
    work('approve', OWNER, case_version=ack['version'])
    inspected = api(route, actor=OWNER)['incident']
    proposal = api(route+'/propose', dict(expected_version=inspected['version'], resolution='LAB-evidence'), OWNER)['incident']
    # Explicit scripted role exercise. Never triggered by a measurement, timer or simulation.
    final = api(route+'/confirm', dict(expected_version=proposal['version'], safe=True,
                                    decision='HUMAN_CONFIRM_CLOSURE'), OWNER)['incident']
    control('stop')
    api('/v1/weather', dict(event_id='winter', action='clear', at=utc_text(clock())))
    events = []
    cursor = '0'
    while True:
        page = api('events/'+cursor+'/50')
        events.extend(page['items'])
        cursor = page['cursor']
        if len(page['items']) < 50:
            break
    audit = []
    offset = 0
    while offset is not None:
        page = api('audit/'+str(offset)+'/50')
        audit.extend(page['items'])
        offset = page['next_offset']
    history = api(route, actor=OWNER)['actions']
    delivered = api('feed/0')
    if delivered != events[:len(delivered)] or not delivered:
        raise RuntimeError('feed receipt mismatch')
    return dict(scope='SIMULATED; scripted role exercise only', facility=topology['graph']['facility'],
                initial=baseline['operating'][PIPE]['assessment']['severity'], risk=risk['severity'],
                causes=risk['possible_causes'], network_risk=cold['result']['risk']['tier'],
                simulation_steps=cold['result']['residuals'], network_delta_ice_kg=pressure['delta_ice_kg'],
                component_trial=trial['result']['result'], interventions=trial['result']['alternatives'],
                case_analyses=links, approval=evaluated['approval'], station_inputs=cold['result']['input_evidence'],
                series=cold['result']['series'], worker_timeline=api(path, actor=OWNER)['changes'],
                diagnosis=[stale, failed]+restored, task=task['state'], review=proposal['state'],
                incident=final['state'], sequence=[e['type'] for e in events], events=len(events),
                audit_events=len(audit), audit_intact=page['intact'], event_digest=digest(events),
                audit_tail=audit[-1]['hash'], sse_received=len(delivered), http_exchanges=len(c.calls),
                http_results=c.calls, case_history=history, events_by_type=dict(Counter(e['type'] for e in events)))


def demonstrate():
    with TemporaryDirectory(dir=Path(__file__).resolve().parents[2]) as folder:
        path = Path(folder)/'exercise.sqlite'
        api, clock = laboratory(path)
        server = create_http_server(api)
        worker = Thread(target=server.serve_forever, kwargs={'poll_interval':.02}, daemon=True)
        worker.start()
        try:
            report = exercise(Client(api, server), clock)
        finally:
            server.shutdown()
            server.server_close()
            worker.join()
            api.store.close()
        restarted, _ = laboratory(path, clock=clock)
        try:
            s = restarted.store
            report.update(reopened=dict(records=len(s.observations), cases=[i.state for i in s.cases.values()],
                          runs=len(s.runs), audit_intact=s.verify_audit_chain()[0], tasks=len(s.tasks),
                          submissions=len(s.submissions), events=len(s.timeline),
                          same_audit_tail=report['audit_tail'] == s.audit_log[-1]['hash'],
                          same_events=digest(list(s.timeline.values())) == report['event_digest']))
        finally:
            restarted.store.close()
        return report


if __name__ == '__main__':
    print(json.dumps(demonstrate(), indent=2, allow_nan=False))
