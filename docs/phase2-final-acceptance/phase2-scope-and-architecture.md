# Phase 2 scope and architecture

WinterGuard is a software-only demonstration for landfill-gas operators, duty supervisors and engineering reviewers. It connects synthetic monitoring, missing-signal incidents, a declared extreme-weather forecast gate and a human inspection workflow. It does not actuate equipment, operate a physical facility or prove safety. The implemented HTTP path ingests the synthetic v1 contract; do not mistake the broader roadmap for implemented real-time site monitoring or a notification provider.

| Boundary | Implementation | What to inspect |
|---|---|---|
| Data and provenance | `physics/data/provenance.py`, `physics/network/partial.py:671–720`, `physics/network/partial.py:931–1242` | Separate fixture from partial site; evidence must be usable for the requested calculation. |
| Hydraulic and thermal kernels | `physics/gas/hydraulics.py:636`, `physics/thermal/model.py:475` | Boundary pressures, flows, heat losses, validity checks and unsupported results. |
| Phase transfer | `physics/condensate/model.py`, `physics/condensate/film.py:51`, `physics/freezing/model.py` | Moving vs retained water, heat exchange, drainage, phase and geometry. |
| Coupled step | `physics/network/coupled.py:142–169`, `physics/network/coupled.py:665–1099` | Iterate candidates from the previous state, apply conservation gates and withhold failed states. |
| Scenarios and risk | `simulation/engine.py:136`, `simulation/engine.py:372–493`, `simulation/risk.py:158–313` | Component-only sensitivities versus paired synthetic trajectories, observable data, evidence gaps and hypothetical choices. |
| Application service | `backend/api.py:188–647`, `backend/contract.py` | Operator intent and incident version checks, explicit weather gate, simulation publication and reports. |
| Storage and identity | `backend/store.py:109–423` | Trusted synthetic roster, in-memory sessions, audit, replay indexes, outbox and application lock. |
| Local transport | `backend/api.py:657–821`, `backend/limits.py:27–94` | Loopback routing, strict POST envelope, time-bounded close policy. |

The backend calls simulation and physics, not the reverse. No solver code was moved into a client, test tool or HTTP handler. In normal mode missing observations may open incidents and queue local notifications without running a forecast. Duty declares or clears an episode. New forecasts require active weather; the computation runs outside the store lock, then rechecks permissions and episode before publication. Monitoring records remain distinct from model flags.

A currently authorized human owner must acknowledge, supply a reference and meet the review predicates. Reassignment resets review readiness. New observations invalidate earlier readiness for that stream. The service stops at `READY_FOR_REVIEW`; no HTTP operation closes an incident. The simulated facility, qualitative risk outputs and intervention comparisons are not site-calibrated advice.

Verify with `release-demo`, `release-engineering`, `release-project-check` in `docs/phase2-final-acceptance/evidence/run.json` and compare the preserved contract `contracts/README.md` to the implementation, not just the proposed roadmap.
