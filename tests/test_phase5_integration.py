import sqlite3
import unittest
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from unittest.mock import patch

from backend.phase3.demo import Clock
from backend.phase5.demo import declare, demonstrate, request_for, session
from backend.store import utc_text


class IntegrationTests(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.api, self.call = self.enterContext(session(':memory:', self.clock))
        declare(self.call, self.clock)
        self.data = request_for(self.call, self.call('archive'), 'freeze_hold')
        self.store = self.api.store

    def test_sql_rollback(self):
        original = self.store._save

        def fail():
            original()
            raise sqlite3.OperationalError('exercise rollback')

        with patch.object(self.store, '_save', side_effect=fail):
            self.call('archive-experiments', self.data, expected=(503,))
        self.assertFalse(self.store.snapshots or self.store.runs or self.store.operation_ids)
        self.call('archive-experiments', self.data, expected=(201,))
        self.assertEqual(len(self.store.runs), 1)
        self.assertTrue(self.store.verify_audit_chain()[0])

    def test_simultaneous_claim_and_cancel(self):
        receipt = self.call('archive-experiments', self.data)
        route = 'runs/' + receipt['id']
        started, release = Event(), Event()
        execute = self.api.archive_adapter.execute

        def delay(job):
            started.set()
            if not release.wait(5):
                raise RuntimeError('test timeout')
            return execute(job)

        request = dict(operation_id='claim', expected_version=1)
        with patch.object(self.api.archive_adapter, 'execute', side_effect=delay), ThreadPoolExecutor(1) as pool:
            future = pool.submit(self.call, route + '/start', request)
            try:
                self.assertTrue(started.wait(5))
                self.call(route + '/start', dict(request, operation_id='other'), expected=(409,))
                self.call(route + '/cancel', dict(operation_id='stop', expected_version=2))
            finally:
                release.set()
            future.result()
        record = self.call(route)
        self.assertEqual(record['state'], 'CANCELLED')
        self.assertNotIn('result', record)

    def test_episode_expiry(self):
        receipt = self.call('archive-experiments', self.data)
        route = 'runs/' + receipt['id']
        execute = self.api.archive_adapter.execute

        def expire(job):
            self.call('/v1/weather', dict(event_id='exercise', action='clear', at=utc_text(self.clock())))
            return execute(job)

        with patch.object(self.api.archive_adapter, 'execute', side_effect=expire):
            self.call(route + '/start', dict(operation_id='run', expected_version=1))
        record = self.call(route)
        self.assertEqual(record['state'], 'FAILED')
        self.assertNotIn('variants', record['result'])
        self.call(route + '/replay', dict(operation_id='rerun', expected_version=3), expected=(403,))


class DemonstrationTests(unittest.TestCase):
    def test_http_restart_and_replay(self):
        report = demonstrate()
        self.assertEqual(len(report['experiments']), 9)
        self.assertTrue(report['audit_intact'] and report['replay_equal'])
        self.assertGreaterEqual(report['events'], 27)
        self.assertEqual(report['experiments']['masked_input']['trial'], {})
        for family in report['experiments'].values():
            self.assertTrue(all(check['passed'] for check in family['checks'].values()))
