"""Named operation schemas, real loopback replies and typed negative controls.

Reuses the repository's shape/bounds subset, not a general JSON Schema validator.
"""
import json
from threading import Thread
from http.client import HTTPConnection

from phase4_support import Lab, DUTY, WORKER, OWNER, BACKUP, OTHER, PIPE, profiles, plan, run_data, visit
from test_phase3_contracts import load, matches, RESPONSE
from backend import create_http_server
from backend.phase4.demo import Client
from backend.phase4.events import KINDS
from backend.phase4.service import route
from backend.phase4.streams import FAULTS


SCHEMA = load('operations.v2.schema.json')
DEFS = SCHEMA['$defs']
ROUTES = {r['path']:r for r in SCHEMA['x-routes']}


class Extensions(Lab):
    def setUp(self):
        super().setUp()
        server = create_http_server(self.api)
        thread = Thread(target=server.serve_forever, kwargs={'poll_interval':.02}, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 4)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.client = Client(self.api, server)
        self.rows = []

    def exchange(self, template, path, data=None, actor=DUTY, expect=200):
        contract = ROUTES[template]
        verb = contract['method']
        self.assertEqual(route((self.api.base+path).split('/')), verb)
        request = None
        if data is not None:
            request = dict(data, operation_id='request-'+str(len(self.rows)))
            self.assertTrue(matches(request, DEFS[contract['request']], DEFS), template)
        headers = {'Authorization':'Bearer '+self.client.sessions[actor], 'Content-Type':'application/json'}
        url = self.client.base+path
        connection = HTTPConnection(*self.client.address, timeout=4)
        try:
            connection.request(verb, url, None if request is None else json.dumps(request), headers)
            response = connection.getresponse()
            body = response.read()
            self.assertEqual(response.status, expect, (path, body[:200]))
            self.assertEqual(len(body), int(response.getheader('Content-Length')))
            self.assertEqual(response.getheader('Cache-Control'), 'no-store')
            typename = contract['response'] if expect in (200, 201) else 'error'
            if typename == 'event':
                self.assertTrue(response.getheader('Content-Type').startswith('text/event-stream'))
                items = [json.loads(line[6:]) for line in body.decode().splitlines() if line.startswith('data: ')]
                self.assertTrue(items)
            else:
                self.assertEqual(response.getheader('Content-Type'), 'application/json')
                items = [json.loads(body)]
            for row in items:
                self.assertTrue(matches(row, DEFS[typename], DEFS), (template, typename, list(row)))
            self.rows.append(dict(method=verb, path=url, template=template, role=actor,
                                  request_schema=contract['request'], request=request,
                                  status=expect, response_schema=typename, body=items[0]))
            return items[0]
        finally:
            connection.close()

    def test_live_route_catalogue(self):
        call = self.exchange
        specs = profiles()
        call('virtual', 'virtual', dict(sensors=specs), expect=201)
        call('virtual/{offset}/{limit}', 'virtual/0/5')
        call('streams', 'streams', plan(specs), expect=201)
        def control(action, **kwargs):
            if action != 'tick':
                kwargs['expected_version'] = self.s.streams['winter']['version']
            return call('streams/{stream}/'+action, 'streams/winter/'+action, kwargs, expect=201)
        control('start')
        control('speed', speed=1)
        control('pause')
        control('resume')
        first = control('tick')
        receipt = self.call('imports/'+first['job'])
        self.assertTrue(matches(receipt, RESPONSE['import_detail'], RESPONSE))
        key = receipt['results'][0]['id']
        call('measurements/{id}', 'measurements/'+key)
        call('diagnostics/{sensor}', 'diagnostics/flow')
        call('diagnostics/{sensor}/{offset}/{limit}', 'diagnostics/flow/0/10')
        call('streams/{stream}', 'streams/winter')
        call('streams/{offset}/{limit}', 'streams/0/10')
        call('streams/{stream}/{offset}/{limit}', 'streams/winter/0/10')
        call('twin/{target}', 'twin/network')
        call('twin/{target}', 'twin/'+PIPE, actor=OWNER)
        call('twin/{target}', 'twin/'+PIPE, actor=OTHER, expect=403)
        call('diagnostics/{sensor}', 'diagnostics/unregistered', expect=403)
        call('events/{cursor}/{limit}', 'events/0/51', expect=422)
        for _ in range(2):
            self.clock.advance(60)
            control('tick')
        self.weather()
        snap = call('snapshots', 'snapshots', dict(as_of=None, target=PIPE), expect=201)['snapshot']
        call('snapshots/{id}', 'snapshots/'+snap)
        def action(run, verb):
            data = dict(expected_version=self.s.runs[run]['version'])
            return call('runs/{run}/'+verb, 'runs/'+run+'/'+verb, data, expect=201)
        trial = call('runs', 'runs', run_data('cold', snap), expect=201)['id']
        path = 'runs/'+trial
        action(trial, 'start')
        call('runs/{run}', path)
        call('runs/{run}/interventions', path+'/interventions')
        clone = action(trial, 'replay')['id']
        action(clone, 'start')
        call('runs/{run}/compare/{other}', path+'/compare/'+clone)
        second = call('runs', 'runs', run_data('S0'), expect=201)['id']
        action(second, 'cancel')
        call('runs/{offset}/{limit}', 'runs/0/10')
        incident = next(iter(self.s.cases))
        call('cases/{case}/analyses/{offset}/{limit}', 'cases/'+incident+'/analyses/0/10', actor=OWNER)
        self.call('cases/'+incident+'/ack', dict(expected_version=1), OWNER)
        task = call('tasks', 'tasks', dict(case=incident, worker=BACKUP, due=None, expected_version=2), expect=201)
        task_id = task['id']
        url = 'tasks/'+task_id
        def change(verb, who, **kw):
            data = dict(expected_version=self.s.tasks[task_id]['version'], **kw)
            return call('tasks/{task}/'+verb, url+'/'+verb, data, who, expect=201)
        change('reassign', DUTY, worker=WORKER, reason_ref='permit')
        call('tasks/{task}', url, actor=BACKUP, expect=403)
        change('accept', WORKER)
        change('begin', WORKER)
        change('submit', WORKER, **visit(self.clock(), []))
        change('review', OWNER)
        change('return', OWNER, reason_ref='evidence')
        change('begin', WORKER)
        for _ in range(3):
            self.clock.advance(60)
            control('tick')
        assets = call('tasks/{task}', url, actor=WORKER)['current_evidence']
        change('submit', WORKER, **visit(self.clock(), [v['id'] for v in assets], resolved=True))
        change('review', OWNER)
        change('approve', OWNER, case_version=2)
        call('tasks/{offset}/{limit}', 'tasks/0/1', actor=OWNER)
        call('tasks/{task}/{offset}/{limit}', url+'/0/5', actor=OWNER)
        key = call('tasks/{task}', url, actor=OWNER)['task']['submission']
        call('tasks/{task}/evidence/{hash}', url+'/evidence/'+key, actor=OWNER)
        control('fault', fault='drop', sensor='flow', value=None)
        control('stop')
        control('restart')
        control('cancel')
        call('feed/{cursor}', 'feed/0', actor=OWNER)
        call('events/{cursor}/{limit}', 'events/0/3')
        call('audit/{offset}/{limit}', 'audit/0/20')
        self.assertEqual({r['template'] for r in self.rows if r['status'] < 300}, set(ROUTES))

    def test_catalogue_and_schema_counterexamples(self):
        self.assertEqual(set(DEFS['event']['properties']['type']['enum']), KINDS)
        self.assertEqual(DEFS['post_fault']['properties']['fault']['enum'], list(FAULTS))
        for row in ROUTES.values():
            self.assertIn(row['response'], DEFS)
            if row['method'] == 'POST':
                self.assertIn(row['request'], DEFS)
        def valid(data, kind):
            return matches(dict(data, operation_id='one'), DEFS['post_'+kind], DEFS)
        self.assertFalse(valid(dict(run_data('S3'), steps=11), 'run'))
        self.assertFalse(valid(dict(run_data('cold'), target='network'), 'run'))
        self.assertFalse(valid(dict(sensors=[dict(profiles()[0], provenance='REAL')]), 'virtual'))
        self.assertFalse(valid(dict(sensors=[dict(profiles()[0], unit='SCFM')]), 'virtual'))
        self.assertFalse(valid(dict(expected_version=1, fault='drop', value=1, sensor='flow'), 'fault'))
        self.assertFalse(matches(dict(status='HEALTHY'), DEFS['diagnostic'], DEFS))
        self.assertFalse(matches(dict(error='bad'), DEFS['error'], DEFS))
        self.assertFalse(matches(dict(safe=True), DEFS['submitted'], DEFS))

    def test_recorded_http_examples_match_specific_contract(self):
        captured = load('operations.examples.json')
        self.assertTrue(captured['scope'].startswith('SIMULATED'))
        templates = set()
        for row in captured['examples']:
            contract = ROUTES[row['template']]
            self.assertEqual(row['method'], contract['method'])
            self.assertEqual(row['request_schema'], contract['request'])
            if row['request_schema']:
                self.assertTrue(matches(row['request'], DEFS[contract['request']], DEFS), row['template'])
            if row['status'] < 300:
                self.assertEqual(row['response_schema'], contract['response'])
                templates.add(row['template'])
            else:
                self.assertEqual(row['response_schema'], 'error')
            self.assertTrue(matches(row['body'], DEFS[row['response_schema']], DEFS), row['template'])
        self.assertEqual(templates, set(ROUTES))
