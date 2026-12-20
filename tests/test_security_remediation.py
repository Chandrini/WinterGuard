"""Offline regression checks for the local transaction and HTTP contracts."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from dataclasses import replace
from datetime import timedelta
from http.client import HTTPConnection
import json
from pathlib import Path
from threading import Thread, Barrier
import unittest
from unittest.mock import patch

from backend import BackendAPI, LocalStore, create_http_server
from backend.limits import AuditError, CapacityError, MAX_DEPTH, decode_object, within_limits
from test_phase2_remediation_backend import Base, obs, T0
import test_phase2_remediation_physics as physics_tests

ACK = dict(operation_id='same', expected_version=1)
WEATHER = dict(event_id='freeze', action='declare', at='2026-12-18T12:05:00Z')
MOVE = dict(ACK, new_owner='demo-duty', reason='shift', at=WEATHER['at'])
REVIEW = dict(operation_id='review', expected_version=2, inspection_ref='inspection',
              disposition='READY_FOR_REVIEW', at=WEATHER['at'], safe=True, stable=True,
              fresh=True, consistent=True)


class Transactions(Base):
    def snapshot(self):
        store = self.api.store
        keys = ('seen_observations', 'latest_by_stream', 'latest_by_sensor', 'incidents',
                'outbox', 'operation_ids', 'audit_log', 'active_weather_id', 'weather_episodes',
                'simulation_runs', 'sim_idempotency', 'reports')
        state = [getattr(store, name) for name in keys]
        return deepcopy(state + [self.sessions._by_id, self.sessions._by_token_hash])

    def assert_rollback(self, call):
        store = self.api.store
        before = self.snapshot()
        write = store.record_audit

        def interrupted(*args):
            write(*args)
            raise InterruptedError('injected after append')

        for fault in [OSError('write unavailable'), interrupted, lambda *args: None]:
            with patch.object(store, 'record_audit', side_effect=fault):
                result = call()
            self.assertEqual((result.status_code, result.body['code']), (503, 'AUDIT_UNAVAILABLE'))
            self.assertEqual(before, self.snapshot())
            self.assertEqual(store.verify_audit_chain(), (True, None))

    def test_capacity_before_ingest_with_and_without_alarm(self):
        store = self.api.store
        store.max_audit_records = len(store.audit_log)
        before = self.snapshot()
        for wall in [None, 3]:
            self.assertEqual(self.api.post_observation(self.op_a, obs(1, wall=wall)).status_code, 507)
            self.assertEqual(before, self.snapshot())
        store.max_audit_records += 1
        self.open_incident()
        self.assertEqual(self.api.post_observation(self.op_a, obs(1, wall=None)).status_code, 200)
        self.assertEqual((len(store.outbox), len(store.incidents), len(store.audit_log)), (1, 1, 5))
        self.assertTrue(store.verify_audit_chain()[0])

    def test_interrupted_staged_business_write_recovers_before_retry(self):
        store = self.api.store
        before = self.snapshot()

        class Interruption(BaseException):
            pass

        def interrupt(*args):
            self.assertEqual(len(store.incidents), 1)
            self.assertEqual(len(store.outbox), 1)
            raise Interruption()

        with patch.object(store, 'record_audit', side_effect=interrupt):
            with self.assertRaises(Interruption):
                self.open_incident()
        self.assertEqual(before, self.snapshot())
        self.open_incident()
        self.assertEqual(len(store.seen_observations), 1)
        self.assertTrue(store.verify_audit_chain()[0])

    def test_updates_and_invalidation_rollback_and_retry(self):
        incident = self.open_incident()
        ack = lambda: self.api.post_incident_ack(self.op_a, incident, ACK)
        self.assert_rollback(ack)
        self.assertEqual(ack().body['version'], 2)
        self.api.post_observation(self.op_a, obs(2))
        review = lambda: self.api.post_incident_review(self.op_a, incident, REVIEW)
        self.assert_rollback(review)
        self.assertEqual(review().body['version'], 3)
        self.assert_rollback(lambda: self.api.post_observation(self.op_a, obs(3)))
        move = lambda: self.api.post_incident_reassign(self.duty, incident, dict(MOVE, expected_version=3))
        self.assert_rollback(move)
        self.assertEqual(move().body['version'], 4)
        self.assertEqual(len(self.api.store.operation_ids), 3)
        self.assertEqual([r['event'] for r in self.api.store.audit_log[4:]], [
            'INGEST_OBSERVATION', 'INCIDENT_ACK', 'INGEST_OBSERVATION',
            'INCIDENT_READY_FOR_REVIEW', 'INCIDENT_REASSIGN'])

    def test_weather_simulation_and_revocation_atomicity(self):
        declare = lambda: self.api.post_weather(self.duty, WEATHER)
        self.assert_rollback(declare)
        self.assertEqual(declare().status_code, 201)
        self.assert_rollback(lambda: self.api.post_weather(self.duty, dict(WEATHER, action='clear')))
        simulate = lambda: self.api.post_simulation(self.duty, dict(idempotency_key='retry'))
        self.assert_rollback(simulate)
        self.assertEqual(simulate().status_code, 201)
        self.assertEqual(simulate().status_code, 200)
        self.assertEqual(len(self.api.store.reports), 1)
        self.assert_rollback(lambda: self.api.post_session_revoke(self.duty))
        self.assertEqual(self.sessions.check(self.duty), 'ok')

    def test_parallel_retries_commit_once_and_chain_orders_distinct_writes(self):
        barrier = Barrier(8)

        def ingest(i):
            barrier.wait(timeout=5)
            return self.api.post_observation(self.op_a, obs(1, wall=None, run=str(i // 2))).status_code

        with ThreadPoolExecutor(8) as pool:
            statuses = list(pool.map(ingest, range(8)))
        self.assertEqual(sorted(statuses), [200] * 4 + [201] * 4)
        store = self.api.store
        self.assertEqual((len(store.incidents), len(store.outbox), len(store.audit_log)), (4, 4, 8))
        self.assertEqual(store.verify_audit_chain(), (True, None))

    def test_same_principal_replays_conflicts_other_principal_independent(self):
        a = self.open_incident()
        b = self.api.post_observation(self.op_b, obs(1, 'branch-b', None)).body['opened_incidents'][0]
        for owner, incident in [(self.op_a, a), (self.op_b, b)]:
            self.assertEqual(self.api.post_incident_ack(owner, incident, ACK).status_code, 200)
            before = self.snapshot()
            for req in [ACK, dict(ACK, expected_version=2)]:
                self.assertEqual(self.api.post_incident_ack(owner, incident, req).body['code'], 'REPLAY')
            self.assertEqual(self.snapshot(), before)
        self.assertEqual(self.api.post_incident_ack(self.op_b, a, ACK).status_code, 403)
        self.assertEqual(len(self.api.store.operation_ids), 2)

    def test_cache_authorization_conflict_and_duty_change(self):
        self.api.post_weather(self.duty, WEATHER)
        payload = dict(idempotency_key='duty')
        self.assertEqual(self.api.post_simulation(self.duty, payload).status_code, 201)
        self.assertEqual(self.api.post_simulation(self.duty, dict(payload, steps=3)).status_code, 409)
        self.api.store.roster['supervision', '*'] = 'next-duty'
        _, other = self.sessions.issue('next-duty')
        self.assertEqual(self.api.post_simulation(self.duty, payload).status_code, 403)
        self.assertEqual(self.api.post_simulation(other, payload).body['run_id'], 'run-2')
        self.assertEqual(self.api.get_report(self.op_a, 'run-1'), self.api.get_report(self.op_a, 'absent'))

    def test_access_rechecked_before_simulation_commit(self):
        from backend.api import run_hansville_scenario
        self.api.post_weather(self.duty, WEATHER)

        def compute(*args, **kwargs):
            self.sessions.revoke(self.duty.session_id)
            return run_hansville_scenario(*args, **kwargs)

        with patch('backend.api.run_hansville_scenario', side_effect=compute):
            response = self.api.post_simulation(self.duty, dict(idempotency_key='during'))
        self.assertEqual(response.status_code, 401)
        self.assertFalse(self.api.store.sim_idempotency or self.api.store.simulation_runs or self.api.store.reports)

    def test_outbox_incident_weather_operation_limits(self):
        store = self.api.store
        for name in ['max_outbox', 'max_incidents', 'max_weather']:
            before = self.snapshot()
            with patch.object(store, name, 0):
                if name == 'max_weather':
                    res = self.api.post_weather(self.duty, WEATHER)
                else:
                    res = self.api.post_observation(self.op_a, obs(1, wall=None))
            self.assertEqual(res.status_code, 507)
            self.assertEqual(before, self.snapshot())
        incident = self.open_incident()
        store.max_operations = 0
        before = self.snapshot()
        self.assertEqual(self.api.post_incident_ack(self.op_a, incident, ACK).status_code, 507)
        self.assertEqual(before, self.snapshot())

    def test_request_fields_and_audit_boundaries(self):
        store = self.api.store
        before = self.snapshot()
        for payload in [dict(obs(1), run_id='r' * 65), dict(obs(1), missing=['x'] * 65),
                        dict(obs(1), step=2**63), dict(obs(1), metadata={'extra': 'x' * 1025})]:
            self.assertEqual(self.api.post_observation(self.op_a, payload).status_code, 422)
        with self.assertRaises(CapacityError):
            store.record_audit('TEST', None, {'meta': ['a' * 1000] * 9})
        self.assertEqual(before, self.snapshot())
        self.assertEqual(self.api.post_observation(self.op_a, obs(1, run='r' * 64)).status_code, 201)
        incident = self.open_incident()
        for req in [dict(MOVE, reason='x' * 501), dict(MOVE, operation_id='a' * 65),
                    dict(MOVE, description='x' * 1025)]:
            self.assertEqual(self.api.post_incident_reassign(self.duty, incident, req).status_code, 422)
        self.assertEqual(self.api.post_incident_ack(self.op_a, incident, dict(ACK, operation_id='a' * 64)).status_code, 200)
        self.api.post_observation(self.op_a, obs(2))
        for length, expected in [(513, 422), (512, 200)]:
            req = dict(REVIEW, inspection_ref='i' * length)
            self.assertEqual(self.api.post_incident_review(self.op_a, incident, req).status_code, expected)
        move = dict(MOVE, expected_version=3, reason='x' * 500)
        self.assertEqual(self.api.post_incident_reassign(self.duty, incident, move).status_code, 200)
        self.assertEqual(store.audit_log[-1]['detail']['reason'], 'x' * 500)

    def test_run_limits_and_arrays(self):
        self.api.post_weather(self.duty, WEATHER)
        req = dict(idempotency_key='a', prior_ineffective_actions=['x'] * 20)
        before = self.snapshot()
        self.assertEqual(self.api.post_simulation(self.duty, dict(req, prior_ineffective_actions=['x'] * 21)).status_code, 422)
        with patch('backend.api.MAX_RUN_BYTES', 1):
            self.assertEqual(self.api.post_simulation(self.duty, req).status_code, 507)
        self.assertEqual(before, self.snapshot())
        self.assertEqual(self.api.post_simulation(self.duty, req).status_code, 201)


class Authentication(Base):
    def test_unknown_identity_and_negative_adapter_decisions(self):
        store = self.api.store
        errors = []
        for call in [lambda: self.sessions.issue('unknown-synthetic'),
                     lambda: self.sessions.deny_issuance('INVALID_CREDENTIALS'),
                     lambda: self.sessions.deny_issuance('DISABLED')]:
            with self.assertRaises(ValueError) as error:
                call()
            errors.append(str(error.exception))
        self.assertEqual(errors, ['authentication failed'] * 3)
        self.assertEqual([row['category'] for row in store.security_log],
                         ['ROSTER_DENIED', 'INVALID_CREDENTIALS', 'DISABLED'])
        self.assertEqual(len(self.sessions._by_id), 4)
        self.assertEqual(store.verify_security_chain(), (True, None))
        store.security_log[1]['outcome'] = 'changed'
        self.assertEqual(store.verify_security_chain(), (False, 1))

    def test_success_failure_and_secret_exclusion(self):
        token, actor = self.sessions.issue('demo-duty')
        store = self.api.store
        self.assertEqual(store.audit_log[-1]['event'], 'SESSION_ISSUED')
        self.assertEqual(self.api.get_hansville_facility(None).status_code, 401)
        self.assertEqual(self.api.get_hansville_facility(replace(actor, expired=True)).status_code, 403)
        self.assertEqual(store.security_log[-1]['category'], 'EXPIRED')
        self.api.post_session_revoke(actor)
        records = json.dumps([store.audit_log, store.security_log])
        for private in (token, actor.session_id, self.sessions._hash(token), 'password', 'token_hash'):
            self.assertNotIn(private, records)
        self.assertEqual(set(store.security_log[0]), {'event', 'category', 'outcome', 'correlation',
                                                      'at', 'seq', 'hash', 'prev_hash'})

    def test_failure_rate_window_retention_and_business_isolation(self):
        store = self.api.store
        store.failure_limit = 2
        store.security_capacity = 2
        statuses = [self.api.get_hansville_facility(None).status_code for _ in range(6)]
        self.assertEqual(statuses, [401, 401, 429, 429, 429, 429])
        self.assertEqual((len(store.security_log), store.security_evictions, store.suppressed_failures), (2, 1, 3))
        self.assertEqual(len(store.audit_log), 4)
        self.assertEqual(self.api.get_hansville_facility(self.duty).status_code, 200)
        self.now[0] += timedelta(seconds=60)
        self.assertEqual(self.api.get_hansville_facility(None).status_code, 401)
        self.assertTrue(store.verify_security_chain()[0])

    def test_session_capacity_expiry_and_failed_issuance(self):
        store = self.api.store
        store.max_sessions = 4
        with self.assertRaises(CapacityError):
            self.sessions.issue('demo-duty')
        self.now[0] += timedelta(seconds=901)
        self.sessions.issue('demo-duty')
        self.assertEqual((len(self.sessions._by_id), len(self.sessions._by_token_hash)), (1, 1))
        with patch.object(store, 'record_audit', side_effect=OSError()):
            with self.assertRaises(AuditError):
                self.sessions.issue('demo-duty')
        with patch('backend.store._audit_hash', side_effect=OSError()):
            self.assertEqual(self.api.get_hansville_facility(None).status_code, 503)
        self.assertEqual((len(self.sessions._by_id), len(self.sessions._by_token_hash)), (1, 1))
        self.assertTrue(store.verify_audit_chain()[0])


class Transport(Base):
    def setUp(self):
        super().setUp()
        self.token, _ = self.sessions.issue('demo-thermal-B')
        self.server = create_http_server(self.api)
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        Thread(target=self.server.serve_forever, args=(0.02,), daemon=True).start()

    def request(self, path, method='GET', body=None, token=None):
        client = HTTPConnection(*self.server.server_address, timeout=4)
        headers = {'Content-Type': 'application/json', 'Authorization': 'Bearer ' + (token or self.token)}
        try:
            client.request(method, '/v1/' + path, body=body, headers=headers)
            response = client.getresponse()
            raw = response.read()
            self.assertEqual(response.getheader('Content-Type'), 'application/json')
            self.assertEqual(str(len(raw)), response.getheader('Content-Length'))
            json.loads(raw)
            return response.status, response.reason, response.getheaders(), raw
        finally:
            client.close()

    def test_hidden_and_absent_responses_match_exactly(self):
        incident = self.open_incident()
        for suffix, method in [('', 'GET'), ('/ack', 'POST'), ('/review', 'POST'),
                               ('/reassign', 'POST'), ('', 'DELETE'), ('', 'PUT')]:
            hidden = self.request('incidents/' + incident + suffix, method, b'{}')
            absent = self.request('incidents/absent' + suffix, method, b'{}')
            self.assertEqual(hidden, absent)
            self.assertEqual(hidden[0], 405 if method in ('DELETE', 'PUT') else 403)
        self.assertEqual(self.request('incidents')[0], 404)
        self.assertEqual(self.api.get_incident(self.op_a, incident).status_code, 200)
        self.assertEqual(self.api.get_incident(self.duty, incident).status_code, 200)
        self.api.store.roster['thermal', 'A'] = self.op_b.subject
        _, successor = self.sessions.issue(self.op_b.subject)
        self.assertEqual(self.api.post_incident_reassign(self.duty, incident, dict(MOVE, new_owner=successor.subject)).status_code, 200)
        self.assertEqual(self.api.get_incident(self.op_a, incident).status_code, 403)
        self.assertEqual(self.api.get_incident(successor, incident).status_code, 200)
        self.assertEqual(self.api.post_incident_ack(successor, incident, dict(ACK, expected_version=2)).status_code, 200)

    def test_json_unsupported_methods_and_internal_error(self):
        for path, method in [('observations', 'PUT'), ('simulations', 'DELETE'), ('weather', 'GET'),
                             ('facilities/hansville', 'POST'), ('reports/run-1', 'PATCH')]:
            res = self.request(path, method, b'{}')
            self.assertEqual(res[0], 405)
            self.assertEqual(json.loads(res[-1])['code'], 'METHOD_NOT_ALLOWED')
        with patch.object(self.api, 'get_hansville_facility', side_effect=RuntimeError('private')):
            response = self.request('facilities/hansville')
        self.assertEqual(response[0], 500)
        self.assertNotIn(b'private', response[-1])
        self.assertEqual(self.request('facilities/hansville')[0], 200)

    def test_depth_limits_malformed_and_responsive(self):
        def nested(depth):
            return b'{"a":' + b'[' * (depth - 1) + b'0' + b']' * (depth - 1) + b'}'

        self.assertTrue(within_limits(decode_object(nested(MAX_DEPTH))))
        self.assertEqual(decode_object(json.dumps({'k': '"' + '[' * 80}).encode())['k'][0], '"')
        allowed = self.request('weather', 'POST', nested(MAX_DEPTH))
        self.assertEqual(allowed[0], 403)  # parsed; non-duty actor
        for raw in [nested(MAX_DEPTH + 1), nested(20000), b'{', b'{"x":1,"x":2}', b'{"a":NaN}']:
            resp = self.request('observations', 'POST', raw)
            self.assertEqual((resp[0], json.loads(resp[-1])['code']), (422, 'INVALID_JSON'))
        self.assertEqual(self.request('weather', 'POST', b'{}' + b' ' * 65534)[0], 403)
        self.assertEqual(self.request('weather', 'POST', b'{}' + b' ' * 65535)[0], 413)
        self.assertEqual(self.request('facilities/hansville')[0], 200)
        self.assertFalse(self.api.store.seen_observations)

    def test_http_full_and_authentication_failures(self):
        store = self.api.store
        store.max_audit_records = len(store.audit_log)
        request = json.dumps(obs(1, asset='branch-b', wall=None)).encode()
        reply = self.request('observations', 'POST', request)
        self.assertEqual((reply[0], json.loads(reply[-1])['code']), (507, 'STORE_FULL'))
        self.assertFalse(store.incidents or store.outbox or store.seen_observations)
        a = self.request('facilities/hansville', token='invalid-fixture-one')
        b = self.request('facilities/hansville', token='invalid-fixture-two')
        self.assertEqual(a, b)
        self.assertEqual(a[0], 401)
        self.assertNotIn('invalid-fixture', json.dumps(store.security_log))
        self.assertEqual(len(store.security_log), 2)
        self.assertTrue(store.verify_security_chain()[0])


class DiagnosticControl(unittest.TestCase):
    def test_original_assertion_detects_excess_residual_with_empty_failure_flags(self):
        original = physics_tests.run_steps

        def corrupted(fac, n, **kwargs):
            results = original(fac, n, **kwargs)
            if n == 6:
                diagnostics = results[0].conservation_diagnostics
                self.assertFalse(diagnostics.failed_checks)
                wrong = replace(diagnostics, gas_mass_residual_kg_s=2 * diagnostics.gas_mass_tolerance_kg_s)
                results[0] = replace(results[0], conservation_diagnostics=wrong)
            return results

        case = physics_tests.WholeStreamMassTests('test_single_branch_multiple_branches_and_repeated_condensation')
        case.setUpClass()
        with patch.object(physics_tests, 'run_steps', side_effect=corrupted):
            with self.assertRaisesRegex(AssertionError, 'not less than or equal'):
                case.test_single_branch_multiple_branches_and_repeated_condensation()


class ResponseContracts(Base):
    def setUp(self):
        super().setUp()
        self.directory = Path(__file__).resolve().parents[1] / 'contracts/api/v1'
        self.defs = json.loads((self.directory / 'responses.v1.schema.json').read_text())['$defs']

    def check_shape(self, data, spec):
        # Structural subset only, not a general-purpose JSON Schema engine.
        if 'const' in spec:
            self.assertEqual(data, spec['const'])
        if 'enum' in spec:
            self.assertIn(data, spec['enum'])
        if 'type' in spec:
            kinds = {str: 'string', int: 'integer', bool: 'boolean', type(None): 'null',
                     list: 'array', dict: 'object'}
            self.assertIn(kinds[type(data)], spec['type'])
        if isinstance(data, dict) and 'properties' in spec:
            self.assertTrue(set(spec['required']) <= set(data))
            if not spec.get('additionalProperties', True):
                self.assertEqual(set(data), set(spec['properties']))
            for key, value in data.items():
                self.check_shape(value, spec['properties'].get(key, {}))
        if isinstance(data, list):
            if 'prefixItems' in spec:
                self.assertEqual(len(data), len(spec['prefixItems']))
                for item, rule in zip(data, spec['prefixItems']):
                    self.check_shape(item, rule)
            elif 'items' in spec:
                for item in data:
                    self.check_shape(item, spec['items'])

    def test_captured_success_error_examples_and_negative_controls(self):
        examples = json.loads((self.directory / 'response-examples.json').read_text())
        for name, (status, body) in examples.items():
            key = 'incident' if name in ('detail', 'ack', 'review', 'reassign') else name
            spec = self.defs['error' if status >= 400 else key]
            self.check_shape(body, spec)
            with self.assertRaises(AssertionError):
                self.check_shape({}, spec)
        self.assertEqual(self.api.post_session_revoke(self.op_a, {'extra': True}).status_code, 422)
        self.assertEqual(self.api.post_session_revoke(self.op_a, {}).status_code, 200)

    def test_live_both_run_and_report_envelopes(self):
        self.api.post_weather(self.duty, WEATHER)
        for target in ('synthetic_regression', 'hansville'):
            payload = dict(idempotency_key=target, target=target)
            for expected in (201, 200):
                response = self.api.post_simulation(self.duty, payload)
                self.assertEqual(response.status_code, expected)
                self.check_shape(response.body, self.defs['simulation'])
                report = self.api.get_report(self.duty, response.body['run_id'])
                self.assertEqual(report.status_code, 200)
                self.check_shape(report.body, self.defs['report'])
                with self.assertRaises(AssertionError):
                    self.check_shape(dict(report.body, generated_inputs=False), self.defs['report'])

    def test_atomic_multi_event_invalidation(self):
        store = self.api.store
        incident = self.open_incident()
        self.api.post_incident_ack(self.op_a, incident, ACK)
        self.api.post_observation(self.op_a, obs(2))
        self.assertEqual(self.api.post_incident_review(self.op_a, incident, REVIEW).status_code, 200)
        before = deepcopy(store.audit_log)
        store.max_audit_records = len(before) + 1
        self.assertEqual(self.api.post_observation(self.op_a, obs(3)).status_code, 507)
        self.assertEqual(store.audit_log, before)
        self.assertEqual(store.incidents[incident].state, 'READY_FOR_REVIEW')
        store.max_audit_records += 1
        self.assertEqual(self.api.post_observation(self.op_a, obs(3)).status_code, 201)
        self.assertEqual(store.incidents[incident].state, 'ACKNOWLEDGED')
        self.assertEqual(store.audit_log[-2]['detail']['incidents'], [incident])
        self.assertTrue(store.verify_audit_chain()[0])
