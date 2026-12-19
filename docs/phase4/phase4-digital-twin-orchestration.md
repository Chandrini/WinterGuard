# Digital twin and simulation orchestration

**WinterGuard · Phase 4** &nbsp; / &nbsp; Backend candidate · local only · 19 December 2026

## What the digital twin reconstructs

`capture` and `checkpoint` in `backend/phase4/twin.py:16:69` select current revisions known by the requested UTC second. Both observation and ingestion times matter. Future-clock quarantine is not a usable future sample. A later correction cannot retroactively alter an already saved snapshot. Virtual sensors are omitted before registration. The fixed composition-root registry and parameter sets are not a historical survey change log. Distinct captures within one UTC second can differ if additional receipts arrive.

The frozen reference includes graph and operating context, asset records, registered sensors and calibration, latest observations, virtual origins, diagnostic holds, assessed quantities, parameter versions, configuration identity and snapshot digest. `GET topology` supplies the complete registry graph and its gaps; snapshots retain the inspection plus asset context, not a second copy of every edge. The sector view omits the facility registry and topology export. `GET twin/network` is a capability view, **not** a declaration of site solvability. One capture accepts up to 128 target assets and 128 sensors. Use a component view for larger inventories. Snapshots are capped at 512 KiB serialized and 128 retained.

## Execution decisions

| Target | Required and used | Declined or explicitly separate |
|---|---|---|
| Component, e.g. `branch-a` | `wall`, `liquid_mass`, `ice_mass`, `pool_temperature`, valid and synchronized; same facility/asset/version; pool conductance, retained capacity and temperature envelope; named optional forcing | No level-to-mass guess, pure ice startup, unknown geometry, invalid phases, stale inputs, leachate substitution, network solve or blockage clock. |
| Exact `synthetic-regression-v1` fixture | LAB, graph equality and facility identity. `phase2-ENG01-05` preset, node-local station pressures when registered. The demonstration uses blower 101280 Pa at the 12:02 issue time. The input ID, full row, profile link and fixture hash remain inspectable. | No reconstruction of unobserved boundary conditions from arbitrary virtual channels. The Phase 2 fixture retains its own gas mix, flow sources, thermal forcing and initial geometry. A registered station with no eligible reading prevents this trial. |
| Hansville and general field networks | Inspect inventory or validated component evidence only. | No survey-specific full-network solver binding. The Hansville inventory is not connectivity. Returning `UNAVAILABLE` here is intentional. |

The generic Phase 3 graph inspection reports INCOMPLETE even for the demonstration graph; it lacks field-grade engineering metadata. The explicit separate `SEPARATE_REGRESSION_NETWORK` path uses the existing fully defined synthetic engine fixture, not a generic-graph bypass for FIELD. Its initial gas mix is specified as SIMULATED and independent of the branch's dry gas analyzers. The displayed virtual gas, weather and blower channel readings are monitoring inputs, not arbitrary solver overrides. This distinction is necessary to avoid false assimilation claims. See `backend/phase3/topology.py`, `physics/network/facility.synthetic.json` and `backend/phase4/twin.py:97:145`.

## Solver provenance

- `backend/phase3/forecast.py:35:158` invokes `solve_pool_enthalpy_implicit` from `physics/thermal/model.py`. A component run supports `baseline`, `cold`, `thaw` or `sensor_loss` with 1–40 steps. Outputs are repeated same-initial-condition integrations to successive horizons; no interpolation. `sensor_loss` explicitly removes the wall input.
- `backend/phase3/forecast.py:161:184` forwards the optional station map to `simulation/engine.py:399:544`. The coupled step is `physics/network/coupled.py:142:1170`. Gas properties, pressure loss, pipe and soil, radiation, condensate, mobile films, pools and freezing are retained. 1–10 network steps; both engines accept 30, 60 and 120 seconds. Only a full accepted baseline and disrupted series is published as simulated. S5 redacts the missing trial wall output in the trace as well as in the decision surface.
- `_trace` in `backend/phase4/twin.py:72:94` exposes step time, wall and outlet temperatures, absolute nodal pressures, edge mass flows, condensation, retained liquid and ice, flow area, drain inventory, cumulative energy loss, iteration counts, convergence, gas/water/energy residuals and their actual limits. Embedded baseline and trial observations preserve gauge and atmospheric conventions. These are engineering outputs, never observations fed back into the live ledger.
- `simulation/risk.py:284:394` assesses the four scenario tiers and ranks inherited qualitative hypothetical options. Real-time measured conditions still use the Phase 3 assessment. `cases/{case}/analyses` joins a completed component to **shared observation IDs** in the original incident evidence; it does not match by time, scenario, or sector alone. This is decision context only, not inspection evidence.

| Case | Inherited trial | Synthetic tier | Solver | Hansville diagnostic tier only |
|---|---|---|---|---|
| S0 | Intact synthetic forcing | nominal | ACCEPTED | nominal |
| S1 | Stopped gravity drainage and saturated gas | watch | ACCEPTED | watch |
| S2 | 250 K ambient and 12 m/s wind | watch | ACCEPTED | watch |
| S3 | 15 kg retained water at the freezing point, closed drainage and cold air | intervention | ACCEPTED | uncertain |
| S4 | Production retained; extraction lost; passive atmospheric outlet | intervention | ACCEPTED | intervention |
| S5 | Wall channel masked, no fabricated replacement | uncertain | ACCEPTED | uncertain |

Command 36 runs the historic Phase 2 comparison with its own atmosphere. Its S4 `well-a` gauge pressure is **2.693487103 Pa**, positive relative to local atmosphere. This is a hypothetical passive vent, not a closed-pipe pressure prediction. Hansville tiers refer to inherited limited screening or sensitivities, never a facility assessment. No threshold or equation changed.

## Run ownership and publication

```mermaid
stateDiagram-v2
  [*] --> PREPARED: authorized weather and snapshot
  PREPARED --> RUNNING: fresh evidence and capacity
  PREPARED --> CANCELLED: explicit cancel
  RUNNING --> COMPLETED: checked result and publication audit
  RUNNING --> UNAVAILABLE: no binding or rejected evidence / solver step
  RUNNING --> FAILED: internal calculation or authority change
  RUNNING --> INTERRUPTED: restart after claim
  RUNNING --> CANCELLED: suppress uncommitted output
```

Creation, claim and publication are separate audited transitions. Duty must declare the active episode. Start checks the exact inputs, freshness and holds for a new trial and revalidates session and weather before result publication. Work executes synchronously on the request worker outside the store writer lock; another client can read RUNNING or cancel. Cancellation does not interrupt a solver inside a step, but prevents a later result from publishing. The start response is the immutable RUNNING receipt. Read the run for final state, including when a response was lost. No implicit retry. If the result write fails after the claim, the job may still read RUNNING; the claim remains evidence and restart records INTERRUPTED. Verify storage health before retrying.

`replay` prepares a new run with an immutable original snapshot and configuration under the original active episode. It never substitutes current readings; it is not a fresh decision. Closed episodes cannot be reopened; for a new episode create a new trial with fresh evidence. Replay assumes the same code/fixture version. `compare` requires both completed, the same snapshot and equal elapsed horizon. The reported change in retained ice is trial minus reference, **not** a percentage risk estimate. Run counts are capped at 128.

## Interventions and adverse results

For the 180 s component `cold` trial, the starting evidence contained liquid 2 kg, ice 0 kg, pool 274 K and wall 270 K. LAB `p1` imposes 253 K wall, constant 25 W/K conductance and 10 kg capacity. Without withdrawal: **0.250186228 kg** final ice. Removing 1 kg with its modeled enthalpy first: **0.260834132 kg**. The smaller remaining warm water mass has less sensible heat. This hypothetical intervention produced **more** ice under the imposed boundary, not less. No benefit, safe actuation, or recommendation is inferred. See the signed proxy and removed enthalpy in commands 32 and 33. The network S3 comparison instead added **0.246843357 kg** over its S0 reference. Those two physical questions have different inputs.

The interventions endpoint supplies the baseline, input links, changed inventory/enthalpy, quantitative comparison and residuals when supported. Network advice, inspection and maintenance with no intervention-specific solve return unavailable effect, not a zero effect. `approval=NOT_GRANTED` is invariant. See `backend/phase4/twin.py:218:304` and `tests/test_phase4_twin.py`.

---

[Run the local demonstration](phase4-demo-runbook.md). Historical execution records are local only.
