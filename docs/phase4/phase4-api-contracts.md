# API reference · additive v2 operations

**WinterGuard · Phase 4** &nbsp; / &nbsp; Backend candidate · local only · 19 December 2026

The v1 routes, payload contracts, AV-01 limits and existing v2 paths remain. The new methods are opt-in on `Phase4API` only. The older API classes still use their original defaults. No frontend rewrite. Clients handling the new registration must recognize `blower_state`; the two prior v2 adapter enums now also allow `VIRTUAL`. Clients that cannot yet decode these values should remain on their original service until updated. On a form-bound Phase 4 asset the previous v2 direct inspection action returns 409 instead of bypassing the task. Authorized ownership is checked before the task policy. Unbound assets retain the v2 action. This is an intentional workflow constraint.

- Previous route matrix: `docs/phase4/phase4-baseline.md`. Existing schemas: `contracts/api/v2/requests.v2.schema.json`, `contracts/api/v2/responses.v2.schema.json`.
- Extension contract: `contracts/api/v2/operations.v2.schema.json`. `x-routes` pairs method, suffix, named request, response and role. Select the named `$defs` for the route. The top-level union alone cannot determine routing, state or authorization. Scientific result internals are deliberately extensible.
- Actual loopback examples: `contracts/api/v2/operations.examples.json`. Command 22 captured 61 examples, 57 successes and four denials/validation responses, without session headers. The SSE example represents one complete data field. IDs in examples are not reusable in a new database.
- Definitions: `backend/phase4/service.py:20:38`, `backend/phase4/service.py:66:289`, `backend/phase3/service.py:110:285`. Shape verification: `tests/test_phase4_contracts.py`. The repository checker exercises a structural subset, not full JSON Schema conformance. Lookup, chronology, validation windows and policy are implemented in the service.

### HTTP conventions

Prefix `/v2/{facility}/`, fixture `/v2/synthetic-regression-v1/`. Use one `Authorization: Bearer <issued token>` header. No HTTP password or session-issue endpoint. The trusted local composition root issues its test sessions. All roles require current membership and valid session. Duty is the current human supervisor. Sector access requires a current roster entry matching the configured department; task-only workers have a separate restricted path. Task readers are duty, the qualifying case owner, or an eligible current assigned worker. Do not infer authority from a client identity field.

POST uses `application/json` with a trustworthy Content-Length. GET has no body. No query string is required. IDs use 1–64 ASCII alphanumeric, underscore or hyphen characters. Times are canonical UTC whole seconds, e.g. `2026-12-18T12:02:00Z`. Offsets are nonnegative decimal up to six digits; limits 1–50. `items` and `next_offset` are returned except the event journal, which uses an exclusive cursor starting at `0`. Data can change between page requests. Task detail includes the latest 32 changes and `current_evidence`; use task history for earlier submissions. The HTTP feed is UTF-8 `text/event-stream`. Its direct in-process page is a cursor object, not a wire stream.

| Method | Facility suffix | Body $def | Success $def | Requires |
|---|---|---|---|---|
| GET | `virtual/{offset}/{limit}` | — | `virtual_page` | duty |
| GET | `streams/{offset}/{limit}` | — | `stream_page` | duty |
| GET | `streams/{stream}` | — | `stream_record` | duty |
| GET | `streams/{stream}/{offset}/{limit}` | — | `stream_history` | duty |
| GET | `measurements/{id}` | — | `reading_detail` | sector |
| GET | `diagnostics/{sensor}` | — | `diagnostic` | sector |
| GET | `diagnostics/{sensor}/{offset}/{limit}` | — | `health_history` | sector |
| GET | `twin/{target}` | — | `twin` | sector or duty; network duty only |
| GET | `snapshots/{id}` | — | `twin` | duty |
| GET | `runs/{offset}/{limit}` | — | `run_page` | duty |
| GET | `runs/{run}` | — | `run_record` | duty |
| GET | `runs/{run}/compare/{other}` | — | `run_comparison` | duty |
| GET | `runs/{run}/interventions` | — | `interventions` | duty |
| GET | `cases/{case}/analyses/{offset}/{limit}` | — | `case_analyses` | sector |
| GET | `events/{cursor}/{limit}` | — | `event_page` | sector filtered; task-only staff see current task updates |
| GET | `feed/{cursor}` | — | `event` | sector filtered; task-only staff see current task updates (SSE data frame) |
| GET | `audit/{offset}/{limit}` | — | `audit_page` | duty |
| GET | `tasks/{offset}/{limit}` | — | `task_page` | task reader |
| GET | `tasks/{task}` | — | `task_detail` | task reader |
| GET | `tasks/{task}/{offset}/{limit}` | — | `task_history` | task reader |
| GET | `tasks/{task}/evidence/{hash}` | — | `evidence_detail` | task reader |
| POST | `virtual` | `post_virtual` | `registration` | duty LAB |
| POST | `streams` | `post_stream` | `stream_receipt` | duty LAB |
| POST | `snapshots` | `post_snapshot` | `snapshot_receipt` | duty |
| POST | `runs` | `post_run` | `run_summary` | duty |
| POST | `tasks` | `post_assign` | `task_receipt` | duty |
| POST | `streams/{stream}/cancel` | `post_transition` | `stream_receipt` | duty LAB stream owner |
| POST | `streams/{stream}/fault` | `post_fault` | `stream_receipt` | duty LAB stream owner |
| POST | `streams/{stream}/pause` | `post_transition` | `stream_receipt` | duty LAB stream owner |
| POST | `streams/{stream}/restart` | `post_transition` | `stream_receipt` | duty LAB stream owner |
| POST | `streams/{stream}/resume` | `post_transition` | `stream_receipt` | duty LAB stream owner |
| POST | `streams/{stream}/speed` | `post_change_speed` | `stream_receipt` | duty LAB stream owner |
| POST | `streams/{stream}/start` | `post_transition` | `stream_receipt` | duty LAB stream owner |
| POST | `streams/{stream}/stop` | `post_transition` | `stream_receipt` | duty LAB stream owner |
| POST | `streams/{stream}/tick` | `post_tick` | `frame` | duty LAB stream owner |
| POST | `runs/{run}/cancel` | `post_transition` | `run_summary` | duty |
| POST | `runs/{run}/replay` | `post_transition` | `run_summary` | duty |
| POST | `runs/{run}/start` | `post_transition` | `run_summary` | duty |
| POST | `tasks/{task}/accept` | `post_transition` | `task_receipt` | worker |
| POST | `tasks/{task}/approve` | `post_approve` | `task_receipt` | case owner |
| POST | `tasks/{task}/begin` | `post_transition` | `task_receipt` | worker |
| POST | `tasks/{task}/reassign` | `post_reassign` | `task_receipt` | duty |
| POST | `tasks/{task}/return` | `post_return_visit` | `task_receipt` | case owner |
| POST | `tasks/{task}/review` | `post_transition` | `task_receipt` | case owner |
| POST | `tasks/{task}/submit` | `post_submit` | `task_receipt` | worker |

### State and retry rules

- `operation_id` on every v2 POST is principal scoped and bounded by the underlying registry. Use a new key for each intent. A matching authorized retry of an idempotent operation returns the original 200 receipt, not a new sample or a fresh state read. A different payload, adapter or action with that key returns 409. Tasks and case actions reject repeated keys with 409; recover by reading the current version and history. Failed precommit operations do not consume a successful receipt. A committed claim can outlive a lost response.
- New writes return 201. Run start returns the RUNNING claim; read the run to distinguish COMPLETED, UNAVAILABLE, FAILED, CANCELLED or INTERRUPTED. Replay returns a **new PREPARED** run. Results and comparisons are read-only. Duty must explicitly declare an active weather episode on the existing `POST /v1/weather` route before preparing and starting a trial. Review `docs/phase4/phase4-digital-twin-orchestration.md`.
- `expected_version` is required by all state controls except `tick`. Use the latest stream, task, run or case version as applicable. Ticks accept only the operation ID. `tasks` creation uses the parent version; task approval uses task `expected_version` **and** `case_version`. Case acknowledgement, proposal and human confirmation use the inherited `cases/{id}/ack`, `/propose`, `/confirm` rules. No auto-approval API exists.
- For virtual profiles use the units, roles, error states and bounds in `docs/phase4/phase4-virtual-sensor-design.md`. A row's `quality` is not its final validated status. A 201 batch can contain rejected or quarantined rows: inspect the receipt's `results`, not just HTTP status. Intake and virtual tick IDs are independently deduplicated. No payload can switch a facility’s scope. Reading detail exposes `generation=null` where there was no virtual origin.
- v2 requests default to 120 per subject per 60 s plus a five-per-60 s study/run-start budget. An empty SSE connection checks again on wake, counting as a second read. Rate counters are not a distributed quota. Listener and queue limits: `docs/phase4/phase4-persistence-and-reliability.md`.

### Errors

The normal application error is a JSON object with `code` and `error`. A closed client or malformed transport cannot be guaranteed a response. Validate the received body and status; never log bearer tokens. Missing and hidden sector resources return the same generic 403 where scoped. This is not a claim of indistinguishability for all timing or metadata.

| HTTP | Application examples |
|---|---|
| 401 / 403 | No valid session, expired principal, duty or ownership denied, hidden resource, LAB-only write, or absent weather permission. |
| 404 / 405 | Unknown route, duty resource missing, or unsupported method. |
| 409 | State, stale version, prior operation conflict, refresh required, missing inspection, busy solver, not due or incomparable runs. |
| 413 / 422 | Oversize request / malformed JSON, invalid fields, basis, timestamp, pagination or evidence. Some row errors are returned in ingestion receipts. |
| 429 | Actor rate, authentication rate or listener saturation. |
| 500 / 503 / 507 | Generic internal error / uncommitted audit, unavailable publication or routing / capacity. Inspect authoritative run state after a failed publication. |

### Sample exchanges

These are extracts of command 22. The first inspection below intentionally records an incomplete visit. It cannot be approved as recovery.

**POST `/v2/synthetic-regression-v1/streams/winter/start`** · scripted `demo-duty`

```json
{
  "expected_version": 1,
  "operation_id": "request-3"
}
```

201

```json
{
  "id": "winter",
  "state": "RUNNING",
  "version": 2,
  "cycle": 1,
  "speed": 1,
  "provenance": "SIMULATED"
}
```

**POST `/v2/synthetic-regression-v1/runs`** · scripted `demo-duty`

```json
{
  "initial": "5037cbfad76fee31bb32d57bffd88410426b991f917ee90c9ea15883b9f3ac00",
  "target": "branch-a",
  "scenario": "cold",
  "weather_id": "winter",
  "parameter_version": "p1",
  "dt_s": 60,
  "steps": 3,
  "operation_id": "request-23"
}
```

201

```json
{
  "id": "063ac51d58ba4bac91912b74a4e5452f",
  "version": 1,
  "state": "PREPARED",
  "snapshot": "5037cbfad76fee31bb32d57bffd88410426b991f917ee90c9ea15883b9f3ac00",
  "replay_of": null
}
```

**POST `/v2/synthetic-regression-v1/tasks/ae4cbfd994854dfeb7f29f8aad490136/submit`** · scripted `demo-mechanical-A`

```json
{
  "expected_version": 4,
  "at": "2026-12-18T12:02:00Z",
  "safe": true,
  "observation": "Simulated first visit",
  "measurements": [],
  "answers": {
    "access": "NOT_OBSERVED",
    "instrument": "NOT_OBSERVED",
    "drainage": "NOT_OBSERVED"
  },
  "readings": [],
  "evidence": {
    "ref": "LAB-first",
    "type": "FIELD_NOTE",
    "sha256": "1c1e8bf3566330b6e967432df816f1a7428c33f19abd8537f545f7983fa7744c",
    "bytes": 21
  },
  "operation_id": "request-39"
}
```

201

```json
{
  "id": "ae4cbfd994854dfeb7f29f8aad490136",
  "case": "case-c1c97088b59f024c62136ef2",
  "version": 5,
  "state": "SUBMITTED"
}
```

**GET `/v2/synthetic-regression-v1/twin/branch-a`** · scripted `demo-gas-B`

403

```json
{
  "error": "request not accepted",
  "code": "UNAVAILABLE_RESOURCE"
}
```

---

[Run the local demonstration](phase4-demo-runbook.md). Historical execution records are local only.
