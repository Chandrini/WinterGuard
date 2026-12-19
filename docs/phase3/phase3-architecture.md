# Architecture | extension of the Phase 2 application

The Phase 2 HTTP handler has three opt-in dispatch hooks in `backend/api.py:739:810`. `BackendAPI` alone keeps its old interface. `Phase3API` adds versioned routes without replacing v1. `DevelopmentStore` extends `LocalStore`, so session, roster, clock, weather episode, serialization, change ordering, capacity, outbox and chained audit logic remain common. v1 synthetic incidents cannot be used as v2 evidence. One instance represents one site. There is no tenant-switching payload or provider SDK dependency.

```text
REST / CSV mapping / MQTT handoff
  -> server session + authorized publisher + bounded parsing
  -> immutable observation revisions and import receipts
  -> quality/freshness + local causes and action lists
  -> incident changes + review invalidation + notification outbox
  -> audit and idempotency under one in-process writer

Frozen site + registry + parameter versions
  -> latest eligible stream -> active-weather component comparison
  -> named archives -> fit / separate validation / retrospective replay
  -> separate LAB graph -> Phase 2 coupled comparisons only
  -> immutable report receipts; no path to plant control
```

| Boundary | Responsibility / implementation |
|---|---|
| Canonical domain, units, provenance | `backend/phase3/model.py` — immutable sensor, measurement, calibration, facility, sector and policy types. |
| Ingestion, validation, storage, ports | `backend/phase3/ingestion.py` — `Repository`, `DevelopmentStore`, `ingest`, `CSVMapping`, `Broker`, `MQTTAdapter`. |
| Registry and topology | `backend/phase3/topology.py` — `Graph`, asset references, isolated real and synthetic adapters. |
| Calibration and validation | `backend/phase3/calibration.py` — parameter-set and residual APIs; no physics constant update. |
| Monitoring and risk | `backend/phase3/monitoring.py` — signal selection, local risk and recovery gate. |
| Incident workflow | `backend/phase3/incidents.py` — Phase 2 `IncidentRecord` in a v2-only index, durable decisions **not** claimed. |
| Physics and option comparison | `backend/phase3/forecast.py` — existing enthalpy step and separate Phase 2 scenario/risk engine. |
| Historical scoring and readiness | `backend/phase3/pilot.py` — time-ordered state replay, event coverage, evidence requirements. |
| Application and audit | `backend/phase3/service.py` — authenticated request boundary, operations, jobs and studies. Inherited transaction and authentication code: `backend/store.py`. |
| Offline composition | `backend/phase3/demo.py` — example trusted initialization, completely hypothetical configuration. |

## Integration contract

1. A trusted bootstrap constructs a `Facility`, its `Policy`, sectors and members, a `Graph` and channel-specific `Sensor` records. Validate with `Graph.inspect()` then construct `DevelopmentStore`. Supply `Phase3API` with immutable per-asset `ParameterSet` versions and options. In local use call `laboratory()` only for the LAB fixture. Never convert an archive to LAB to bypass missing survey data.
2. Use `create_http_server(api)` on loopback only if explicitly running local integration. Code issues server sessions; the example is not a login server. External compliance review must precede any operational deployment. REST users submit observations, not asset mappings, roster claims, trigger thresholds or evidence classes.
3. A live batch is evaluated once per affected asset; abnormal samples within it remain visible. Outside ingestion the host must invoke `sweep` on an approved schedule. There is no always-on scheduler, durable alarm delivery or automatic start of forecasting. Only an active explicit event permits a new forecast. Retrospective studies are separate and never alert field operators.
4. All local mutations are serialized. New code uses its own bounded maps, writes rows by replacement, rolls back audit/outbox appends and never updates in-place business records. Physics failure cannot close an incident. The in-process interface assumes trusted code; an untrusted client must use HTTP, not direct store access. Replacing the repository requires an equivalent unit of work for all indexes, audit and notifications.

References: `docs/phase3/API-contracts.md`, `docs/phase3/security-and-reliability.md`, `tests/test_phase3_integration.py`. No frontend, CI, dependency or infrastructure work.
