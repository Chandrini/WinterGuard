"""Disposable lab-only rehearsal: real local HTTP, private CLI, deterministic test UTC."""
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from uuid import uuid4

from backend import dev_rehearsal as player
from backend import dev_session
from backend.dev_server import development_host, seed_lab
from backend.phase3.demo import Clock
from backend.phase4.demo import ACTORS, BACKUP, DUTY, OTHER, OWNER, WORKER, visit
from test_dev_server import call, LAB, ARCHIVE, SITE


class Isolation(unittest.TestCase):
    def test_persistent_host_refuses_rehearsal_identity(self):
        with TemporaryDirectory(dir=Path(__file__).resolve().parents[1]) as folder:
            directory = Path(folder)
            with development_host(directory) as (lab, archive):
                with self.assertRaises(RuntimeError):
                    dev_session.request_session(LAB, directory, rehearsal_user=OWNER)
                with self.assertRaises(ValueError):
                    seed_lab(archive, rehearsal=True)
                self.assertFalse(archive.store.cases)
                self.assertFalse(lab.store.cases)


class Rehearsal(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory(dir=Path(__file__).resolve().parents[1])
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.clock = Clock()
        override = patch('backend.dev_server.utc_now', self.clock)
        override.start()
        self.addCleanup(override.stop)
        self.host = development_host(self.folder, rehearsal=True)
        self.lab, archive = self.host.__enter__()
        self.addCleanup(self.host.__exit__, None, None, None)
        self.assertIsNone(archive)
        self.tokens = {}
        for user in ACTORS:
            out = StringIO()
            with redirect_stdout(out):
                dev_session.main(['--rehearsal-user', user], directory=self.folder)
            self.assertEqual(out.getvalue().count('\n'), 1)
            self.tokens[user] = out.getvalue().strip()
            actor = self.lab.store.sessions.resolve_token(self.tokens[user])
            self.assertEqual(actor.subject, user)
        self.cases = {row['asset_id']: row for row in self.api('cases/0/20')['items']}
        self.case = 'cases/' + self.cases['branch-a']['incident_id']

    def api(self, route, body=None, user=DUTY, expected=None):
        if body is not None:
            body = dict(body, operation_id=uuid4().hex)
        status, data = call(LAB, SITE + route, self.tokens[user], body)
        self.assertEqual(status, expected or (200 if body is None else 201), (route, data.get('code')))
        return data

    def test_repeat_seed_and_provenance(self):
        before = self.api('cases/0/20')
        seed_lab(self.lab, rehearsal=True)
        self.assertEqual(self.api('cases/0/20'), before)
        self.assertEqual(len(before['items']), 3)
        self.assertEqual(set(self.cases), {'branch-a', 'branch-b', 'blower'})
        for asset, row in self.cases.items():
            self.assertEqual(row['state'], 'OPEN')
            self.assertTrue(row['synthetic_fixture'])
            self.assertEqual(row['owner'], OTHER if asset == 'branch-b' else OWNER)
            self.assertEqual(row['reason'], 'UNCERTAIN' if asset == 'branch-b' else 'WATCH')
        self.assertEqual(self.api('assessment/branch-a')['observed']['flow']['value'], .005)
        self.assertEqual(self.api('assessment/branch-a')['observed']['wall']['value'], 270)
        blower = self.api('assessment/blower')['observed']
        self.assertEqual(blower['blower-gauge']['value'], 0)
        self.assertEqual(blower['blower_state']['value'], 0)
        wall = self.api('assessment/branch-b')['observed']['wall-b']
        self.assertIsNone(wall['value'])
        self.assertEqual(wall['source_provenance'], 'SIMULATED')
        self.assertEqual(wall['provenance'], 'UNAVAILABLE')
        self.assertFalse(list(self.folder.glob('*.sqlite*')))

    def test_allowlist_and_sector_visibility(self):
        with self.assertRaises(ValueError):
            dev_session.request_session(ARCHIVE, self.folder, rehearsal_user=OWNER)
        with self.assertRaises(ValueError):
            dev_session.request_session(LAB, self.folder, rehearsal_user='not-a-member')
        with self.assertRaises(RuntimeError):
            dev_session.request_session(LAB, self.folder)
        self.assertEqual(len(self.api('cases/0/20', user=OWNER)['items']), 2)
        self.assertEqual(len(self.api('cases/0/20', user=OTHER)['items']), 1)
        self.api(self.case, user=OTHER, expected=403)
        self.api(self.case + '/ack', dict(expected_version=1), DUTY, 403)
        for user in (WORKER, BACKUP):
            self.api('cases/0/20', user=user, expected=403)
            self.assertEqual(self.api('tasks/0/10', user=user)['items'], [])
        for user in (OWNER, OTHER, WORKER, BACKUP):
            self.api('streams/winter', user=user, expected=403)
        status, _ = call(LAB, '/v1/sessions/revoke', self.tokens[OWNER], {})
        self.assertEqual(status, 200)
        self.api(self.case, user=OWNER, expected=401)

    def test_freshness_boundary_and_manual_tick(self):
        self.clock.advance(90)
        self.assertEqual(self.api('assessment/branch-a')['health']['flow'], 'WATCH')
        self.clock.advance(1)
        self.assertEqual(self.api('assessment/branch-a')['health']['flow'], 'STALE')
        self.api('streams/winter/resume', dict(expected_version=6))
        frame = self.api('streams/winter/tick', {})
        self.assertEqual(frame['transmitted'], 7)
        fresh = self.api('assessment/branch-a')
        self.assertEqual(fresh['observed']['flow']['observed_at'], frame['at'])
        self.assertEqual(fresh['health']['flow'], 'DIAGNOSTIC_HOLD')
        self.assertEqual(self.api('streams/winter/tick', {}, expected=409)['code'], 'NOT_DUE')
        for _ in range(8):
            self.clock.advance(15)
            self.api('streams/winter/tick', {})
        self.assertEqual(self.api('assessment/branch-a')['health']['flow'], 'VALID')
        self.assertEqual(len(self.api('cases/0/20')['items']), 3)

    def test_bounded_player_pauses_and_does_not_close(self):
        def advance(seconds):
            self.clock.advance(int(seconds))

        output = StringIO()
        with patch('backend.dev_rehearsal.datetime') as date, patch.object(player.time, 'sleep', advance):
            date.now.side_effect = lambda zone: self.clock()
            with redirect_stdout(output):
                player.main(['play', '--frames', '10'], directory=self.folder)
        self.assertIn('SIMULATED', output.getvalue())
        self.assertEqual(self.api('streams/winter')['state'], 'PAUSED')
        self.assertEqual(self.api('streams/winter')['counts']['wall-b'], 11)
        self.assertEqual(self.api('assessment/branch-b')['health']['wall-b'], 'VALID')
        self.assertTrue(all(row['state'] == 'OPEN' for row in self.api('cases/0/20')['items']))

    def test_inspection_reassignment_and_explicit_owner_confirmation(self):
        self.api(self.case + '/ack', dict(expected_version=1), OWNER)
        job = self.api('tasks', dict(case=self.cases['branch-a']['incident_id'], worker=WORKER,
                                     expected_version=2, due=None))
        route = 'tasks/' + job['id']
        self.api(route + '/accept', dict(expected_version=1), WORKER)
        self.api(route + '/reassign', dict(expected_version=2, worker=BACKUP, reason_ref='demo'))
        self.api(route, user=WORKER, expected=403)
        self.api(route + '/accept', dict(expected_version=3), BACKUP)
        self.api(route + '/begin', dict(expected_version=4), BACKUP)
        self.api('streams/winter/resume', dict(expected_version=6))
        for _ in range(10):
            self.clock.advance(15)
            self.api('streams/winter/tick', {})
        self.api('streams/winter/pause', dict(expected_version=17))
        detail = self.api(route, user=BACKUP)
        refs = [entry['id'] for entry in detail['current_evidence']]
        evidence = visit(self.clock(), refs, resolved=True)
        self.api(route + '/submit', dict(evidence, expected_version=5), BACKUP)
        self.api(route + '/review', dict(expected_version=6), OWNER)
        self.api(route + '/approve', dict(expected_version=7, case_version=2), OWNER)
        self.assertEqual(self.api(self.case)['incident']['state'], 'INSPECTED')
        self.api(self.case + '/propose', dict(expected_version=3, resolution='demo'), OWNER)
        decision = dict(expected_version=4, decision='HUMAN_CONFIRM_CLOSURE', safe=True)
        for actor in (DUTY, WORKER, BACKUP, OTHER):
            self.api(self.case + '/confirm', decision, actor, 403)
        self.assertEqual(self.api(self.case)['incident']['state'], 'READY_FOR_REVIEW')
        self.api(self.case + '/confirm', decision, OWNER)
        self.assertEqual(self.api(self.case)['incident']['state'], 'CLOSED')
        self.assertTrue(self.lab.store.verify_audit_chain()[0])
