from phase4_support import Lab, DUTY, OWNER, WORKER, PIPE, laboratory, sensor, run_data
from unittest.mock import patch
from concurrent.futures import ThreadPoolExecutor
import sqlite3
import subprocess
import sys


class Persistence(Lab):
    def test_restart_preserves_task_evidence_graph_telemetry_and_audit_not_sessions(self):
        self.open(self.path)
        self.inspect()
        self.weather()
        job = self.solve('S3')
        old_token = self.people[DUTY][0]
        counts = (len(self.s.observations), len(self.s.diagnostic_history), len(self.s.timeline), len(self.s.audit_log))
        prior = list(self.s.timeline.values())
        self.s.close()
        self.open(self.path, clock=self.clock)
        self.assertIsNone(self.s.sessions.resolve_token(old_token))
        self.assertEqual(self.s.streams['winter']['state'], 'PAUSED')
        self.assertEqual(self.s.runs[job['id']]['result_digest'], job['result_digest'])
        self.assertEqual(len(self.s.virtual), 16)
        self.assertEqual(len(self.s.observations), counts[0])
        self.assertEqual(len(self.s.diagnostic_history), counts[1])
        self.assertEqual(list(self.s.timeline.values())[:counts[2]], prior)
        self.assertGreater(len(self.s.audit_log), counts[3])
        self.assertTrue(self.s.verify_audit_chain()[0])
        self.assertEqual(self.call(self.task, who=OWNER)['submission']['worker'], WORKER)
        self.assertEqual(self.call(self.task, who=WORKER)['task']['state'], 'UNDER_REVIEW')
        self.assertEqual(len(self.call('history/'+PIPE+'/live/0/3')['items']), 3)
        self.assertEqual(len(self.s.actions), 2)
        self.assertEqual(self.s.active_weather_id, 'winter')

    def test_backup_restore_without_overwriting_existing_backup(self):
        self.open(self.path)
        self.setup_stream([sensor('flow', [.02])])
        self.tick(0, key='sample')
        copy = self.path.with_name('backup.sqlite')
        self.s.backup(copy)
        with self.assertRaises(FileExistsError):
            self.s.backup(copy)
        self.tick(60)
        self.s.close()
        self.open(copy, clock=self.clock)
        self.assertEqual(len(self.s.observations), 1)
        self.assertEqual(self.s.streams['winter']['state'], 'PAUSED')
        replay = self.tick(0, key='sample', status=200)
        self.assertEqual(replay['counts']['flow'], 1)
        self.assertEqual(len(self.s.frames), 1)
        self.assertTrue(self.s.verify_audit_chain()[0])

    def test_failure_after_SQL_write_rolls_back_every_store_and_retries_once(self):
        self.open(self.path)
        self.setup_stream([sensor('flow', [0.])])
        original = self.s._save
        before = (len(self.s.timeline), len(self.s.audit_log), self.s.generation)
        def fail():
            original()
            raise sqlite3.OperationalError('simulated SQL failure')
        with patch.object(self.s, '_save', side_effect=fail):
            self.tick(0, key='frame', status=503)
        self.assertEqual((len(self.s.timeline), len(self.s.audit_log), self.s.generation), before)
        for key in ('observations', 'events', 'slots', 'diagnostics', 'risk_log', 'cases', 'actions', 'outbox', 'imports', 'frames', 'generated'):
            self.assertFalse(getattr(self.s, key), key)
        self.assertNotIn((DUTY, 'frame'), self.s.operation_ids)
        self.s.close()
        self.open(self.path, clock=self.clock)
        self.assertFalse(self.s.observations or self.s.cases)
        self.control('resume')
        receipt = self.tick(0, key='frame')
        self.assertEqual(self.tick(0, key='frame', status=200), receipt)
        self.assertEqual(len(self.s.cases), 1)
        self.assertEqual(len(self.s.outbox), 1)
        self.assertTrue(self.s.verify_audit_chain()[0])

    def test_interrupted_run_becomes_interrupted_without_result(self):
        self.open(self.path)
        self.weather()
        key = self.call('runs', run_data('S1'))['id']
        with patch('backend.phase4.twin.execute', side_effect=RuntimeError('interrupt after claim')):
            self.call('runs/'+key+'/start', dict(expected_version=1), status=500)
        self.assertEqual(self.s.runs[key]['state'], 'RUNNING')
        self.s.close()
        self.open(self.path, clock=self.clock)
        run = self.call('runs/'+key)
        self.assertEqual(run['state'], 'INTERRUPTED')
        self.assertNotIn('result', run)
        self.assertTrue(any(r['event'] == 'JOB_INTERRUPTED' for r in self.s.audit_log))

    def test_concurrent_duplicate_ticks_single_commit(self):
        self.open(self.path)
        self.setup_stream([sensor('wall', [269.])])
        def tick(_):
            return self.api.v2(self.duty, 'POST', self.api.base+'streams/winter/tick', dict(operation_id='one'))
        with ThreadPoolExecutor(max_workers=5) as pool:
            replies = list(pool.map(tick, range(10)))
        self.assertEqual(sorted(r.status_code for r in replies), [200]*9+[201])
        self.assertTrue(all(r.body == replies[0].body for r in replies))
        self.assertEqual(len(self.s.frames), 1)
        self.assertEqual(len(self.s.cases), 1)
        self.assertEqual(len(self.s.observations), 1)
        self.assertEqual(sum(e['type'] == 'MEASUREMENT_RECEIVED' for e in self.s.timeline.values()), 1)

    def test_concurrent_writer_revision_rejects_stale_snapshot(self):
        self.open(self.path)
        alternate, _ = laboratory(self.path, clock=self.clock)
        self.addCleanup(alternate.store.close)
        alternate.store.sessions.issue(DUTY)
        self.call('virtual', dict(sensors=[sensor('pressure', [-22])]), status=503)
        self.assertFalse(self.s.virtual or self.s.sensors)

    def test_capacity_exhaustion_keeps_last_good_checkpoint(self):
        self.open(self.path, max_events=3)
        self.setup_stream([sensor('level', [.2])])
        self.tick(0, status=507)
        self.assertEqual(len(self.s.timeline), 3)
        self.assertFalse(self.s.observations or self.s.frames)
        self.assertEqual(self.s.streams['winter']['counts']['level'], 0)

    def test_database_integrity_check_and_no_bearer_in_checkpoint(self):
        self.open(self.path)
        self.setup_stream()
        self.tick(0)
        token = self.people[DUTY][0]
        for name, blob in self.s.db.execute('SELECT name,payload FROM wg_sections'):
            self.assertNotIn(token.encode(), blob)
            self.assertNotIn('session', name)
        self.s.db.execute("UPDATE wg_sections SET payload=? WHERE name='frames'", (b'[]',))
        self.s.close()
        with self.assertRaisesRegex(ValueError, 'checkpoint'):
            laboratory(self.path)

    def test_fresh_subprocess_can_restore_committed_frame(self):
        self.open(self.path)
        self.setup_stream([sensor('wall', [276])])
        self.tick(0)
        self.s.close()
        script = """from backend.phase4.demo import laboratory
import sys
api, clock = laboratory(sys.argv[1])
s = api.store
print(len(s.observations),s.streams['winter']['state'],s.verify_audit_chain()[0])
s.close()
"""
        # Exercise a fresh stdlib-only restore without unrelated site startup hooks.
        process = subprocess.run(
            [sys.executable, '-S', '-B', '-c', script, str(self.path)],
            capture_output=True, text=True, timeout=10)
        self.assertEqual(process.returncode, 0, process.stderr)
        self.assertEqual(process.stdout.strip(), '1 PAUSED True')

    def test_full_journal_allows_bounded_restart_notice_but_no_new_business(self):
        self.open(self.path, max_events=3)
        self.setup_stream([sensor('flow', [.02])])
        self.tick(0, status=507)
        self.s.close()
        self.open(self.path, clock=self.clock, max_events=3)
        self.assertEqual(self.s.streams['winter']['state'], 'PAUSED')
        self.assertEqual(list(self.s.timeline.values())[-1]['type'], 'STREAM_RECOVERED')
        self.assertTrue(self.s.verify_audit_chain()[0])
        self.call('streams/winter/resume', dict(expected_version=3), status=507)
        self.assertEqual(self.s.streams['winter']['state'], 'PAUSED')

    def test_denial_is_separately_durable_and_issued_session_is_not(self):
        self.open(self.path)
        history = len(self.s.audit_log)
        with self.assertRaises(ValueError):
            self.s.sessions.issue('not-on-demo-roster')
        self.assertEqual(len(self.s.audit_log), history)
        self.s.close()
        reopened, _ = laboratory(self.path, clock=self.clock)
        self.addCleanup(reopened.store.close)
        self.assertFalse(reopened.store.sessions._by_id)
        self.assertEqual(reopened.store.security_log[-1]['category'], 'ROSTER_DENIED')
        self.assertNotIn('not-on-demo-roster', str(reopened.store.security_log))
        self.assertTrue(reopened.store.verify_security_chain()[0])

    def test_persistent_v1_weather_incident_and_simulation_do_not_cross_v2(self):
        self.open(self.path)
        payload = dict(version=1, synthetic=True, run_id='p4', variant='candidate', asset_id=PIPE,
                     step=1, observed_at='2026-12-18T12:00:00Z', wall_c=None, pressure_gauge_pa=-300,
                     dry_flow_actual_m3h=60, methane_dry_fraction=.45, pool_depth_m=.02, missing=['wall_c'])
        first = self.api.post_observation(self.duty, payload)
        self.assertEqual(first.status_code, 201)
        incident = first.body['opened_incidents'][0]
        self.weather()
        config = dict(idempotency_key='exercise', target='synthetic_regression',
                    scenario_id='scenario_3_ice_restriction', steps=2)
        response = self.api.post_simulation(self.duty, config)
        self.assertEqual(response.status_code, 201)
        self.s.close()
        self.open(self.path, clock=self.clock)
        self.assertFalse(self.s.cases or self.s.runs or self.s.observations)
        self.assertIn(incident, self.s.incidents)
        self.assertEqual(self.api.post_observation(self.duty, payload).status_code, 200)
        reread = self.api.post_simulation(self.duty, config)
        self.assertEqual(reread.status_code, 200)
        self.assertEqual(reread.body, response.body)
        self.assertEqual(self.api.get_report(self.duty, reread.body['run_id']).status_code, 200)

    def test_delivery_interruption_after_claim_no_partial_report(self):
        self.open(self.path)
        self.weather()
        job = self.call('runs', run_data('S0'))
        path = 'runs/'+job['id']
        original = self.s.record_audit
        def fail(event, *args):
            if event == 'SIMULATION_COMPLETED':
                return None
            return original(event, *args)
        with patch.object(self.s, 'record_audit', side_effect=fail):
            reply = self.call(path+'/start', dict(expected_version=1), key='start', status=503)
        self.assertEqual(reply['code'], 'PUBLICATION_UNAVAILABLE')
        self.assertEqual(self.call(path)['state'], 'RUNNING')
        self.assertNotIn('result', self.s.runs[job['id']])
        self.assertNotIn('SIMULATION_COMPLETED', [e['type'] for e in self.s.timeline.values()])
        self.assertTrue(self.s.verify_audit_chain()[0])
        self.s.close()
        self.open(self.path, clock=self.clock)
        self.assertEqual(self.call(path)['state'], 'INTERRUPTED')
        receipt = self.call(path+'/start', dict(expected_version=1), key='start', status=200)
        self.assertEqual(receipt['state'], 'RUNNING')
        self.assertEqual(self.call(path)['state'], 'INTERRUPTED')
        replay = self.call(path+'/replay', dict(expected_version=3))
        self.assertEqual(self.launch(replay['id'])['state'], 'COMPLETED')
        self.assertEqual(len(self.s.runs), 2)
