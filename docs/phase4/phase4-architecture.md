# Architecture and operating boundaries

**WinterGuard · Phase 4** &nbsp; / &nbsp; Backend candidate · local only · 19 December 2026

**Use normal monitoring even when a simulation is unavailable.** Incoming measurements can trigger a case without a forecast. A hypothetical run cannot create, clear, or close that case. The only command destination is the local backend. There is no actuator, control queue, or automatic approval path.

```mermaid
flowchart LR
  physical[Authorized provider or archive] --> adapters[REST / CSV / broker adapter]
  sim[LAB profiles and faults] --> player[Bounded player]
  adapters --> api[Phase4API on Phase3API]
  player --> api
  api --> identity[Local session and scope checks]
  identity --> ingest[Phase 3 canonical ingestion]
  ingest --> diag[Diagnostics and quality holds]
  diag --> assessment[Asset and sector assessment]
  assessment --> cases[Alert, incident and outbox]
  cases --> field[Assigned worker]
  field --> owner[Human case owner]
  owner --> review[Hold verification and explicit decision]
  ingest --> store[(SQLite unit of work)]
  diag --> store
  cases --> store
  review --> store
  store --> twin[Time-aware snapshot]
  duty[Extreme weather declaration] --> gate{Active and authorized?}
  twin --> gate
  gate --> engines[Phase 2 component or coupled engine]
  engines --> results[Run, residuals, uncertainty]
  results --> store
  store --> journal[Event journal and separate audit]
  journal --> client[Scoped JSON replay or SSE client]
```

## Where to inspect

| Service | Definition and dependency |
|---|---|
| HTTP and identity | `backend/api.py` retains the AV-01 lifecycle, authenticates an issued local session and delegates extensions to `backend/phase4/service.py:20:105`. |
| Persistence | `backend/phase4/storage.py:60:253` specializes DevelopmentStore in `backend/phase3/ingestion.py`; session authority and the audit implementation are in `backend/store.py`. |
| Input | `backend/phase4/streams.py:24:232` calls the existing publisher, unit, timestamp and ingestion checks through `backend/phase3/service.py:196:285`. |
| Decision inputs | `backend/phase4/diagnostics.py:55:233` supplies quality holds to `backend/phase3/monitoring.py:26:183`. Cases still use `backend/phase3/incidents.py`. |
| Reconstruction | `backend/phase4/twin.py:22:69` joins immutable observations, the applicable registry, calibration, topology, operating assessments and parameter versions. |
| Simulation | `backend/phase4/twin.py:72:304` calls `backend/phase3/forecast.py:35:184` and `simulation/engine.py:399:544`; no substitute physics. |
| Review | `backend/phase4/work.py:13:189` records bounded evidence, checks assignment and calls the original inspection decision. Closure stays a distinct authorized case action. |
| Delivery | `backend/phase4/events.py:19:106` journals committed changes; finite SSE and JSON readers use the same filter. The journal is not a message broker or a substitute for the audit chain. |

## Isolation between modes

One store and database bind one facility, its sectors, members, graph and policy. `LAB` requires a SIMULATED graph; no REAL sensor registration is permitted. Virtual inputs carry SIMULATED through calibration, measurements, run snapshots and review. `FIELD` requires a trusted inventory and REAL registered channels; no virtual publication. `ARCHIVE` is the read boundary for documented Hansville source evidence, not a supply of live readings. Classification comes from registration, not a client flag. An untrusted publisher’s assertion alone is not proof of a real instrument. No live source was attached.

Provider history is separate from `live`. Measured values, normalized values, their provenance and any missing flags remain distinct. A scenario result is SIMULATED even when supplied real evidence. Observed risk, hypothetical risk and inspection statements do not share a status field. The v1 fixture paths remain separate from the v2 observation and case ledgers. Weather, local identity and audit are shared within this single service.

## Transactional data flow

```mermaid
sequenceDiagram
  participant Client
  participant API
  participant DB as Local unit of work
  participant Engine
  participant Feed
  Client->>API: authenticated operation, version and operation ID
  API->>DB: validate, ingest, assess, store case / history / receipts
  DB->>DB: verify audit append and commit SQLite checkpoint
  DB-->>Feed: wake readers after commit
  API-->>Client: receipt, not an acknowledgement by the client
  Client->>API: start prepared run in active weather
  API->>DB: commit RUNNING, event, audit and idempotency key
  API->>Engine: solve frozen evidence outside writer lock
  Engine-->>API: result or explicit decline
  API->>DB: check cancellation and authority, publish atomically
  Client->>API: read authoritative run and compare
  Client->>Feed: reconnect after last completely processed event
  Feed-->>Client: filtered ordered page
```

The packaged demonstration is `backend/phase4/demo.py:113:247`. No process or thread starts on import. Tests of simultaneous requests and fresh-process restart are in `tests/test_phase4_persistence.py`; the independently ordered HTTP exercise is command 37, not a separate human review.

---

[Run the local demonstration](phase4-demo-runbook.md). Historical execution records are local only.
