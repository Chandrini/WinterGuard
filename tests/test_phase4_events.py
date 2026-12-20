from concurrent.futures import ThreadPoolExecutor
from email.message import Message
from http.client import HTTPConnection
import json
from threading import Event, Thread
from unittest.mock import patch, Mock

from phase4_support import Lab, DUTY, OWNER, OTHER, WORKER, sensor, PIPE
from backend import create_http_server
from backend.phase3.model import digest
from backend.phase4 import events
from backend.phase4.demo import demonstrate


class Journal(Lab):
    def start_http(self):
        self.http = create_http_server(self.api)
        thread = Thread(target=self.http.serve_forever, kwargs={'poll_interval':.02}, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 4)
        self.addCleanup(self.http.server_close)
        self.addCleanup(self.http.shutdown)

    def fetch(self, path='feed/0', who=DUTY, **extra):
        conn = HTTPConnection(*self.http.server_address, timeout=4)
        try:
            headers = {'Authorization':'Bearer '+self.people[who][0], **extra}
            conn.request('GET', path if path.startswith('/') else '/'+self.api.base+path, headers=headers)
            response = conn.getresponse()
            raw = response.read()
            self.assertEqual(len(raw), int(response.getheader('Content-Length')))
            if response.getheader('Content-Type').startswith('application/json'):
                return response.status, json.loads(raw)
            self.assertEqual(response.getheader('Content-Type'), 'text/event-stream; charset=utf-8')
            self.assertEqual(response.getheader('Cache-Control'), 'no-store')
            blocks = raw.decode().strip().split('\n\n')
            self.assertTrue(blocks[0].startswith(':'))
            result = []
            for block in blocks[1:]:
                key, kind, body = block.splitlines()
                item = json.loads(body.removeprefix('data: '))
                self.assertEqual(key, 'id: '+item['id'])
                self.assertEqual(kind, 'event: '+item['type'])
                result.append(item)
            return response.status, result
        finally:
            conn.close()

    def test_committed_event_order_hash_and_idempotent_delivery(self):
        self.setup_stream()
        self.tick(0, key='frame')
        rows = list(self.s.timeline.values())
        self.tick(0, key='frame', status=200)
        self.assertEqual(list(self.s.timeline.values()), rows)
        self.assertEqual([e['sequence'] for e in rows], list(range(1, len(rows)+1)))
        for e in rows:
            self.assertEqual(e['id'], digest({k:v for k, v in e.items() if k != 'id'}))
            self.assertEqual(e['provenance'], 'SIMULATED')
        page = self.call('events/0/12')
        rest = self.call('events/'+page['cursor']+'/50')
        self.assertEqual(page['items']+rest['items'], rows)
        self.assertEqual(self.call('events/'+rest['cursor']+'/1')['items'], [])
        self.call('events/0/51', status=422)
        with self.assertRaises(RuntimeError):
            events.emit(self.s, 'ALERT_GENERATED', PIPE, 'test', {})
        with self.assertRaises(ValueError), self.s.transaction('timeline'):
            events.emit(self.s, 'UNSUPPORTED', PIPE, 'test', {})
        self.assertEqual(list(self.s.timeline.values()), rows)

    def test_actual_sse_reconnect_after_receipt_and_sector_filtering(self):
        self.start_http()
        self.setup_stream()
        self.tick(0)
        expected = list(self.s.timeline.values())
        code, first = self.fetch()
        self.assertEqual(code, 200)
        self.assertEqual(first, expected[:25])
        code, second = self.fetch(**{'Last-Event-ID':first[-1]['id']})
        self.assertEqual(code, 200)
        self.assertEqual(second, expected[25:50])
        self.assertEqual(self.fetch('feed/'+first[-1]['id'])[1], second)
        owner = self.fetch(who=OWNER)[1]
        self.assertEqual(owner, self.call('events/0/25', who=OWNER)['items'])
        self.assertTrue(owner and all(e['sector'] == 'A' and 'sequence' not in e for e in owner))
        cursor = owner[0]['id']
        self.assertEqual(self.fetch('feed/'+cursor, OTHER), self.fetch('feed/absent', OTHER))
        self.assertEqual(self.fetch('feed/'+cursor, OTHER)[0], 403)
        self.assertEqual(self.fetch(**{'Last-Event-ID':'not an id'})[0], 422)
        self.assertEqual(self.fetch(who=WORKER)[0], 403)
        self.assertEqual(self.fetch('/v1/facilities/hansville')[0], 200)

    def test_idle_http_watch_wakes_after_real_commit(self):
        self.start_http()
        entered = Event()
        original = self.s.changed.wait_for
        def wait(predicate, timeout):
            entered.set()
            return original(predicate, timeout=timeout)
        with patch.object(self.s.changed, 'wait_for', side_effect=wait), ThreadPoolExecutor(1) as pool:
            live = pool.submit(self.fetch)
            self.assertTrue(entered.wait(2))
            self.call('virtual', dict(sensors=[sensor('flow', [.02])]))
            code, received = live.result(timeout=4)
        self.assertEqual(code, 200)
        self.assertEqual(received, list(self.s.timeline.values()))
        self.assertEqual(received[0]['type'], 'VIRTUAL_REGISTERED')

    def test_read_is_not_ack_and_interrupted_writer_keeps_cursor_replayable(self):
        self.setup_stream([sensor('flow', [.02])])
        expected = self.call('events/0/25')
        handler = Mock(path='/'+self.api.base+'feed/0', headers=Message())
        handler.wfile.write.side_effect = BrokenPipeError('closed client')
        self.api.serve_feed(handler, self.duty)
        handler.wfile.write.assert_called_once()
        self.assertEqual(self.call('events/0/25'), expected)
        self.assertFalse(self.s.cases or self.s.actions)
        self.start_http()
        held = 0
        try:
            for _ in range(8):
                self.assertTrue(self.s.listeners.acquire(False))
                held += 1
            code, body = self.fetch()
            self.assertEqual((code, body['code']), (429, 'LISTENER_LIMIT'))
        finally:
            for _ in range(held):
                self.s.listeners.release()
        self.assertEqual(self.fetch()[1], expected['items'])

    def test_sector_and_duty_only_audit_visibility(self):
        self.alert()
        own = self.call('events/0/50', who=OWNER)['items']
        other = self.call('events/0/50', who=OTHER)['items']
        self.assertTrue(any(e['asset'] == PIPE for e in own))
        self.assertFalse(any(e['asset'] == PIPE for e in other))
        self.call('audit/0/10', who=OWNER, status=403)
        ledger = self.call('audit/0/50')
        self.assertTrue(ledger['intact'])
        self.assertTrue(any(e['event'] == 'WORKER_ASSIGN' for e in ledger['items']))

    def test_full_synthetic_HTTP_incident_and_restart(self):
        report = demonstrate()
        self.assertEqual((report['initial'], report['risk']), ('NOMINAL', 'WATCH'))
        self.assertIn('instrument failure', report['causes'])
        self.assertIn('frozen condensate', report['causes'])
        self.assertEqual(report['diagnosis'], ['STALE', 'FAILED', 'SUSPECT', 'SUSPECT', 'HEALTHY'])
        self.assertEqual((report['task'], report['review'], report['incident']),
                         ('COMPLETED', 'READY_FOR_REVIEW', 'CLOSED'))
        sequence = report['sequence']
        self.assertEqual(sequence.count('INSPECTION_SUBMITTED'), 2)
        self.assertEqual(sequence.count('SIMULATION_COMPLETED'), 3)
        self.assertEqual(sequence.count('INCIDENT_CLOSED'), 1)
        order = ['MEASUREMENT_RECEIVED', 'DIAGNOSTIC_CHANGED', 'ASSET_RISK_CHANGED', 'ALERT_GENERATED',
               'INCIDENT_CREATED', 'INCIDENT_ASSIGNED', 'SIMULATION_STARTED', 'SIMULATION_COMPLETED',
               'ALERT_ACKNOWLEDGED', 'INSPECTION_SUBMITTED', 'SENSOR_STALE', 'INCIDENT_REVIEWED',
               'RECOVERY_PROPOSED', 'INCIDENT_CLOSED']
        positions = [sequence.index(k) for k in order]
        self.assertEqual(positions, sorted(positions))
        restored = report['reopened']
        self.assertTrue(report['audit_intact'] and restored['audit_intact'] and restored['same_events'])
        self.assertTrue(restored['same_audit_tail'])
        self.assertEqual(restored['records'], 141)
        self.assertEqual(restored['submissions'], 2)
        self.assertEqual(restored['cases'], ['CLOSED'])
        self.assertEqual(restored['events'], len(sequence))
        self.assertEqual(restored['runs'], 3)
        self.assertEqual(report['sse_received'], 25)
        self.assertGreater(report['network_delta_ice_kg'], 0.)
        self.assertGreater(report['component_trial']['ice_kg'], 0.)

    def test_operation_server_concurrent_get_uses_bounded_worker_pool(self):
        self.start_http()
        self.assertEqual(self.http.max_handlers, 16)
        self.setup_stream([sensor('flow', [.02])])
        self.tick(0)
        with ThreadPoolExecutor(max_workers=4) as workers:
            requests = [workers.submit(self.fetch, 'diagnostics/flow') for _ in range(8)]
            for request in requests:
                code, body = request.result(timeout=5)
                self.assertEqual((code, body['status']), (200, 'HEALTHY'))
        self.assertEqual(len(self.s.observations), 1)
        self.assertEqual(len(self.s.frames), 1)
