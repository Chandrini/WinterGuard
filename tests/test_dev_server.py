"""Local-only acceptance checks. Never print or persist a generated bearer."""
from contextlib import redirect_stderr, redirect_stdout
from datetime import timedelta
from io import StringIO
from http.client import HTTPConnection
import json
from pathlib import Path
import socket
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from urllib.parse import urlsplit

from backend import dev_session
from backend.dev_server import development_host, issue_duty
from backend.dev_session import ARCHIVE, HOST, LAB, request_session
from backend.phase3.demo import DUTY, OWNER, OTHER
from backend.phase4.demo import WORKER, profiles


ROOT = Path(__file__).resolve().parents[1]
SITE = '/v2/synthetic-regression-v1/'
HISTORY = '/v2/hansville-landfill/archive'


def call(server, path, token=None, payload=None):
    connection = HTTPConnection(HOST, urlsplit(server).port, timeout=5)
    headers = {'Content-Type': 'application/json'}
    if token:
        headers['Authorization'] = 'Bearer ' + token
    try:
        body = None if payload is None else json.dumps(payload)
        connection.request('GET' if body is None else 'POST', path, body, headers)
        response = connection.getresponse()
        return response.status, json.loads(response.read())
    finally:
        connection.close()


class CommandLine(unittest.TestCase):
    def test_external_address_refused_by_real_cli(self):
        refusal = subprocess.run(
            [sys.executable, '-S', '-m', 'backend.dev_session', '--server', 'http://192.0.2.1:8765'],
            cwd=ROOT, capture_output=True, timeout=20)
        self.assertEqual(refusal.returncode, 2)
        self.assertFalse(refusal.stdout)
        self.assertIn(b'invalid choice', refusal.stderr)


class DevelopmentHost(unittest.TestCase):
    def setUp(self):
        temp = self.enterContext(TemporaryDirectory(dir=ROOT))
        self.directory = Path(temp) / 'private'

    def host(self):
        return self.enterContext(development_host(self.directory))

    def test_fixed_loopback_shutdown_restart_and_no_duplicate_seed(self):
        self.assertEqual((LAB, ARCHIVE), ('http://127.0.0.1:8765', 'http://127.0.0.1:8766'))
        with development_host(self.directory) as (lab, archive):
            token = request_session(LAB, self.directory)
            self.assertEqual(call(LAB, SITE+'registry', token)[0], 200)
            self.assertEqual(call(ARCHIVE, HISTORY)[0], 401)
            self.assertTrue((self.directory / 'control.json').is_file())
            with self.assertRaises(OSError):
                with development_host(self.directory):
                    self.fail('second writer started')
            self.assertEqual(call(LAB, SITE+'registry', token)[0], 200)
        self.assertFalse((self.directory / 'control.json').exists())
        for api in (lab, archive):
            with self.assertRaises(sqlite3.ProgrammingError):
                api.store.db.execute('SELECT 1')
        for port in (8765, 8766, 8767):
            with self.assertRaises(OSError):
                socket.create_connection((HOST, port), timeout=1).close()
        with development_host(self.directory) as (restored, _):
            self.assertEqual(len(restored.store.frames), 1)
            self.assertEqual(call(LAB, SITE+'registry', token)[0], 401)
            self.assertTrue(restored.store.verify_audit_chain()[0])

    def test_seed_and_phase3_phase4_read_routes(self):
        lab, archive = self.host()
        token = request_session(LAB, self.directory)
        status, registry = call(LAB, SITE+'registry', token)
        self.assertEqual(status, 200)
        self.assertEqual(registry['facility'], lab.store.site.id)
        self.assertEqual(registry['scope'], 'LAB')
        self.assertEqual({s['sensor'] for s in registry['sensors']}, {s['sensor'] for s in profiles()})
        self.assertTrue(all(s['provenance'] == 'SIMULATED' for s in registry['sensors']))
        self.assertEqual(len(lab.store.observations), len(profiles()))
        self.assertEqual(call(LAB, SITE+'streams/winter', token)[1]['state'], 'PAUSED')
        for route in ('assessment/branch-a', 'twin/branch-a', 'events/0/20', 'cases/0/20'):
            self.assertEqual(call(LAB, SITE+route, token)[0], 200, route)
        self.assertFalse(archive.store.sensors)
        self.assertFalse(lab.store.active_weather_id or archive.store.active_weather_id)
        self.assertFalse(lab.store.runs or archive.store.runs)

    def test_cli_issues_one_duty_session_without_logging_or_persisting_bearer(self):
        lab, _ = self.host()
        # Use the real CLI parser and a private test directory in another process.
        script = ('from backend import dev_session as cli\n'
                  'from pathlib import Path\n'
                  'import sys\n'
                  'cli.main([], directory=Path(sys.argv[1]))')
        result = subprocess.run([sys.executable, '-c', script, str(self.directory)], cwd=ROOT,
                                capture_output=True, timeout=60, text=True)
        self.assertEqual(result.returncode, 0)
        self.assertFalse(result.stderr)
        self.assertEqual(result.stdout.count('\n'), 1)
        token = result.stdout.rstrip('\n')
        actor = lab.store.sessions.resolve_token(token)
        self.assertIsNotNone(actor)
        self.assertEqual(actor.subject, DUTY)
        self.assertTrue(lab._duty(actor))
        self.assertEqual(call(LAB, SITE+'topology', token)[0], 200)
        for path in self.directory.iterdir():
            self.assertFalse(token.encode() in path.read_bytes())

    def test_reject_nonloopback_and_unrecognized_targets_before_io(self):
        with patch.object(dev_session, 'check_private') as access:
            for target in ('http://192.0.2.1:8765', 'http://0.0.0.0:8765', 'http://localhost:8765',
                           LAB+'@example.org', LAB+'/', LAB+'?x=1', 'http://127.0.0.1:8888'):
                with self.assertRaises(ValueError):
                    request_session(target, self.directory)
            access.assert_not_called()
        stdout, stderr = StringIO(), StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr), self.assertRaises(SystemExit) as error:
            dev_session.main(['--server', 'http://192.0.2.1:8765'], directory=self.directory)
        self.assertEqual(error.exception.code, 2)
        self.assertFalse(stdout.getvalue())
        self.assertIn('invalid choice', stderr.getvalue())

    def test_no_http_issuance_or_unauthorized_control(self):
        lab, _ = self.host()
        before = len(lab.store.sessions._by_id)
        with socket.create_connection((HOST, 8767), timeout=4) as control:
            control.sendall(f'not-authorized {LAB}\n'.encode())
            self.assertEqual(control.recv(1), b'')
        self.assertEqual(len(lab.store.sessions._by_id), before)
        self.assertEqual(call(LAB, '/v1/sessions/issue', payload={})[0], 404)
        with patch.dict(lab.store.roster, {('supervision', '*'): OWNER}):
            with self.assertRaises(PermissionError):
                issue_duty(lab)

    def test_authorization_expiry_and_revocation_still_apply(self):
        lab, _ = self.host()
        self.assertEqual(call(LAB, SITE+'registry')[0], 401)
        owner, _ = lab.store.sessions.issue(OWNER)
        worker, _ = lab.store.sessions.issue(WORKER)
        other, _ = lab.store.sessions.issue(OTHER)
        self.assertEqual(call(LAB, SITE+'twin/branch-a', owner)[0], 200)
        self.assertEqual(call(LAB, SITE+'twin/network', owner)[0], 403)
        self.assertEqual(call(LAB, SITE+'assessment/branch-a', other)[0], 403)
        self.assertEqual(call(LAB, SITE+'cases/0/20', worker)[0], 403)
        token = request_session(LAB, self.directory)
        later = lab.store.now() + timedelta(seconds=lab.store.sessions.ttl_s + 1)
        with patch.object(lab.store, 'clock', return_value=later):
            self.assertEqual(call(LAB, SITE+'registry', token)[1]['code'], 'SESSION_EXPIRED')
        self.assertEqual(call(LAB, '/v1/sessions/revoke', token, {})[0], 200)
        self.assertEqual(call(LAB, SITE+'registry', token)[0], 401)

    def test_phase5_archive_isolated_and_weather_gate_intact(self):
        _, archive = self.host()
        lab_token = request_session(LAB, self.directory)
        token = request_session(ARCHIVE, self.directory)
        owner, _ = archive.store.sessions.issue(OWNER)
        self.assertEqual(call(ARCHIVE, HISTORY, lab_token)[0], 401)
        self.assertEqual(call(LAB, SITE+'registry', token)[0], 401)
        self.assertEqual(call(LAB, SITE+'archive', lab_token)[0], 404)
        self.assertEqual(call(ARCHIVE, HISTORY, owner)[0], 403)
        status, info = call(ARCHIVE, HISTORY, token)
        self.assertEqual(status, 200)
        self.assertEqual(info['scope'], 'ARCHIVE')
        path = HISTORY + '/' + info['revision'] + '/condensate/COND-TANK-1/0/1'
        self.assertEqual(call(ARCHIVE, path, token)[0], 200)
        from backend.phase5.demo import request_for
        request = request_for(lambda route: call(ARCHIVE, '/'+archive.base+route, token)[1],
                              info, 'tank_inventory')
        status, error = call(ARCHIVE, HISTORY+'-experiments', token, request)
        self.assertEqual((status, error['code']), (403, 'NO_EXTREME_WEATHER'))
