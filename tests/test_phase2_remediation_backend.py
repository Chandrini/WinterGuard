"""Independent backend security tests for the Phase 2 remediation (D6, D7, D10, D12 and session/audit work)."""
from dataclasses import replace
from datetime import datetime, timedelta, timezone
import json
import sys
import threading
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend import ActorSession, BackendAPI, LocalStore, create_http_server  # noqa: E402
from backend.api import SOCKET_TIMEOUT_S  # noqa: E402
from backend.contract import validate_observation  # noqa: E402

T0 = datetime(2026, 12, 18, 12, 30, tzinfo=timezone.utc)


def obs(step, asset="branch-a", wall=2.0, run="r1", at=None):
    return {
        "version": 1, "synthetic": True, "run_id": run, "variant": "candidate", "asset_id": asset, "step": step,
        "observed_at": at or f"2026-12-18T12:{step:02d}:00Z", "wall_c": wall, "pressure_gauge_pa": -300,
        "dry_flow_actual_m3h": 60, "methane_dry_fraction": 0.45, "pool_depth_m": 0.02,
        "missing": [] if wall is not None else ["wall_c"],
    }


class Base(unittest.TestCase):
    def setUp(self):
        self.now = [T0]
        self.api = BackendAPI(LocalStore(clock=lambda: self.now[0]))
        self.sessions = self.api.store.sessions
        _, self.duty = self.sessions.issue("demo-duty")
        _, self.op_a = self.sessions.issue("demo-thermal-A")
        _, self.op_b = self.sessions.issue("demo-thermal-B")
        _, self.gas_a = self.sessions.issue("demo-gas-A")

    def open_incident(self):
        res = self.api.post_observation(self.op_a, obs(1, wall=None))
        self.assertEqual(res.status_code, 201)
        return res.body["opened_incidents"][0]


class ObservationAuthorizationTests(Base):
    """D6: explicit roster authorization for every ingestion."""

    def test_authorization_matrix(self):
        self.assertEqual(self.api.post_observation(self.op_a, obs(1)).status_code, 201)       # assigned operator
        self.assertEqual(self.api.post_observation(self.gas_a, obs(2)).status_code, 201)      # rostered in another department, same sector
        self.assertEqual(self.api.post_observation(self.op_b, obs(3)).status_code, 403)       # unassigned operator
        self.assertEqual(self.api.post_observation(self.duty, obs(4)).status_code, 201)       # supervisor
        self.api.store.roster.pop(("thermal", "A"))                                          # vacant sector slot
        vacant = self.api.post_observation(self.op_a, obs(5))
        self.assertEqual((vacant.status_code, vacant.body["code"]), (403, "NOT_ROSTERED_FOR_ASSET"))
        self.assertEqual(self.api.post_observation(self.duty, obs(6)).status_code, 201)

    def test_forged_altered_expired_and_revoked_identities(self):
        forged = ActorSession("demo-thermal-A", "thermal", ("A",))
        self.assertEqual(self.api.post_observation(forged, obs(1)).status_code, 401)
        widened = replace(self.op_a, sectors=("A", "B"))
        self.assertEqual(self.api.post_observation(widened, obs(1, asset="branch-b")).status_code, 401)
        promoted = replace(self.op_b, department="supervision", subject="demo-duty")
        self.assertEqual(self.api.post_weather(promoted, {"event_id": "e", "action": "declare", "at": "2026-12-18T12:00:00Z"}).status_code, 401)
        self.assertEqual(self.api.post_observation(None, obs(1)).status_code, 401)
        self.assertEqual(self.api.post_observation(replace(self.op_a, expired=True), obs(1)).status_code, 403)
        self.now[0] = T0 + timedelta(seconds=self.sessions.ttl_s + 1)
        self.assertEqual(self.api.post_observation(self.op_a, obs(1)).status_code, 403)
        self.now[0] = T0
        self.assertEqual(self.api.post_session_revoke(self.op_b).status_code, 200)
        self.assertEqual(self.api.get_hansville_facility(self.op_b).status_code, 401)
        with self.assertRaises(ValueError):
            self.sessions.issue("intruder")

    def test_future_timestamps_and_bounded_deduplication(self):
        future = obs(1, at="2026-12-18T12:36:00Z")  # beyond 300 s skew from 12:30
        self.assertEqual(self.api.post_observation(self.op_a, future).body["code"], "FUTURE_TIMESTAMP")
        self.assertEqual(self.api.post_observation(self.op_a, obs(1, at="2026-12-18T12:34:00Z")).status_code, 201)
        small = BackendAPI(LocalStore(clock=lambda: T0, max_observations=2))
        _, op = small.store.sessions.issue("demo-thermal-A")
        self.assertEqual(small.post_observation(op, obs(1)).status_code, 201)
        self.assertEqual(small.post_observation(op, obs(2)).status_code, 201)
        self.assertEqual(small.post_observation(op, obs(2)).status_code, 200)  # duplicate still recognised
        full = small.post_observation(op, obs(3))
        self.assertEqual((full.status_code, full.body["code"]), (507, "OBSERVATION_STORE_FULL"))


class ReassignmentTests(Base):
    """D7: controlled, audited reassignment."""

    def _reassign(self, actor, inc, version, new_owner, op="re-1"):
        return self.api.post_incident_reassign(actor, inc, {
            "operation_id": op, "expected_version": version, "new_owner": new_owner,
            "reason": "shift change", "at": "2026-12-18T12:10:00Z"})

    def test_workflow_permissions_and_audit(self):
        inc = self.open_incident()
        self.assertEqual(self._reassign(self.op_a, inc, 1, "demo-duty").status_code, 403)       # non-duty
        self.assertEqual(self._reassign(self.duty, inc, 1, "demo-gas-B").body["code"], "INELIGIBLE_ASSIGNEE")
        self.api.store.roster[("thermal", "A")] = "demo-thermal-B"                              # shift change
        _, op_b_a = self.sessions.issue("demo-thermal-B")
        self.assertEqual(self.api.post_incident_ack(op_b_a, inc, {"operation_id": "a0", "expected_version": 1}).status_code, 403)
        moved = self._reassign(self.duty, inc, 1, "demo-thermal-B")
        self.assertEqual(moved.status_code, 200)
        self.assertEqual((moved.body["owner"], moved.body["state"], moved.body["version"]), ("demo-thermal-B", "OPEN", 2))
        self.assertEqual(self.api.post_incident_ack(self.op_a, inc, {"operation_id": "a1", "expected_version": 2}).status_code, 403)
        self.assertEqual(self.api.post_incident_ack(op_b_a, inc, {"operation_id": "a2", "expected_version": 2}).status_code, 200)
        record = [r for r in self.api.store.audit_log if r["event"] == "INCIDENT_REASSIGN"][-1]
        self.assertEqual((record["detail"]["from"], record["detail"]["to"], record["actor"]), ("demo-thermal-A", "demo-thermal-B", "demo-duty"))
        self.assertEqual(self._reassign(self.duty, inc, 2, "demo-duty", op="re-1").body["code"], "REPLAY")
        self.assertEqual(self._reassign(self.duty, inc, 1, "demo-duty", op="re-9").body["code"], "STALE_VERSION")

    def test_reassignment_resets_review_and_cannot_bypass_it(self):
        inc = self.open_incident()
        self.api.post_incident_ack(self.op_a, inc, {"operation_id": "a1", "expected_version": 1})
        self.api.post_observation(self.op_a, obs(2))
        review = self.api.post_incident_review(self.op_a, inc, {
            "operation_id": "r1", "expected_version": 2, "inspection_ref": "insp", "disposition": "READY_FOR_REVIEW",
            "at": "2026-12-18T12:05:00Z", "safe": True, "stable": True, "fresh": True, "consistent": True})
        self.assertEqual(review.body["state"], "READY_FOR_REVIEW")
        moved = self._reassign(self.duty, inc, 3, "demo-duty")
        self.assertEqual((moved.body["state"], moved.body["inspection_ref"], moved.body["review_snapshot"]), ("OPEN", None, None))
        early = self.api.post_incident_review(self.duty, inc, {
            "operation_id": "r2", "expected_version": 4, "inspection_ref": "insp", "disposition": "READY_FOR_REVIEW",
            "at": "2026-12-18T12:06:00Z", "safe": True, "stable": True, "fresh": True, "consistent": True})
        self.assertEqual(early.body["code"], "INVALID_STATE")

    def test_concurrent_reassignments_commit_once(self):
        inc = self.open_incident()
        barrier = threading.Barrier(2)
        results = []

        def go(op, owner):
            barrier.wait()
            results.append(self._reassign(self.duty, inc, 1, owner, op=op).status_code)

        threads = [threading.Thread(target=go, args=("c1", "demo-duty")), threading.Thread(target=go, args=("c2", "demo-duty"))]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(sorted(results), [200, 409])
        self.assertEqual(self.api.get_incident(self.duty, inc).body["version"], 2)


class AuditFreshnessRateAndEndpointTests(Base):
    def test_audit_chain_detects_modification_deletion_and_reordering(self):
        self.open_incident()
        self.assertEqual(self.api.store.verify_audit_chain(), (True, None))
        log = self.api.store.audit_log
        original = json.loads(json.dumps(log))
        log[1]["detail"]["asset_id"] = "tampered"
        self.assertEqual(self.api.store.verify_audit_chain(), (False, 1))
        log[:] = json.loads(json.dumps(original))
        del log[1]
        self.assertFalse(self.api.store.verify_audit_chain()[0])
        log[:] = json.loads(json.dumps(original))
        log[0], log[1] = log[1], log[0]
        self.assertFalse(self.api.store.verify_audit_chain()[0])

    def test_review_freshness_future_time_and_site_max_age(self):
        inc = self.open_incident()
        self.api.post_incident_ack(self.op_a, inc, {"operation_id": "a1", "expected_version": 1})
        self.api.post_observation(self.op_a, obs(2))
        body = {"operation_id": "r1", "expected_version": 2, "inspection_ref": "insp", "disposition": "READY_FOR_REVIEW",
                "at": "2026-12-18T13:00:00Z", "safe": True, "stable": True, "fresh": True, "consistent": True}
        self.assertEqual(self.api.post_incident_review(self.op_a, inc, body).body["code"], "FUTURE_TIMESTAMP")
        self.api.store.ops_config["recovery_rules"]["maximum_age_seconds"] = 60
        stale = dict(body, at="2026-12-18T12:10:00Z")
        self.assertEqual(self.api.post_incident_review(self.op_a, inc, stale).body["code"], "STALE_EVIDENCE")
        self.api.store.ops_config["recovery_rules"]["maximum_age_seconds"] = None
        ok = self.api.post_incident_review(self.op_a, inc, stale)
        self.assertEqual(ok.status_code, 200)
        self.assertTrue(ok.body["review_snapshot"]["freshness_window"].startswith("NOT_SITE_DEFINED"))

    def test_time_window_rate_limit(self):
        api = BackendAPI(LocalStore(clock=lambda: self.now[0]), max_simulations_per_window=2, simulation_window_s=60)
        _, duty = api.store.sessions.issue("demo-duty")
        api.post_weather(duty, {"event_id": "e1", "action": "declare", "at": "2026-12-18T12:00:00Z"})
        self.assertEqual(api.post_simulation(duty, {"idempotency_key": "k1"}).status_code, 201)
        self.assertEqual(api.post_simulation(duty, {"idempotency_key": "k2"}).status_code, 201)
        limited = api.post_simulation(duty, {"idempotency_key": "k3"})
        self.assertEqual((limited.status_code, limited.body["code"]), (429, "RATE_LIMITED"))
        self.now[0] = T0 + timedelta(seconds=61)
        self.assertEqual(api.post_simulation(duty, {"idempotency_key": "k3"}).status_code, 201)

    def test_every_endpoint_requires_a_valid_session(self):
        forged = ActorSession("demo-duty", "supervision", ("A", "B"))
        calls = [
            lambda a: self.api.get_hansville_facility(a),
            lambda a: self.api.post_observation(a, obs(1)),
            lambda a: self.api.post_weather(a, {"event_id": "e", "action": "declare", "at": "2026-12-18T12:00:00Z"}),
            lambda a: self.api.get_incident(a, "inc-1"),
            lambda a: self.api.post_incident_ack(a, "inc-1", {"operation_id": "x", "expected_version": 1}),
            lambda a: self.api.post_incident_review(a, "inc-1", {"expected_version": 1}),
            lambda a: self.api.post_incident_reassign(a, "inc-1", {"expected_version": 1}),
            lambda a: self.api.post_simulation(a, {"idempotency_key": "x"}),
            lambda a: self.api.get_report(a, "run-1"),
            lambda a: self.api.post_session_revoke(a),
        ]
        self.open_incident()
        for call in calls:
            for actor in (None, forged):
                res = call(actor)
                self.assertEqual(res.status_code, 401, res.body)
                self.assertEqual(set(res.body), {"error", "code"})

    def test_http_bearer_sessions_revocation_and_socket_timeout(self):
        token, _ = self.sessions.issue("demo-duty")
        server = create_http_server(self.api, port=0)
        self.assertEqual(server.RequestHandlerClass.timeout, SOCKET_TIMEOUT_S)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = f"http://127.0.0.1:{server.server_address[1]}"

        def call(path, data=None, auth=token):
            headers = {"Content-Type": "application/json"}
            if auth:
                headers["Authorization"] = f"Bearer {auth}"
            try:
                with urlopen(Request(base + path, data=data, headers=headers, method="POST" if data else "GET"), timeout=5) as r:
                    return r.status, json.loads(r.read())
            except HTTPError as exc:
                return exc.code, json.loads(exc.read())
        try:
            self.assertEqual(call("/v1/facilities/hansville")[0], 200)
            self.assertEqual(call("/v1/facilities/hansville", auth="not-a-token")[1]["code"], "AUTHENTICATION_REQUIRED")
            self.assertEqual(call("/v1/sessions/revoke", data=b"{}")[0], 200)
            self.assertEqual(call("/v1/facilities/hansville")[0], 401)
        finally:
            server.shutdown()
            server.server_close()


class ContractAndFixtureTests(unittest.TestCase):
    def test_runtime_validator_matches_phase1_tool_without_runtime_dependency(self):
        sys.path.insert(0, str(ROOT / "tools"))
        from check import validate as tool_validate  # developer tool, used only for the equivalence check
        cases = json.loads((ROOT / "contracts" / "api" / "v1" / "fixtures.json").read_text())["cases"]["observation"]
        payloads = [c["payload"] for c in cases["valid"] + cases["invalid"]]
        payloads += [json.loads((ROOT / "contracts" / "observation.json").read_text()), {}, {"version": 1}]
        for payload in payloads:
            outcomes = []
            for fn in (validate_observation, tool_validate):
                try:
                    fn(payload)
                    outcomes.append("ok")
                except (ValueError, TypeError, KeyError):
                    outcomes.append("rejected")
            self.assertEqual(outcomes[0], outcomes[1], payload)
        for module in ("api.py", "store.py", "contract.py", "demo.py"):
            text = (ROOT / "backend" / module).read_text()
            self.assertNotIn("from tools", text)
            self.assertNotIn("import tools", text)

    def test_versioned_fixtures_produce_declared_status_and_code(self):
        root = ROOT / "contracts" / "api" / "v1"
        for schema in root.glob("*.schema.json"):
            doc = json.loads(schema.read_text())
            self.assertEqual(doc["x-api-version"], "v1")
            self.assertTrue(doc["$id"].endswith(schema.name))
        cases = json.loads((root / "fixtures.json").read_text())["cases"]
        for endpoint, spec in cases.items():
            for kind in ("valid", "invalid"):
                for case in spec[kind]:
                    api = BackendAPI(LocalStore(clock=lambda: T0))
                    _, actor = api.store.sessions.issue(spec["actor"])
                    _, duty = api.store.sessions.issue("demo-duty")
                    _, op_a = api.store.sessions.issue("demo-thermal-A")
                    if spec.get("requires_weather"):
                        api.post_weather(duty, {"event_id": "fx", "action": "declare", "at": "2026-12-18T12:00:00Z"})
                    if endpoint.startswith("incident_"):
                        inc = api.post_observation(op_a, obs(1, wall=None)).body["opened_incidents"][0]
                        handler = {"incident_ack": api.post_incident_ack, "incident_reassign": api.post_incident_reassign}[endpoint]
                        res = handler(actor, inc, case["payload"])
                    else:
                        handler = {"observation": api.post_observation, "weather": api.post_weather,
                                   "simulation": api.post_simulation}[endpoint]
                        res = handler(actor, case["payload"])
                    self.assertEqual(res.status_code, case["status"], (endpoint, case, res.body))
                    if kind == "invalid":
                        self.assertEqual(res.body["code"], case["code"], (endpoint, case))


if __name__ == "__main__":
    unittest.main()
