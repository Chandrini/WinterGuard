"""Runnable local end-to-end demonstration: python -m backend.demo"""
from datetime import datetime, timezone

from .api import BackendAPI
from .store import LocalStore

# Fixed synthetic demo clock so the scripted synthetic timestamps are never "future".
SYNTHETIC_DEMO_NOW = datetime(2026, 12, 18, 12, 30, tzinfo=timezone.utc)


def run_end_to_end_demo() -> dict:
    """Execute the complete WinterGuard Phase 2 local workflow without cloud or hardware calls."""
    api = BackendAPI(LocalStore(clock=lambda: SYNTHETIC_DEMO_NOW))
    # Server-side session issuance stands in for a deployment identity provider.
    _, duty = api.store.sessions.issue("demo-duty")
    _, op_a = api.store.sessions.issue("demo-thermal-A")

    # 1. Inspect Hansville partial facility & capability gate
    hansville_resp = api.get_hansville_facility(duty)

    # 2. Ingest missing observation in ordinary monitoring mode (twin OFF) -> opens incident
    obs_missing = {
        "version": 1,
        "synthetic": True,
        "run_id": "phase2-demo-1",
        "variant": "candidate",
        "asset_id": "branch-a",
        "step": 1,
        "observed_at": "2026-12-18T12:00:00Z",
        "wall_c": None,
        "pressure_gauge_pa": -300,
        "dry_flow_actual_m3h": 60,
        "methane_dry_fraction": 0.45,
        "pool_depth_m": 0.02,
        "missing": ["wall_c"],
    }
    ingest_resp = api.post_observation(op_a, obs_missing)
    inc_id = ingest_resp.body["opened_incidents"][0]
    api.post_incident_ack(op_a, inc_id, {"expected_version": 1, "operation_id": "op-ack-1"})

    # 3. Declare extreme weather episode -> run Hansville & synthetic scenarios + risk comparison
    api.post_weather(duty, {"event_id": "winter-episode-1", "action": "declare", "at": "2026-12-18T12:05:00Z"})
    sim_hansville = api.post_simulation(
        duty,
        {
            "idempotency_key": "sim-hansville-s2",
            "target": "hansville",
            "scenario_id": "scenario_2_extreme_cold",
            "hypothetical_params": {"hypothetical_ambient_c": -12.0},
        },
    )
    sim_syn = api.post_simulation(
        duty,
        {
            "idempotency_key": "sim-syn-s3",
            "target": "synthetic_regression",
            "scenario_id": "scenario_3_ice_restriction",
            "steps": 2,
        },
    )
    report_hansville = api.get_report(duty, sim_hansville.body["run_id"])
    api.post_weather(duty, {"event_id": "winter-episode-1", "action": "clear", "at": "2026-12-18T12:15:00Z"})

    # 4. Ingest fresh complete observation and mark READY_FOR_REVIEW (human sign-off pending)
    obs_restored = dict(obs_missing, step=2, observed_at="2026-12-18T12:20:00Z", wall_c=2.5, missing=[])
    api.post_observation(op_a, obs_restored)
    review_resp = api.post_incident_review(
        op_a,
        inc_id,
        {
            "expected_version": 2,
            "operation_id": "op-rev-1",
            "disposition": "READY_FOR_REVIEW",
            "inspection_ref": "insp-phase2-demo-1",
            "at": "2026-12-18T12:21:00Z",
            "safe": True,
            "stable": True,
            "fresh": True,
            "consistent": True,
        },
    )

    return {
        "hansville_status": hansville_resp.status_code,
        "hansville_capabilities": hansville_resp.body["capabilities"],
        "incident_state": review_resp.body["state"],
        "hansville_run_id": sim_hansville.body["run_id"],
        "synthetic_run_id": sim_syn.body["run_id"],
        "hansville_report": report_hansville.body,
        "outbox_count": len(api.store.outbox),
        "synthetic_risk": sim_syn.body["risk_assessment"]["outcome"],
        "audit_chain_intact": api.store.verify_audit_chain()[0],
    }


if __name__ == "__main__":
    summary = run_end_to_end_demo()
    print("WinterGuard Phase 2 Demo | Hansville:", summary["hansville_status"], "| Incident:", summary["incident_state"])
    print("Available:", summary["hansville_capabilities"]["AVAILABLE"])
    print("Conditional:", len(summary["hansville_capabilities"]["CONDITIONALLY_COMPUTABLE"]), "| Unavailable:", len(summary["hansville_capabilities"]["UNAVAILABLE"]))
    print("Synthetic S3 risk:", summary["synthetic_risk"], "| Audit chain intact:", summary["audit_chain_intact"])
