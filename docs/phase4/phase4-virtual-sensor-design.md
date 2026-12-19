# Virtual sensors and controlled playback

**WinterGuard · Phase 4** &nbsp; / &nbsp; Backend candidate · local only · 19 December 2026

**SIMULATED only.** The player tests delivery, time and response logic. It is not a calibrated trajectory or a proxy for a live facility. Duty supervises the LAB instance. The registry is server-owned. See `backend/phase4/streams.py` and `tests/test_phase4_streams.py`.

## Path of a sample

1. `register` binds the channel to an active asset and its registered sector. It requires an explicit unit, basis, role, read interval, freshness, uncertainty, calibration window, operating bands or null, control points and diagnostic policy. The issuer is the publisher. One registration accepts 1–16 profiles, up to 64 virtual, 512 total and 32 per asset. Profiles cannot replace registrations. Use a new sensor ID for a changed profile.
2. `create` binds an ordered set of 1–16 independent sensors, user-defined scenario ID, profile digest, speed and 1–256 sample opportunities per channel. Up to 16 retained stream IDs. No overlapping running or paused streams on the same sensor. Counters, next due times, last values, active faults and restart cycle are independent per stream.
3. `start` makes the stream eligible. An authenticated `tick` or the explicitly started `Playback` calls the same service. Each due sensor has at most one new observation at server UTC seconds. A delayed tick does not backfill invented values. Drop consumes an opportunity but sends no row. There is no automatic clock fast-forward. The demonstration advances an injected UTC clock; test `test_finite_player_uses_utc_receipts_for_elapsed_time` uses elapsed real time.
4. `ingest_virtual` in `backend/phase4/service.py:206:211` calls the authenticated Phase 3 batch implementation, including `ingest` in `backend/phase3/ingestion.py`. The outer transaction includes per-principal key, roster, LAB check, post-call session validation, batch import receipt, monitoring, notifications, claims and audit. A failed commit publishes none of the frame. An invalid observation is retained as quarantined where representable, not silently made usable.
5. `measurements/{id}` joins the original row with the generation method, profile hash, scenario, speed, cycle, within-cycle sample index, applied fault and configured uncertainty. The raw adapter is `VIRTUAL`. `stream=live` means live processing, **not** REAL. Missing normalized values are UNAVAILABLE. Sensor ID, basis, UTC observation/ingestion times and calibration are on the row. Each indexed frame links its import job; a silence-only frame has `job=null`.

## Trajectory and lifecycle

Each profile starts at index zero and has 1–12 strictly increasing indexed points through index 1024. Interpolate linearly in the supplied display unit between adjacent points, then hold the last value. Hold each blower state until the next configured index, then switch to the new state; no fractional blower. All points normalize successfully before acceptance. Profiles provide purposeful variations, not random site claims. A single cycle cannot reach a point beyond its configured sample count.

Intervals are integral seconds from 1 through 3600. Speed factors 1, 2 or 4 must divide every interval. They shorten spacing, not timestamps or physical solver timesteps. A change applies on scheduling the next slot. Pauses and restarts do not mint early slots. A restart starts a new count cycle, clears faults and leaves prior history immutable. `FINISHED` and `STOPPED` can restart; `CANCELLED` is terminal. `expected_version` protects lifecycle controls; each new tick advances version. See `backend/phase4/streams.py:100:163`.

The optional scheduler is one finite cancellable thread per store, 1–300 iterations and 0.1–60 s per poll. It handles only the principal’s due streams. No auto-start on recovery. Explicit cancellation requests stop and waits at most five seconds for the thread. Inspect return value and outcomes; throttling or other non-201/non-409 responses stop that job. For unattended data age checks schedule authenticated `sweep` operations separately. No production scheduler is provided.

| Mode | Actual generated condition |
|---|---|
| `drop` | No measurement or sensor communication; diagnostics age prior evidence. |
| `missing` | Null value and MISSING source quality. |
| `stale` | Timestamp one second past the configured freshness age. Calibration or ordering may also fail. |
| `invalid` | Invalid unit enters canonical validation. |
| `implausible` | Caller must supply a value outside the channel domain. It is quarantined. |
| `stuck` | Repeat last transmitted numeric value; requires a prior sample. Diagnosis remains independently gated. |
| `jump`, `disagreement` | Impose an explicit value; a configured rule or justified peer comparison must detect it. |
| `clear` | Remove the override, not the diagnostic history. |
| Expiry | Configure a positive `calibration_s` up to 31,536,000 at registration. The validator observes the actual expiry boundary, not a toggled status. |

## Channel catalogue

Source: `backend/phase3/model.py` `CHANNELS`, execution 19. Thresholds and uncertainty use canonical units. Domain validity differs from a valid but unusual operating band. SCFM is not implicitly converted, condensate is not leachate, and a dry mole fraction alone cannot establish composition closure.

| Quantity | Canonical unit | Permitted units | Measurement basis | Domain |
|---|---|---|---|---|
| `flow` | m3/s | m3/s, m3/h | dry_actual | signed |
| `standard_flow` | SCFM | SCFM | standard_unconfirmed | signed |
| `blower_state` | binary | binary | running_feedback | binary |
| `gas_mass_flow` | kg/s | kg/s | wet_inlet | signed |
| `methane` | fraction | fraction, % | dry_mole | fraction |
| `carbon_dioxide` | fraction | fraction, % | dry_mole | fraction |
| `oxygen` | fraction | fraction, % | dry_mole | fraction |
| `pressure` | Pa | Pa, kPa, inH2O_4C | gauge_local | signed |
| `pressure_drop` | Pa | Pa, kPa | friction_drop | signed |
| `absolute_pressure` | Pa | Pa, kPa | absolute | positive |
| `atmosphere` | Pa | Pa, hPa, kPa | local_station | positive |
| `temperature` | K | K, degC, degF | gas | positive |
| `wall` | K | K, degC, degF | pipe_wall | positive |
| `pool_temperature` | K | K, degC, degF | liquid | positive |
| `weather` | K | K, degC, degF | air | positive |
| `soil` | K | K, degC, degF | burial_depth | positive |
| `level` | m | m, mm | condensate_invert | nonnegative |
| `volume` | m3 | m3, L, USgal | condensate | nonnegative |
| `liquid_mass` | kg | kg | condensate | nonnegative |
| `ice_mass` | kg | kg | retained_ice | nonnegative |
| `humidity` | fraction | fraction, % | relative_air | fraction |
| `gas_humidity` | fraction | fraction, % | relative_gas | fraction |
| `wind` | m/s | m/s, km/h | speed | nonnegative |

The laboratory script `backend/phase4/demo.py:40:64` uses 16 channels on a branch and the blower. Its nominal limits and uncertainty values are synthetic test configuration only, including the illustrative common uncertainty input. A repeated profile under the same clock reproduces sample values and event keys, not new run UUIDs or session IDs.

---

[Run the local demonstration](phase4-demo-runbook.md). Historical execution records are local only.
