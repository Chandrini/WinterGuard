# Sensor diagnostics and monitoring decisions

**WinterGuard · Phase 4** &nbsp; / &nbsp; Backend candidate · local only · 19 December 2026

**A healthy signal can describe an abnormal asset.** The LAB branch simultaneously reported a plausible low flow, a plausible cold wall and an operational WATCH. After three lost flow reports, a FAILED signal meant a communication timeout, not proof of a broken instrument. A plausible but biased signal might not be detected remotely.

[Reproduce the LAB diagnostic sequence](phase4-demo-runbook.md)

Source: command 38 in `docs/phase4/evidence/run.json`, `telemetry` and `events`. This is a fixed-clock SIMULATED exercise (18 December 2026), not a field trend. Lines connect recorded samples only. The gap is intentionally blank. The service kept the previous flow for freshness at 12:03; that value was not a new report. The pair with methane was already out of synchronization.

| UTC | Frame rows | Dry flow (m³/s, actual) | Wall (K) | Signal status | Reason |
|---|---|---|---|---|---|
| 12:00 | 16 | 0.02 | 276.0 | HEALTHY | FRESH_VALID_SIGNAL |
| 12:01 | 16 | 0.019 | 274.0 | HEALTHY | FRESH_VALID_SIGNAL |
| 12:02 | 16 | 0.005 | 270.0 | HEALTHY | FRESH_VALID_SIGNAL |
| 12:03 | 15 | — | 276.0 | HEALTHY | FRESH_VALID_SIGNAL |
| 12:04 | 15 | — | 276.0 | STALE | OBSERVATION_TOO_OLD |
| 12:05 | 15 | — | 276.0 | FAILED | OBSERVATION_TOO_OLD, COMMUNICATION_TIMEOUT |
| 12:06 | 16 | 0.021 | 276.0 | SUSPECT | RECOVERY_HOLD |
| 12:07 | 16 | 0.021 | 276.0 | SUSPECT | RECOVERY_HOLD |
| 12:08 | 16 | 0.021 | 276.0 | HEALTHY | RECOVERY_VERIFIED |

## Rules and decision boundaries

`backend/phase4/diagnostics.py:12:121` defines the immutable policy and local channel tests; `backend/phase4/diagnostics.py:124:233` computes peer classifications, recovery and history. Current GET ages signal evidence without writing new rows. A live intake, player tick for an affected asset or explicit duty `sweep` persists transitions. Outages with no traffic need sweeps to publish alerts. Every diagnostic includes sensor, asset, status, reasons, assessment time, evidence IDs, last usable measurement ID and time, last known contact, uncertainty statement, policy and provenance. Last valid means the most recent canonically usable record, **not** a guarantee that no diagnostic hold exists. A null contact or ID is not replaced with the assessment time.

| State | Examples of supporting evidence | Consequence |
|---|---|---|
| HEALTHY | Fresh usable input, calibration in range, no applicable hold | Eligible for further basis, synchronization and risk checks. |
| SUSPECT | Rejected input, rapid change, physical domain error, out-of-order arrival, flat pattern, disagreement, or recovery hold | Withhold as decision input; flag uncertainty, not physical damage. |
| STALE | Age exceeds registration freshness, or a stale report | Do not substitute the previous value for a new sample. |
| FAILED | Explicit device-offline quality or elapsed configured contact timeout | Loss of observability. Check power, transport, gateway and instrument. |
| UNAVAILABLE | Missing value without valid substitute or invalid calibration | Refuse dependent calculations. |
| UNKNOWN | No observation; unaligned peers or insufficient peer uncertainty metadata | Do not classify the hardware. A timed running stream with no first contact has a separate timeout test. |

- The player cannot set status. Canonical domain failures are distinct from an unusual but valid measurement. `WATCH` belongs to Phase 3 operational bands, not a seventh diagnostic state. The service never uses the fault name to make the diagnosis.
- Duplicate events have their own journal entry but create no replacement observations or extra recovery counts. New arrival flags are retained. A later received valid replacement can supersede a bad clock without the quarantined future date blocking the sensor indefinitely. Incoming revisions keep their audit trail.
- Stuck detection is **off by default**. A policy must expect variation and provide positive canonical resolution, a minimum of 4–32 valid readings, and a positive window. Within a contiguous suffix without freshness gaps, the observed span must reach the window and value range must be no greater than resolution. History records the window endpoints, count, span, range and resolution. Rate screening is separately opt-in through `jump_per_s` in canonical units per second. Do not configure these from the demonstration for real instruments.
- Redundant pairs require the same facility, asset, quantity, canonical basis, unit and declared measurement role. Distinct roles need separate monitoring assets; registration rejects unlike roles on one same-kind asset. Only usable calibrated peers are compared. The local test is interval overlap using stated absolute uncertainty, not a normal distribution. Both sides receive disagreement; there is no automatic blame. Unaligned peers or missing uncertainty produce UNKNOWN.
- Following loss, health needs a configured number of distinct fresh samples and elapsed stable interval; stale/invalid observations restart the hold. A long gap between good arrivals is detected even without an intervening sweep. A multirow batch contributes at most its newest eligible timestamp per sensor. Signal recovery does not close a case. The demonstration uses freshness 90 s, communication timeout 150 s and three samples spanning 120 s. The generic fallback timeout is twice the configured freshness. Policies are declarations, not field certifications.

## From evidence to risk

`backend/phase3/monitoring.py:26:135` excludes missing, quarantined, stale, expired or held inputs before quantities are derived. Only synchronized dry actual volumetric flow and dry methane fraction yield a dry actual methane delivery proxy; standard flow with unknown reference conditions is not substituted. Pressure references and gas sums are independently checked. No virtual fraction is relabelled REAL. A decrease does not prove ice: alternatives include liquid accumulation, freezing, blower or pump loss, high liquid level, deformation, obstruction, air intrusion and instrumentation. The explicit LAB triggers at 12:02 were `flow` and `wall`.

Verification: `tests/test_phase4_diagnostics.py`, `tests/test_phase4_streams.py`, `tests/test_phase4_workers.py`. Commands 26–29 establish regression behavior, not detection sensitivity against field failures. The time series and diagnostic labels are available in machine-readable form in command 38.

---

[Run the local demonstration](phase4-demo-runbook.md). Historical execution records are local only.
