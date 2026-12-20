"""Local LAB clients. No external provider, staff credentials, real equipment or device control."""
from pathlib import Path
import sys
import unittest
from datetime import timedelta
from tempfile import TemporaryDirectory
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend.phase4.demo import (ACTORS, BACKUP, DUTY, OWNER, OTHER, WORKER, PIPE,
                                 laboratory, sensor, profiles, plan, run_data, visit)
from backend.store import utc_text


class Lab(unittest.TestCase):
    def setUp(self):
        self.folder = TemporaryDirectory(dir=ROOT)
        self.addCleanup(self.folder.cleanup)
        self.path = Path(self.folder.name)/'candidate.sqlite'
        self.open()

    def open(self, path=':memory:', clock=None, **options):
        self.api, self.clock = laboratory(path, clock=clock, **options)
        self.s = self.api.store
        self.addCleanup(self.s.close)
        self.people = {a:self.s.sessions.issue(a) for a in ACTORS}
        self.duty = self.people[DUTY][1]

    def call(self, endpoint, data=None, who=DUTY, status=None, key=None):
        payload = dict(data, operation_id=key or uuid4().hex) if data is not None else None
        actor = self.people[who][1] if isinstance(who, str) else who
        result = self.api.v2(actor, 'GET' if payload is None else 'POST', self.api.base+endpoint, payload)
        self.assertEqual(result.status_code, status or (200 if payload is None else 201), (endpoint, result.body))
        return result.body

    def setup_stream(self, specs=None, key='winter', samples=20):
        items = specs or profiles()
        self.call('virtual', dict(sensors=items))
        self.call('streams', plan(items, key, samples))
        self.control('start', key)

    def control(self, action, name='winter', **kw):
        return self.call(f'streams/{name}/'+action, dict(expected_version=self.s.streams[name]['version'], **kw))

    def tick(self, seconds=60, name='winter', **kw):
        self.clock.advance(seconds)
        return self.call(f'streams/{name}/tick', {}, **kw)

    def inject(self, mode, sid='flow', value=None):
        return self.control('fault', sensor=sid, fault=mode, value=value)

    def weather(self):
        response = self.api.post_weather(self.duty, dict(event_id='winter', action='declare', at=utc_text(self.clock())))
        self.assertEqual(response.status_code, 201)

    def solve(self, scenario='S3', initial='current', **changes):
        config = dict(run_data(scenario, initial), **changes)
        receipt = self.call('runs', config)
        return self.launch(receipt['id'])

    def launch(self, key):
        self.call('runs/'+key+'/start', dict(expected_version=1))
        return self.call('runs/'+key)

    def alert(self):
        self.setup_stream()
        self.tick(0)
        self.tick()
        self.tick()
        self.case_id = next(iter(self.s.cases))
        self.case = 'cases/'+self.case_id
        self.call(self.case+'/ack', dict(expected_version=1), OWNER)
        task = self.call('tasks', dict(case=self.case_id, worker=WORKER, due=None, expected_version=2))
        self.task = 'tasks/'+task['id']
        self.task_id = task['id']

    def task_op(self, action, worker=WORKER, **kw):
        obj = self.s.tasks[self.task_id]
        return self.call(self.task+'/'+action, dict(expected_version=obj['version'], **kw), worker)

    def evidence(self, resolved=True):
        info = self.call('assessment/'+PIPE, who=OWNER)
        return visit(self.clock(), [v['id'] for v in info['observed'].values()], resolved=resolved)

    def inspect(self):
        self.alert()
        self.task_op('accept')
        self.task_op('begin')
        for _ in range(3):
            self.tick()
        self.task_op('submit', **self.evidence())
        self.task_op('review', OWNER)
