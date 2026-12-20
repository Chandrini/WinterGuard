"""End-to-end backend API, authorization, weather-gating, HTTP, and acceptance tests."""
import json
import sys
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from datetime import datetime, timedelta, timezone  # noqa: E402

from backend import (  # noqa: E402
    ActorSession,
    BackendAPI,
    LocalStore,
    create_http_server,
)
from backend.demo import run_end_to_end_demo  # noqa: E402


def _obs(step: int = 1, wall_c=None, run_id: str = "demo-run") -> dict:
    missing = ["wall_c"] if wall_c is None else []
    return {
        "version": 1,
        "synthetic": True,
        "run_id": run_id,
        "variant": "candidate",
        "asset_id": "header",
        "step": step,
        "observed_at": f"2026-12-18T12:0{step}:00Z",
        "wall_c": wall_c,
        "pressure_gauge_pa": -300,
        "dry_flow_actual_m3h": 60,
        "methane_dry_fraction": 0.45,
        "pool_depth_m": 0.02,
        "missing": missing,
    }


class BackendAcceptanceTests(unittest.TestCase):
    def setUp(self):
        self.now = [datetime(2026, 12, 18, 12, 30, tzinfo=timezone.utc)]
        self.api = BackendAPI(LocalStore(clock=lambda: self.now[0]))
        self.duty_token, self.duty = self.api.store.sessions.issue("demo-duty")
        self.op_a_token, self.op_a = self.api.store.sessions.issue("demo-thermal-A")
        self.op_b_token, self.op_b = self.api.store.sessions.issue("demo-thermal-B")
        _, self.non_human = self.api.store.sessions.issue("demo-thermal-A", is_human=False)

    def test_case1_ordinary_anomaly_dedup_and_shared_sector_routing(self):
        r1 = self.api.post_observation(self.op_a, _obs(step=1, wall_c=None))
        self.assertEqual(r1.status_code, 201)
        inc_id = r1.body["opened_incidents"][0]
        self.assertEqual(self.api.store.outbox[-1]["recipients"], ["demo-thermal-A", "demo-thermal-B"])
        self.assertFalse(self.api.store.outbox[-1]["twin_triggered"])

        # Exact duplicate is a no-op
        r_dup = self.api.post_observation(self.op_a, _obs(step=1, wall_c=None))
        self.assertEqual(r_dup.status_code, 200)
        self.assertEqual(r_dup.body["status"], "DUPLICATE_NOOP")
        self.assertEqual(len(self.api.store.incidents), 1)

        # Conflicting repeat returns 409
        r_conflict = self.api.post_observation(self.op_a, _obs(step=1, wall_c=2.0))
        self.assertEqual(r_conflict.status_code, 409)
        self.assertEqual(self.api.get_incident(self.op_a, inc_id).body["state"], "OPEN")

        # Missing roster slot falls back to demo-duty
        # D6: a vacant roster slot authorizes nobody; duty supervision ingests and owns the fallback.
        fallback_api = BackendAPI(LocalStore(clock=lambda: self.now[0]))
        _, fb_duty = fallback_api.store.sessions.issue("demo-duty")
        _, fb_op_a = fallback_api.store.sessions.issue("demo-thermal-A")
        fallback_api.store.roster.pop(("thermal", "A"))
        vacant = fallback_api.post_observation(fb_op_a, dict(_obs(step=1, wall_c=None), asset_id="branch-a"))
        self.assertEqual(vacant.status_code, 403)
        r_fb = fallback_api.post_observation(fb_duty, dict(_obs(step=1, wall_c=None), asset_id="branch-a"))
        fb_inc = fallback_api.get_incident(fb_duty, r_fb.body["opened_incidents"][0])
        self.assertEqual(fb_inc.body["owner"], "demo-duty")

    def test_case2_weather_declaration_gates_forecast_and_clear_preserves_incidents(self):
        # Without declared extreme weather, forecast simulation is rejected (403)
        no_weather = self.api.post_simulation(
            self.duty,
            {"idempotency_key": "k1", "target": "hansville", "scenario_id": "scenario_2_extreme_cold"},
        )
        self.assertEqual(no_weather.status_code, 403)

        # Non-duty user cannot declare extreme weather
        self.assertEqual(
            self.api.post_weather(self.op_a, {"event_id": "storm-1", "action": "declare", "at": "2026-12-18T12:00:00Z"}).status_code,
            403,
        )
        self.assertEqual(
            self.api.post_weather(self.duty, {"event_id": "storm-1", "action": "declare", "at": "2026-12-18T12:00:00Z"}).status_code,
            201,
        )
        ok_sim = self.api.post_simulation(
            self.duty,
            {"idempotency_key": "k2", "target": "hansville", "scenario_id": "scenario_2_extreme_cold"},
        )
        self.assertEqual(ok_sim.status_code, 201)

        # Open an incident, then clear weather -> incident stays open and new forecasts are blocked
        inc_id = self.api.post_observation(self.op_a, _obs(step=1, wall_c=None)).body["opened_incidents"][0]
        self.assertEqual(
            self.api.post_weather(self.duty, {"event_id": "storm-1", "action": "clear", "at": "2026-12-18T12:10:00Z"}).status_code,
            200,
        )
        self.assertEqual(self.api.get_incident(self.op_a, inc_id).body["state"], "OPEN")
        after_clear = self.api.post_simulation(
            self.duty,
            {"idempotency_key": "k3", "target": "hansville", "scenario_id": "scenario_2_extreme_cold"},
        )
        self.assertEqual(after_clear.status_code, 403)

    def test_case3_4_5_7_simulations_interventions_and_unavailable_visibility(self):
        self.api.post_weather(self.duty, {"event_id": "storm-1", "action": "declare", "at": "2026-12-18T12:00:00Z"})
        h_s5 = self.api.post_simulation(
            self.duty,
            {"idempotency_key": "s5", "target": "hansville", "scenario_id": "scenario_5_temp_sensor_failure"},
        )
        self.assertEqual(h_s5.status_code, 201)
        rep = self.api.get_report(self.duty, h_s5.body["run_id"]).body
        self.assertEqual(rep["risk_assessment"]["outcome"], "UNCERTAIN_DATA_HOLD")
        self.assertGreaterEqual(len(rep["unavailable_capabilities"]), 6)
        heating = next(o for o in rep["interventions"]["options"] if o["action_id"] == "targeted_pipe_heating")
        self.assertFalse(heating["feasible"])

        syn_s3 = self.api.post_simulation(
            self.duty,
            {
                "idempotency_key": "syn3",
                "target": "synthetic_regression",
                "scenario_id": "scenario_3_ice_restriction",
                "prior_ineffective_actions": ["inspect_drain_trap_and_sump"],
            },
        )
        self.assertEqual(syn_s3.status_code, 201)
        self.assertTrue(syn_s3.body["result"]["unaffected_branch_preserved"])
        self.assertEqual(syn_s3.body["interventions"]["options"][0]["action_id"], "schedule_vac_truck_haul")

    def test_case6_auth_stale_version_replay_and_ready_for_review_only(self):
        # Missing auth -> 401
        self.assertEqual(self.api.get_hansville_facility(None).status_code, 401)
        # Sector override in payload rejected -> 422
        bad = _obs(step=1, wall_c=None)
        bad["sector_override"] = True
        self.assertEqual(self.api.post_observation(self.op_a, bad).status_code, 422)

        # Open incident on branch-a (sector A only)
        obs_a = dict(_obs(step=1, wall_c=None), asset_id="branch-a")
        inc_id = self.api.post_observation(self.op_a, obs_a).body["opened_incidents"][0]

        # Wrong sector -> 403; expired user -> 403
        self.assertEqual(self.api.get_incident(self.op_b, inc_id).status_code, 403)
        _, short = self.api.store.sessions.issue("demo-thermal-A", ttl_s=1)
        self.now[0] += timedelta(seconds=2)
        self.assertEqual(self.api.get_incident(short, inc_id).status_code, 403)
        forged_expired = ActorSession(subject="demo-thermal-A", department="thermal", sectors=("A",), expired=True)
        self.assertEqual(self.api.get_incident(forged_expired, inc_id).status_code, 401)

        # Stale version on ack -> 409; valid ack -> version 2
        self.assertEqual(
            self.api.post_incident_ack(self.op_a, inc_id, {"expected_version": 99, "operation_id": "op1"}).status_code,
            409,
        )
        self.assertEqual(
            self.api.post_incident_ack(self.op_a, inc_id, {"expected_version": 1, "operation_id": "op2"}).status_code,
            200,
        )
        # Replay operation_id -> 409
        self.assertEqual(
            self.api.post_incident_ack(self.op_a, inc_id, {"expected_version": 2, "operation_id": "op2"}).status_code,
            409,
        )

        # Ingest valid observation so recovery channels are complete
        self.api.post_observation(self.op_a, dict(_obs(step=2, wall_c=2.0), asset_id="branch-a"))
        # Forged closure or non-human actor via review -> 403
        forged = self.api.post_incident_review(
            self.op_a,
            inc_id,
            {
                "expected_version": 2,
                "operation_id": "op3",
                "disposition": "CLOSED",
                "inspection_ref": "insp-1",
                "safe": True, "stable": True, "fresh": True, "consistent": True,
            },
        )
        self.assertEqual(forged.status_code, 403)
        non_human_rev = self.api.post_incident_review(
            self.non_human,
            inc_id,
            {
                "expected_version": 2,
                "operation_id": "op4",
                "disposition": "READY_FOR_REVIEW",
                "inspection_ref": "insp-1",
                "safe": True, "stable": True, "fresh": True, "consistent": True,
            },
        )
        self.assertEqual(non_human_rev.status_code, 403)

        # Valid human review stops strictly at READY_FOR_REVIEW
        ok_rev = self.api.post_incident_review(
            self.op_a,
            inc_id,
            {
                "expected_version": 2,
                "operation_id": "op5",
                "disposition": "READY_FOR_REVIEW",
                "inspection_ref": "insp-1",
                "at": "2026-12-18T12:05:00Z",
                "safe": True, "stable": True, "fresh": True, "consistent": True,
            },
        )
        self.assertEqual(ok_rev.status_code, 200)
        self.assertEqual(ok_rev.body["state"], "READY_FOR_REVIEW")

    def test_http_server_and_end_to_end_demo_runner(self):
        demo_summary = run_end_to_end_demo()
        self.assertEqual(demo_summary["hansville_status"], 200)
        self.assertEqual(demo_summary["incident_state"], "READY_FOR_REVIEW")
        self.assertEqual(len(demo_summary["hansville_report"]["unavailable_capabilities"]), 6)

        srv = create_http_server(self.api, port=0, session_resolver={"duty-token": self.duty}.get)
        port = srv.server_address[1]
        thread = threading.Thread(target=srv.serve_forever, daemon=True)
        thread.start()
        try:
            duty_headers = {
                "Authorization": "Bearer duty-token",
                "Content-Type": "application/json",
            }
            with urlopen(Request(f"http://127.0.0.1:{port}/v1/facilities/hansville", headers=duty_headers), timeout=5) as resp:
                self.assertEqual(resp.status, 200)
                data = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(data["facility_id"], "hansville-landfill")
                self.assertFalse(data["connectivity_known"])

            w_req = Request(
                f"http://127.0.0.1:{port}/v1/weather",
                data=json.dumps({"event_id": "http-storm", "action": "declare", "at": "2026-12-18T12:00:00Z"}).encode("utf-8"),
                headers=duty_headers,
                method="POST",
            )
            with urlopen(w_req, timeout=5) as resp:
                self.assertEqual(resp.status, 201)

            s_req = Request(
                f"http://127.0.0.1:{port}/v1/simulations",
                data=json.dumps({"idempotency_key": "http-s4", "target": "hansville", "scenario_id": "scenario_4_blower_failure"}).encode("utf-8"),
                headers=duty_headers,
                method="POST",
            )
            with urlopen(s_req, timeout=5) as resp:
                self.assertEqual(resp.status, 201)
                sim_data = json.loads(resp.read().decode("utf-8"))
                run_id = sim_data["run_id"]

            with urlopen(Request(f"http://127.0.0.1:{port}/v1/reports/{run_id}", headers=duty_headers), timeout=5) as resp:
                self.assertEqual(resp.status, 200)
                rep = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(rep["risk_assessment"]["outcome"], "CRITICAL_OUTAGE_OR_RESTRICTION")
        finally:
            srv.shutdown()
            srv.server_close()

class BackendSecurityHardeningTests(unittest.TestCase):
    def setUp(self):
        self.now = [datetime(2026, 12, 18, 12, 30, tzinfo=timezone.utc)]
        self.api = BackendAPI(LocalStore(clock=lambda: self.now[0]))
        self.duty_token, self.duty = self.api.store.sessions.issue("demo-duty")
        self.op_a_token, self.op_a = self.api.store.sessions.issue("demo-thermal-A")
        self.op_b_token, self.op_b = self.api.store.sessions.issue("demo-thermal-B")

    def _ready_incident(self):
        incident_id = self.api.post_observation(
            self.op_a, dict(_obs(step=1, wall_c=None), asset_id="branch-a")
        ).body["opened_incidents"][0]
        ack = self.api.post_incident_ack(self.op_a, incident_id, {"expected_version": 1, "operation_id": "ack-1"})
        self.assertEqual(ack.status_code, 200)
        return incident_id

    def _review(self, operation_id, at="2026-12-18T12:05:00Z"):
        return {
            "expected_version": 2, "operation_id": operation_id, "disposition": "READY_FOR_REVIEW",
            "inspection_ref": "insp-1", "at": at,
            "safe": True, "stable": True, "fresh": True, "consistent": True,
        }

    def test_observation_contract_types_authorization_and_ordering(self):
        nan_value = dict(_obs(step=1, wall_c=2.0), wall_c=float("nan"))
        self.assertEqual(self.api.post_observation(self.op_a, nan_value).status_code, 422)
        self.assertEqual(self.api.post_observation(self.op_a, dict(_obs(step=1, wall_c=2.0), synthetic=False)).status_code, 422)
        self.assertEqual(self.api.post_observation(self.op_a, dict(_obs(step=1, wall_c=2.0), step=True)).status_code, 422)
        self.assertEqual(self.api.post_observation(self.op_b, dict(_obs(step=1, wall_c=2.0), asset_id="branch-a")).status_code, 403)
        forged = ActorSession(subject="intruder", department="thermal", sectors=("A",))
        self.assertEqual(self.api.post_observation(forged, dict(_obs(step=1, wall_c=2.0), asset_id="branch-a")).status_code, 401)
        self.assertEqual(self.api.post_observation(self.op_a, dict(_obs(step=2, wall_c=2.0), asset_id="branch-a")).status_code, 201)
        self.assertEqual(self.api.post_observation(self.op_a, dict(_obs(step=1, wall_c=2.0), asset_id="branch-a")).status_code, 409)

    def test_review_requires_current_assignment_and_same_run_fresh_evidence(self):
        incident_id = self._ready_incident()
        other_run = dict(_obs(step=2, wall_c=2.0, run_id="other-run"), asset_id="branch-a")
        self.assertEqual(self.api.post_observation(self.op_a, other_run).status_code, 201)
        self.assertEqual(self.api.post_incident_review(self.op_a, incident_id, self._review("rev-1")).status_code, 422)

        self.api.post_observation(self.op_a, dict(_obs(step=3, wall_c=2.0), asset_id="branch-a"))
        self.assertEqual(self.api.post_incident_review(self.op_a, incident_id, self._review("rev-2", "2026-12-18T12:02:00Z")).status_code, 422)
        self.api.store.roster[("thermal", "A")] = "demo-thermal-B"
        self.assertEqual(self.api.post_incident_review(self.op_a, incident_id, self._review("rev-3")).status_code, 403)
        self.api.store.roster[("thermal", "A")] = "demo-thermal-A"
        self.assertEqual(self.api.post_incident_review(self.op_a, incident_id, self._review("rev-4")).body["state"], "READY_FOR_REVIEW")

    def test_simultaneous_review_commits_one_version(self):
        incident_id = self._ready_incident()
        self.api.post_observation(self.op_a, dict(_obs(step=2, wall_c=2.0), asset_id="branch-a"))
        barrier = threading.Barrier(2)
        statuses = []

        def submit(operation_id):
            barrier.wait()
            statuses.append(self.api.post_incident_review(self.op_a, incident_id, self._review(operation_id)).status_code)

        workers = [threading.Thread(target=submit, args=(f"rev-{n}",)) for n in range(2)]
        for worker in workers:
            worker.start()
        for worker in workers:
            worker.join()
        self.assertEqual(sorted(statuses), [200, 409])
        self.assertEqual(self.api.get_incident(self.op_a, incident_id).body["version"], 3)

    def test_simulation_inputs_roles_weather_and_failure_visibility(self):
        self.api.post_weather(self.duty, {"event_id": "storm-1", "action": "declare", "at": "2026-12-18T12:00:00Z"})
        self.assertEqual(self.api.post_simulation(self.op_a, {"idempotency_key": "op"}).status_code, 403)
        for payload in (
            {"idempotency_key": "bypass", "forecast_twin": False},
            {"idempotency_key": "steps", "target": "synthetic_regression", "steps": 26},
            {"idempotency_key": "nan", "hypothetical_params": {"hypothetical_ambient_c": float("nan")}},
            {"idempotency_key": "range", "hypothetical_params": {"hypothetical_suction_fraction": 2.0}},
        ):
            self.assertIn(self.api.post_simulation(self.duty, payload).status_code, (403, 422))
        with patch("backend.api.run_hansville_scenario", side_effect=ValueError("solver")):
            failed = self.api.post_simulation(self.duty, {"idempotency_key": "fails"})
        self.assertEqual(failed.status_code, 503)
        self.assertEqual(self.api.store.audit_log[-1]["event"], "SIMULATION_UNAVAILABLE")
        self.assertEqual(self.api.post_weather(self.duty, {"event_id": "storm-1", "action": "clear", "at": "2026-12-18T11:00:00Z"}).status_code, 422)

    def test_http_ignores_identity_headers_and_rejects_bad_json(self):
        with self.assertRaises(ValueError):
            create_http_server(self.api, host="0.0.0.0")
        server = create_http_server(self.api, port=0, session_resolver={"duty-token": self.duty}.get)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = f"http://127.0.0.1:{server.server_address[1]}"
        try:
            forged = Request(base + "/v1/facilities/hansville", headers={"X-Actor-Subject": "demo-duty"})
            with self.assertRaises(HTTPError) as denied:
                urlopen(forged, timeout=5)
            self.assertEqual(denied.exception.code, 401)
            bad = Request(base + "/v1/weather", data=b'{"at": NaN}', method="POST", headers={
                "Authorization": "Bearer duty-token", "Content-Type": "application/json"})
            with self.assertRaises(HTTPError) as invalid:
                urlopen(bad, timeout=5)
            self.assertEqual(invalid.exception.code, 422)
        finally:
            server.shutdown()
            server.server_close()
