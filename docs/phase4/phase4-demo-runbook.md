# Reproduce the winter incident · offline runbook

**WinterGuard · Phase 4** &nbsp; / &nbsp; Backend candidate · local only · 19 December 2026

**Purpose:** reproduce the local SIMULATED winter incident, including an actual HTTP client, a finite SSE response and an SQLite reopen. No cloud account, credentials, sensor, third-party package or frontend is required. Use the cumulative Backend-phase-2 branch, not its earlier base commit.

## 1. Start in the repository root

Use CPython 3.12.6 with SQLite, access to the IANA time-zone database, writable temporary storage in the checkout and permission to bind loopback. The demo leaves no listener running. For interactive use, see the [frontend handoff](../frontend-handoff.md).

```powershell
$env:PYTHONDONTWRITEBYTECODE = '1'
$env:PYTHONUTF8 = '1'
python --version
```

## 2. Run the complete exercise

```powershell
python -m backend.phase4.demo
$LASTEXITCODE
```

Expected: a JSON report and exit 0. The programme in `backend/phase4/demo.py` opens an ephemeral loopback HTTP server, issues separate scoped test sessions in process, checks the received response lengths, exercises the ordinary endpoints, shuts down, reopens the same local database and reports continuity. The temporary directory is released after closing it. Session tokens are not part of the output. Do not interpret this as a persistent deployed service. The injected UTC fixture clock is 18 December 2026, not the host wall clock. A second run uses an independent database.

| Fixture time UTC | What should happen | Check in the result |
|---|---|---|
| 12:00–12:01 | Load the synthetic graph, register 16 LAB channels, create/start playback, ingest two frames. Duty explicitly declares winter. | `facility=synthetic-regression-v1`, `initial=NOMINAL`. |
| 12:02 | The cold wall and low flow are usable readings outside the LAB bands. Monitoring opens one case. S0 and S3 share a frozen input; a separate cold-pool trial uses the observed component state. | `risk=WATCH`; `network_risk=intervention`; check `series`, `simulation_steps`, `station_inputs`, `case_analyses` and adverse `interventions`. The four shared IDs link context, not proof of ice. `approval=NOT_GRANTED`. |
| 12:02 | Current case owner acknowledges. Duty assigns a separate worker. Worker accepts, begins and submits incomplete evidence. | `worker_timeline`, `case_history` and first `INSPECTION_SUBMITTED`. |
| 12:03–12:05 | The flow publisher goes silent for three slots. The other channels continue. A prior still-fresh reading is not a new sample. Communication timeout is not proof of broken hardware. Owner requests a second visit. | Initial `diagnosis` entries STALE and FAILED; no fabricated zero, no resolution. |
| 12:06–12:08 | Flow resumes. The diagnostic hold remains for two readings. Three distinct fresh reports span 120 s. Current recovery must separately pass the multi-signal case policy. | Last three `diagnosis` entries SUSPECT, SUSPECT, HEALTHY. |
| After 12:08 sample | Resubmit evidence; owner reviews and approves a valid inspection. Propose resolution. Only the separate owner confirmation closes the test case. Stop stream; clear episode. | `task=COMPLETED`, `review=READY_FOR_REVIEW`, `incident=CLOSED`. A scripted owner sends `HUMAN_CONFIRM_CLOSURE`; no real human has signed off. |
| Readback | Page all events and business audit, compare received feed to the first page, reopen database. | `http_exchanges=66`, `events=231`, `audit_events=69`, `sse_received=25`. Under `reopened`: 141 observations, 3 runs, 1 task, 2 submissions, 1 closed case. `same_events`, `same_audit_tail` and both audit checks must be true. |

Do not compare new UUIDs, random case references or the resulting hash tails to a different execution. Compare linked records and the numerical results. Commands 32–33 compared the listed domain values between fresh executions. The standalone test `test_full_synthetic_HTTP_incident_and_restart` in `tests/test_phase4_events.py` also asserts the chronology and persistence outcomes.

## 3. Reproduce the checks

```powershell
python -m unittest discover -s tests -p 'test_phase4*.py' -v
python tools/check.py
python -m unittest discover -s tests -v
python -m backend.demo
python -m backend.phase3.demo
```

Inspect each exit code immediately, not only the last. Expected 71 new and 356 total per full runner. The two earlier demonstrations deliberately end at READY_FOR_REVIEW. A nonzero result, changed scope, absent event, audit inconsistency, unexpected automatic action or numerical rejection must be investigated, not retried away. Preserve the original output. The optional player, scoped endpoint contracts, timing controls, review preconditions and recovery policy are documented in `docs/phase4/phase4-virtual-sensor-design.md`, `docs/phase4/phase4-api-contracts.md`, `docs/phase4/phase4-worker-workflow.md` and `docs/phase4/phase4-persistence-and-reliability.md`.

## 4. Stop safely

Normal exit releases the temporary LAB resources. For a separate file-backed integration, stop the bounded player, stop accepting requests, wait for workers, close the writer and keep the verified backup. Reissue authorized sessions on restart. Do not resume a job implicitly, delete evidence to free space or use a previous backend to write the new checkpoint. No machine action or real operating approval is part of this procedure.
