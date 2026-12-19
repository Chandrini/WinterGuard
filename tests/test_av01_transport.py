"""AV-01: loopback, synchronized late bodies, client receipt and bounded cleanup."""
from copy import deepcopy
from http.client import HTTPResponse
import json
from pathlib import Path
import socket
import sys
from threading import Event, Thread
import unittest
from unittest.mock import Mock, patch

# The project checker starts Python in tools; resolve this checkout explicitly.
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend import BackendAPI, LocalStore, create_http_server
from backend.api import CLOSE_GRACE_S, MAX_DISCARD_BYTES, MAX_CLOSING_READERS
from backend.limits import MAX_BODY_BYTES
from test_phase2_remediation_backend import T0, obs


class ReadProgress:
    """Observe input without changing its byte count or the socket timeout."""

    def __init__(self, stream, probe):
        self.stream = stream
        self.probe = probe

    def __getattr__(self, name):
        return getattr(self.stream, name)

    def read1(self, limit):
        self.probe.requested.append(limit)
        self.probe.reading.set()
        self.probe.boundary.set()
        chunk = self.stream.read1(limit)
        self.probe.consumed += len(chunk)
        return chunk


class Probe:
    def __init__(self):
        self.boundary = Event()
        self.reading = Event()
        self.closed = Event()
        self.consumed = 0
        self.requested = []


class AV01Transport(unittest.TestCase):
    def setUp(self):
        self.store = LocalStore(clock=lambda: T0)
        self.api = BackendAPI(self.store)
        self.token, _ = self.store.sessions.issue('demo-thermal-B')
        _, owner = self.store.sessions.issue('demo-thermal-A')
        ingest = self.api.post_observation(owner, obs(1, wall=None))
        self.incident = ingest.body['opened_incidents'][0]
        self.before = self.snapshot()
        self.server = create_http_server(self.api)
        self.assertEqual(self.server.RequestHandlerClass.timeout, 10)
        self.assertEqual(MAX_BODY_BYTES, 65536)
        self.assertLess(CLOSE_GRACE_S, 4)
        test = self

        class Observed(self.server.RequestHandlerClass):
            def setup(handler):
                super().setup()
                handler.rfile = ReadProgress(handler.rfile, test.probe)

        self.server.RequestHandlerClass = Observed
        finish = self.server.shutdown_request

        def closed(sock):
            active = self.probe
            try:
                finish(sock)
            finally:
                active.closed.set()
                active.boundary.set()

        self.server.shutdown_request = closed
        self.thread = Thread(target=self.server.serve_forever, args=(0.02,), daemon=True)
        self.thread.start()
        self.addCleanup(self.stop_server)

    def stop_server(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(4)
        self.assertFalse(self.thread.is_alive())
        self.assertTrue(self.store.verify_audit_chain()[0])
        self.assertTrue(self.store.verify_security_chain()[0])
        # Avoid printing any private session-table contents on assertion failure.
        after = self.snapshot()
        self.assertEqual([name for name in after if self.before[name] != after[name]], [])

    def snapshot(self):
        with self.store.lock:
            fields = (
                'incidents', 'seen_observations', 'latest_by_stream', 'latest_by_sensor',
                'audit_log', 'outbox', 'operation_ids', 'sim_idempotency', 'reports',
                'simulation_runs', 'simulation_times', 'weather_episodes', 'active_weather_id',
                'security_log', 'security_anchor', 'security_evictions', 'suppressed_failures',
                '_failure_times', 'roster', 'ops_config',
            )
            data = {key: getattr(self.store, key) for key in fields}
            data['sessions'] = self.store.sessions._by_id
            data['token_lookup'] = self.store.sessions._by_token_hash
            data['computing'] = self.store.simulation_lock.locked()
            return deepcopy(data)

    def start(self, method, route, length):
        self.probe = Probe()
        client = socket.create_connection(self.server.server_address, timeout=4)
        self.addCleanup(client.close)
        headers = (
            f'{method} /v1/{route} HTTP/1.1\r\nHost: localhost\r\n'
            f'Authorization: Bearer {self.token}\r\nConnection: close\r\n'
            f'Content-Type: application/json\r\nContent-Length: {length}\r\n\r\n'
        )
        client.sendall(headers.encode('ascii'))
        return client

    def assert_receiving(self):
        self.assertTrue(self.probe.boundary.wait(4), 'no server lifecycle signal')
        self.assertTrue(self.probe.reading.is_set(), 'full close before request-body receive')

    def receive(self, client, status, code, message, allow=None):
        with HTTPResponse(client) as response:
            response.begin()
            raw = response.read()
            self.assertEqual(response.status, status)
            self.assertEqual(response.getheader('Content-Type'), 'application/json')
            self.assertEqual(response.getheader('Cache-Control'), 'no-store')
            self.assertEqual(response.getheader('X-Content-Type-Options'), 'nosniff')
            self.assertEqual(response.getheader('Allow'), allow)
            self.assertEqual(int(response.getheader('Content-Length')), len(raw))
            self.assertEqual(json.loads(raw), {'code': code, 'error': message})
            return response.status, response.reason, response.getheaders(), raw

    def test_unsupported_method_receives_json_before_body(self):
        with self.start('PUT', 'observations', 2) as client:
            self.assert_receiving()
            self.receive(client, 405, 'METHOD_NOT_ALLOWED', 'method not allowed', 'POST')
            client.sendall(b'{}')
            self.assertTrue(self.probe.closed.wait(4))
            self.assertEqual(self.probe.consumed, 2)

    def test_equal_hidden_and_missing_replies_with_late_bodies(self):
        replies = []
        for identifier in (self.incident, 'absent'):
            with self.start('GET', 'incidents/' + identifier, 2) as client:
                self.assert_receiving()
                client.sendall(b'{}')
                replies.append(self.receive(client, 403, 'INCIDENT_UNAVAILABLE', 'incident unavailable'))
                self.assertTrue(self.probe.closed.wait(4))
                self.assertEqual(self.probe.consumed, 2)
        self.assertEqual(*replies)

    def test_oversize_complete_client_receipt_and_discard_ceiling(self):
        self.assertEqual(MAX_DISCARD_BYTES, 131072)
        for amount in (65537, MAX_DISCARD_BYTES + 1):
            with self.start('POST', 'weather', amount) as client:
                self.assert_receiving()
                accepted_for_discard = min(amount, MAX_DISCARD_BYTES)
                client.sendall(b'{}'.ljust(accepted_for_discard))
                self.receive(client, 413, 'BODY_TOO_LARGE', 'request body too large')
                self.assertTrue(self.probe.closed.wait(4))
                self.assertEqual(self.probe.consumed, accepted_for_discard)
                self.assertLessEqual(max(self.probe.requested), 8192)

    def test_abandon_and_then_use_another_connection(self):
        with self.start('POST', 'weather', 65537) as client:
            self.assert_receiving()
            client.sendall(b'{')
        self.assertTrue(self.probe.closed.wait(4))
        with self.start('GET', 'facilities/hansville', 0) as client:
            with HTTPResponse(client) as response:
                response.begin()
                self.assertEqual(response.status, 200)
                self.assertEqual(json.loads(response.read())['facility_id'], 'hansville-landfill')
        self.assertTrue(self.probe.closed.wait(4))

    def test_incomplete_sender_does_not_delay_reply_or_pin_worker(self):
        with self.start('POST', 'weather', 65537) as client:
            self.assert_receiving()
            client.sendall(b'{')
            self.receive(client, 413, 'BODY_TOO_LARGE', 'request body too large')
            # Keep our sending direction open until teardown has completed.
            self.assertTrue(self.probe.closed.wait(4))
            self.assertEqual(self.probe.consumed, 1)

    def test_short_ordinary_post_cannot_mutate(self):
        with self.start('POST', 'observations', 128) as client:
            client.sendall(b'{}')
            client.shutdown(socket.SHUT_WR)
            self.receive(client, 422, 'INVALID_JSON', 'invalid JSON request')
            self.assertTrue(self.probe.closed.wait(4))

    def test_repeated_first_attempt_rejections(self):
        for case in range(12):
            with self.subTest(case=case):
                with self.start('DELETE', 'weather', 2) as client:
                    self.assert_receiving()
                    client.sendall(b'{}')
                    self.receive(client, 405, 'METHOD_NOT_ALLOWED', 'method not allowed', 'POST')
                    self.assertTrue(self.probe.closed.wait(4))
                    self.assertEqual(self.probe.consumed, 2)

    def test_slow_input_does_not_renew_deadline(self):
        handler = self.server.RequestHandlerClass
        for budget in (CLOSE_GRACE_S, 10):
            obj = object.__new__(handler)
            obj.connection = Mock()
            obj.rfile = Mock()
            obj.rfile.read1.return_value = b'x'
            # Two successful single-byte reads must not buy a third budget.
            times = [0, 0, budget * 0.75, budget]
            with patch('backend.api.monotonic', side_effect=times):
                with self.assertRaises(TimeoutError):
                    list(obj._body_chunks(10, budget))
            self.assertEqual(obj.rfile.read1.call_count, 2)
            self.assertEqual([c.args[0] for c in obj.connection.settimeout.call_args_list],
                             [budget, budget * 0.25, 10])

    def test_close_slots_never_queue_or_leak(self):
        with patch('backend.api.BoundedSemaphore') as constructor:
            server = create_http_server(self.api)
        self.addCleanup(server.server_close)
        constructor.assert_called_once_with(MAX_CLOSING_READERS)
        slot = constructor.return_value
        slot.acquire.side_effect = [False, True]
        handler = object.__new__(server.RequestHandlerClass)
        handler.headers = {}
        handler._content_length = lambda: 2
        handler.wfile = Mock()
        handler.connection = Mock()
        handler.connection.shutdown.side_effect = ConnectionResetError()
        handler._finish_unread_body()
        slot.acquire.assert_called_once_with(blocking=False)
        slot.release.assert_not_called()
        handler.wfile.flush.assert_not_called()
        handler._finish_unread_body()
        slot.release.assert_called_once_with()

    def test_negative_control_observes_old_close_order(self):
        # Simulate only the prior teardown, not a fabricated socket error. On any OS
        # the synchronization assertion must detect close before the body can arrive.
        class LegacyClose(self.server.RequestHandlerClass):
            def _finish_unread_body(self):
                return

        self.server.RequestHandlerClass = LegacyClose
        with self.start('POST', 'weather', 65537):
            with self.assertRaisesRegex(AssertionError, 'full close before'):
                self.assert_receiving()
            self.assertTrue(self.probe.closed.is_set())
            self.assertEqual(self.probe.consumed, 0)
