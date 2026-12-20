# API v2 | frontend and ingestion contract

Use this **additional** interface on `Phase3API`; v1 requests and responses remain unchanged. v1 location: `contracts/api/v1/API.md`. v2 schemas: `contracts/api/v2/requests.v2.schema.json` and `contracts/api/v2/responses.v2.schema.json`; actual local sample replies `contracts/api/v2/examples.json`. Select the **named** `$defs` entry for a route, not merely the union. Schemas describe valid input; semantic checks, per-row failures, numeric domain and state/version gates remain authoritative. Scientific report bodies are extensible, not exhaustively typed physical states. The test harness checks an explicit subset, not standards compliance.

**Base** `/v2/{facility}/` with a literal ASCII ID, exact route segments, no query. Opaque IDs: letters, digits, underscore and hyphen, 1–64 characters. Every route needs one opaque server-issued bearer session and explicit facility membership plus current roster access. v1 remains the session-revocation and weather-declaration API. There is no public issuance, login, schema upload, device action or unrestricted resource lookup. Use `application/json`, UTF-8, explicit length, no transfer coding. Examples omit tokens. The browser should locally render unavailable, quality, source and asset, exercise flag, operator decision and scenario scope separately. Never auto-close or assume HTTP success means eligible data.

| GET suffix | Role and semantics | Response definition, HTTP 200 |
|---|---|---|
| `registry` | Visible site assets and sensor summaries by sector | `registry` |
| `topology` | Duty; graph and completeness | `topology` |
| `reference` | Duty, Hansville ARCHIVE instance only | `reference` |
| `parameters`, `readiness` | Duty, versioned sets or readiness gates | `parameters`, `readiness` |
| `assessment/{asset}` | Sector or duty; duty also sees potential connectivity | `assessment` |
| `sector/{sector}` | Current configured sector role or duty | `sector` |
| `history/{asset}/{stream}/{offset}/{limit}` | Sector or duty, insertion-order revisions, `live` or named historical stream | `history` |
| `cases/{offset}/{limit}` | Visible only, filter before paging | `cases` |
| `cases/{id}` | Sector or duty; action count and latest 20 actions | `case_detail` |
| `imports/{job}` | Duty; live or historical receipt plus job source | `import_detail` |
| `studies/{study}` | Duty; stored report, not a new forecast | `study` |

Pagination is zero-based, decimal offsets through 999999, page limit 1–50, `next_offset` null at current end. Not a cross-request database snapshot. All writes require `operation_id`; case actions additionally require current integer `expected_version`. POST names below are both request definitions and relative routes, except action names are under `cases/{id}/`.

| POST suffix | Role, additional fields | Success definition |
|---|---|---|
| `measurements` | Registered publisher with sector or duty; `row` | `receipt` |
| `batches` | As above, 1–48 `rows` | `receipt` |
| `imports` | Duty **and** authorized publisher for known rows, `dataset` other than live and `rows`; separate local CSV adapter, no raw file upload | `receipt` |
| `sweep` | Duty, no other fields | `sweep` |
| `forecast` | Duty, `weather_id`, `asset`, `parameter_version`, `scenario`, `dt_s`, `steps` | `study_receipt` |
| `fit` | Duty, `asset`, `dataset`, `version`, `regime_ref` | `study_receipt` |
| `validate` | Duty, `asset`, `dataset`, `fit_id`, `regime_ref` | `study_receipt` |
| `backtest` | Duty, `asset`, `dataset`, `parameter_version`, `dt_s`, `labels` object or null | `study_receipt` |
| `ack` | Assigned human, OPEN | `case_action` |
| `inspect` | Assigned human; `reference`, `safe`, `evidence` (1–16 current IDs for safe inspection; unsafe permits empty) | `case_action` |
| `propose` | Assigned human; `resolution` reference | `case_action` |
| `confirm` | Same current human owner; `decision` exactly `HUMAN_CONFIRM_CLOSURE` and `safe` true, current evidence required | `case_action` |
| `escalate` | Assigned human; `reason_ref`, drops proposal | `case_action` |
| `reassign` | Duty; eligible new `owner`, `reason_ref` | `case_action` |

Rows carry sensor ID, source event ID, UTC observation, value or null, raw unit, basis and quality `GOOD`, `SUSPECT`, `OFFLINE` or `MISSING`; optional `replaces` references the active revision. Sensor, not the browser, determines source class by server registration. A numeric value still requires usable quality. Consult `results` for every input; 201 also records unsuccessful import row outcomes and structured UNAVAILABLE studies. IDs are principal-scoped, shared with the v1 incident action key space, retained for process lifetime. First success 201, identical authorized non-case repeat 200 without re-execution. Reusing a key with different content/adapter or any case-action replay conflicts. A cached report receipt is history, never a current-state assertion. Delivery failures are not proof of rollback.

For live pool projections use `baseline`, `cold`, `thaw` or `sensor_loss`, steps 1–40 at 30, 60 or 120 seconds. For the distinct LAB `regression-network` use `phase2-ENG01-05`, `S0` through `S5` and at most 10 steps. No station readings enter the latter. Duty must first declare an event via `POST /v1/weather` with `action: declare`, an `event_id` and `at` UTC. A historic job uses no live stream or weather event.

### Failure handling and limits

Every API error has string `code` and `error`. 401 invalid authentication; 403 inactive/expired, hidden, unassigned or duty-only, weather or decision gate; 404 unknown route or absent duty-only report; 405 wrong method; 409 `STALE_VERSION`, `INVALID_STATE`, `OPERATION_CONFLICT`, `RECOVERY_UNPROVEN`, `INSPECTION_EXPIRED`, `REVIEW_CHANGED`, `TRAINING_CHANGED` or `VERSION_EXISTS`; 413 body over 65,536 bytes; 422 invalid JSON, input, evidence, missing fit/dataset or unsupported study; 429 rate limit; 500 generic internal failure; 503 unavailable audit or routing; 507 capacity. Connection failure is possible outside framing or after disconnect. No stack traces or credential echo. Default v2 budget 120 calls per member per rolling minute plus 5 new study attempts per member per minute. See `docs/phase3/security-and-reliability.md` for bounds and `tests/test_phase3_contracts.py` for runtime comparisons.
