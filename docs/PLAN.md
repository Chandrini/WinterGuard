# Seven phases, four owners

The phase order below controls integration. Each owner can prepare their own module against an agreed input before upstream work arrives. Two reviewers are needed for every PR, so rotate one reviewer from each other pair while the author prepares the next test.

| Member | Suggested client | Ownership | First independent deliverable |
|---|---|---|---|
| 1 | Codex | physics/network, graph and network checks | Versioned facility with stable IDs, connectivity and pressure reference. Include a control branch. |
| 2 | Claude Code | physics/thermal, simulation and mass/energy validation | Isolated cooling and water-balance tests with specified flow boundary, heater energy and ambient history. |
| 3 | Codex | backend, infra, integration and controlled deployment | Receive reference JSON locally, reject malformed data, deduplicate, resolve synthetic owner, store and log the alert. |
| 4 | Claude Code | web, docs, scenario controls and operator acceptance | Read the same JSON locally, show measurement units, degraded data and a disabled close button. Supply UI tests. |

Switch clients according to actual subscriptions. Never give a coding agent release authority. Keep module tests beside the modules or in separate tests subdirectories. Extend CI as tests arrive.

## What must pass before the next integrated phase

| Phase | Driver | Inputs and outputs | Test that gates integration |
|---|---|---|---|
| 1 Facility | 1 with 2 | Survey or declared synthetic topology, geometric profiles, separate liquid routes, properties, sensor mapping, sector ownership | Reject orphan links, duplicate IDs and impossible dimensions. Assert separate gauge and absolute references. Surface unsupported parameters. |
| 2 Gas | 1 | Well supply and blower boundaries, geometry, valve states and restriction → edge mass flow, nodal pressure, solver residuals | Mass conservation, signed loss, fixed-boundary reference case and disconnected component handled without fake solutions. |
| 3 Thermal | 2 | Flow, weather and initial soil, wall and gas temperatures → temperatures and heat transfer | Check steady equilibrium, analytical single-node transient and timestep refinement. Show above and below ground separately. |
| 4 Condensation and drainage | 2 with 1 | Vapour, wall state, liquid route and measured pump response → water inventory and discharge | Closed water balance, no impossible negative inventory, reported ON with no drainage and no double-counted latent heat. |
| 5 Freezing and restriction | 1 and 2 | Enthalpy, pool geometry, material data → ice state and justified hydraulic change returned to phase 2 | Energy balance, phase-change benchmark, timestep convergence and unsupported blockage forecast withheld. No arbitrary ice percentage rule. |
| 6 Four features | 1 cascade, 2 estimation, 3 advisory replanning and review API, 4 operator flow | Accepted observation, incident and extreme event → ranked hypothetical options, sector notification and verification evidence | See cases below. No ambient data or AI can sign off. Server rejects forged closure even when UI is circumvented. |
| 7 Dashboard and validation | 4 with all | Replace fixtures with actual local outputs. Then verify the same replay on AWS. | Trace one event from input to operator review, compare intact and faulted runs with same forcing and prove startup, failure and rollback behaviour. |

### Ownership of the coupled step

Member 1 owns the timestep coordinator. Member 2 supplies pure routines that take the last accepted state and candidate fluxes. For each interval, copy the previous state. Solve gas, then thermal exchange, then condensation and drainage, then freezing. Feed changed resistance and latent heat back into the candidate calculation. Recompute from the same previous state until agreed residuals converge. Commit exactly once per accepted interval. Never count a pump cycle or energy debit on every numerical iteration. If convergence fails, report unavailable and retain monitoring. Document any deliberate lagged approximation and verify it under refinement.

Member 2 owns a deterministic scenario feeder. Only the extreme-weather workflow runs future branches of the twin. Member 3 owns a single backend writer of accepted incident versions. Member 4 renders server state and sends user intent. No duplicate physics in UI. No physical device actuation.

### Schedule for 17–20 December, IST

- **17 evening** — First hour to assign owners, agree DTOs and put protections in place. Next two hours for phase 1 and one fixture through the local backend to the browser. Check in at the end. Record what is mocked.
- **18** — Integrate phase 2 then 3, 4 and 5 in that order. While that happens, build offline AWS adapters, API authorization, alert outbox, UI and failure tests. Use explicit boundary fixtures. If the gas and thermal interface is unstable by midday, reduce the site to one shared header and a comparison branch. Defer visuals and optional cloud services before cutting validation.
- **19** — Morning to integrate 6 and 7 locally. After all local gates, deploy an approved revision to AWS staging and test actual permissions, MQTT, alert and review. Rehearse recovery and record the working version. Keep an offline replay.
- **20** — Fix only blocking issues through PRs. Promote a tested release, run smoke tests, record the final demo and verify submission links while signed out. Target 8 PM IST for completion, leaving a buffer. If a required check fails, show the last tested build and state limitations.

### End-to-end acceptance cases

1. Ordinary anomaly reaches the correct sector with no forecast twin. Missing roster goes to duty lead. Duplicate event has no duplicate side effects.
2. Declared extreme episode starts one forecast. Repeated telemetry updates it. Clearing weather stops new projections but preserves the incident.
3. Simulated pump failure changes the forecast and the proposed alternative. Check effect and energy once. Retry limits cannot close an incident.
4. Missing sensor is explicitly uncertain. Ambiguous data cannot authorize heat or recovery.
5. Compare intact and disrupted networks at identical forcing. Preserve unaffected controls and record if the mathematical result differs from expectation.
6. Restored bulk flow with conflicting signals remains open. Verified evidence and a permitted human are both required. Test wrong sector, expired user, replay, stale approval and simultaneous verification.
7. Cloud outage, missed alert and solver failure stay visible. Do not silently swap synthetic responses into a live display.
