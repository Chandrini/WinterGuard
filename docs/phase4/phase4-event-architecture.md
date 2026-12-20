# Event journal, authorization and delivery

**WinterGuard · Phase 4** &nbsp; / &nbsp; Backend candidate · local only · 19 December 2026

**Delivery is server-to-client.** Authenticated commands continue over ordinary JSON HTTP; no duplex controller is required. Server-Sent Events (SSE) carry the same event rows as JSON history. A finite page is used instead of a permanent subscription so one client cannot retain an HTTP handler forever. No browser dashboard, external notification provider, or cloud delivery was deployed.

## Storage and identity

`backend/phase4/events.py:19:38` only permits known types inside a store transaction. The source must be a bounded identifier, the detail must be a bounded JSON object no larger than 4,096 encoded bytes, and the server resolves sector from the registered asset. No client event-insertion endpoint exists. Events carry `id`, `type`, `at`, `facility`, `scope`, `asset`, `sector`, `provenance`, `source`, `detail` and an internal `sequence`. ID is a digest of the full event before adding the ID. Sequence orders events even at identical timestamps. It is not a globally ordered identifier across deployments. Duty sees the full row; non-duty records omit the global sequence. Scope-filtered clients must not recompute IDs from redacted projections.

Events for operations are SIMULATED in LAB. Simulation and playback events are also SIMULATED. Other operational notices are DERIVED; measurement detail distinguishes original observation and normalized-value provenance. `MEASUREMENT_REJECTED` covers row rejection or quarantine after authorization. A transport/authentication failure is not a sensor reading. A duplicate row can be separately reported as a duplicate; an identical idempotent request does not reappend the operation. The event journal, local outbox, business audit and private authentication-failure chain have different purposes. Only the latter two have predecessor chains.

### Event catalogue

| Emitter | Types |
|---|---|
| Ingestion | `MEASUREMENT_DUPLICATE`, `MEASUREMENT_RECEIVED`, `MEASUREMENT_REJECTED` |
| Health / rules | `ASSET_RISK_CHANGED`, `DIAGNOSTIC_CHANGED`, `SENSOR_STALE` |
| Case / worker | `ALERT_ACKNOWLEDGED`, `ALERT_GENERATED`, `INCIDENT_ASSIGNED`, `INCIDENT_CLOSED`, `INCIDENT_CREATED`, `INCIDENT_REVIEWED`, `INSPECTION_SUBMITTED`, `RECOVERY_PROPOSED`, `REVIEW_INVALIDATED`, `TASK_CHANGED` |
| Runs | `SIMULATION_CANCELLED`, `SIMULATION_COMPLETED`, `SIMULATION_CREATED`, `SIMULATION_FAILED`, `SIMULATION_STARTED` |
| Configuration / lifecycle | `STREAM_CHANGED`, `STREAM_RECOVERED`, `VIRTUAL_REGISTERED`, `WEATHER_CLEARED`, `WEATHER_DECLARED` |

`ALERT_GENERATED` follows rule-based incident opening, qualifying diagnostic transitions, unsafe visits or escalation. It does not follow selection of a scenario or fault switch alone. `ALERT_ACKNOWLEDGED` is the authorized case acknowledgement, not a network receipt. Task changes and submission hashes are retained. Managed simulations report create, start, completion, failure or cancel; no per-iteration progress is implied. The journal covers the operational extension and v2 monitoring changes, plus shared weather transitions. Legacy v1 fixture actions and Phase 3 historical studies retain their own business logs; do not treat this as a universal export.

## Reconnection and finite streaming

1. `GET /v2/{facility}/events/0/50` reads the first visible page; use the returned `cursor` as the next exclusive `after` ID. Page size 1–50. A hidden or unknown cursor returns the same 403. A reader that changes permissions must restart from zero if its old cursor is inaccessible.
2. `GET /v2/{facility}/feed/0` with bearer authorization requests `text/event-stream`. One `Last-Event-ID` header overrides the path cursor. Process complete UTF-8 frames, then checkpoint the last fully handled ID locally. Do not put credentials in a URL. A browser integrating bearer headers needs a fetch-based reader rather than an unauthenticated native EventSource.
3. Empty pages wait on the commit condition up to 1.5 s, then repeat authentication, rate and visibility checks. A wake-up can yield an empty comment-only response. At most 25 frames per connection, eight concurrent listener slots. Saturation returns JSON 429. `Content-Length` and the blank line terminate the finite response; issue another request with the last ID to continue. No lock is held while writing the socket. Respect throttling and avoid a tight polling loop.
4. No server-side consumed cursor exists. On an interrupted connection resume from the last **processed** ID and deduplicate on ID. An interrupted frame is not proof that a business write failed. There is no exactly-once guarantee to the client, no endpoint to delete alerts and no unattended outbound dispatcher.

Actual single data frame from the captured LAB examples (headers omitted):

```text
id: d1fbcf842037915d3a133ae59abf40e351ca33031ed89ae5ea57f99ccf7d351b
event: VIRTUAL_REGISTERED
data: {"type":"VIRTUAL_REGISTERED","at":"2026-12-18T12:00:00Z","facility":"synthetic-regression-v1","asset":"branch-a","sector":"A","source":"player","scope":"LAB","provenance":"SIMULATED","detail":{"sensor":"flow","profile":"77b85e99349dd2f1166df3c1a618a1fe38778b2d28b25588503beee1e0eee516"},"id":"d1fbcf842037915d3a133ae59abf40e351ca33031ed89ae5ea57f99ccf7d351b"}

```

Duty can read facility events. Sector operators see events for their current routes only. Task-only workers can see only `TASK_CHANGED` updates for their own visible assignments and revision owner, not the branch signal history. An outgoing assignee loses task access. Weather and network-run entries have no sector and therefore require duty. See `backend/phase4/events.py:41:106`, `backend/phase4/service.py:74:81`, `tests/test_phase4_events.py` and `tests/test_phase4_workers.py`.

**Demonstrated:** real loopback SSE, handler wake after commit, receipt comparison, continuation by path and header, interruption without cursor loss, authorization and bounded capacity. Command 37 consumed all 226 visible duty events via SSE and matched JSON replay exactly. It also reopened the database and compared both the event and business audit histories. This is a local transport test, not dashboard or deployment evidence.

---

[Run the local demonstration](phase4-demo-runbook.md). Historical execution records are local only.
