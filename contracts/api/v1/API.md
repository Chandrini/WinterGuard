# Local v1 HTTP contract

Loopback only. Send a single Authorization: Bearer header with the opaque server-issued token. Trusted code issues a session; there is no login or account endpoint. JSON below is UTF-8, no-store. POST requires application/json, no transfer coding, one decimal Content-Length for a nonempty body. Empty body is treated as {}. No generic CRUD, collection listing, pagination, generic operation lookup or close route exists. Use a canonical path without a query. IDs are opaque, not counters.

Each success names a definition in responses.v1.schema.json. Errors use its error definition (compatible with error.v1.schema.json). response-examples.json contains captured [status,body] pairs; dynamic IDs vary. Scientific objects inside simulation and report are extensible, not a fixed property schema. Use the named request schemas for individual bodies; semantic policy and current state can still reject schema-valid requests.

| Method and route | Authorized caller | Success and retry semantics |
|---|---|---|
| GET /v1/facilities/hansville | valid session | 200 facility |
| POST /v1/observations | rostered asset sector or duty | 201 ingest; 200 duplicate if identical run, variant, asset and step with same observation. Changed repeat or out of order: 409. |
| GET /v1/incidents/{id} | current sector reader or duty | 200 incident; invisible or absent: identical 403 |
| POST /v1/incidents/{id}/ack | authorized current human owner | 200 incident; OPEN only |
| POST /v1/incidents/{id}/review | authorized current human owner | 200 incident; ACKNOWLEDGED plus evidence and predicates; any other disposition than READY_FOR_REVIEW denied with 403 before ordinary field checks |
| POST /v1/incidents/{id}/reassign | current human duty | 200 incident; eligible assignee, resets to OPEN |
| POST /v1/weather | duty | 201 declare, 200 already or clear; cleared episodes cannot be reused |
| POST /v1/simulations | duty | 201 simulation for new weather-gated run; 200 simulation for matching stored retry; 409 changed parameters |
| GET /v1/reports/{id} | duty | 200 report; 404 if missing, non-duty denied before lookup |
| POST /v1/sessions/revoke | valid session, self only | {} per session_revoke.v1.schema.json; 200 revoke, token no longer valid |

Incident operations require the current expected_version. One operation_id per subject across incident actions. A valid, authorized repeat (even changed version/payload) is rejected with 409 REPLAY rather than replaying historical contents; validation/authorization can reject first. Read current detail to reconcile. Simulation idempotency is separate per duty subject: matching payload by decoded mapping equality returns stored history even if weather has cleared. No re-execution. Failed writes do not consume keys. Only currently authorized callers can access results. New runs require an active declared weather event; at most 25 stored, five computation attempts per duty subject per rolling 60 seconds by default. Failure history throttles after 30 denied requests in 60 seconds; successful authentication is not blocked by unrelated failures.

## Limits

64 KiB raw body and compact UTF-8 JSON, 16 object/array levels including root, 64 entries per collection, 1024 values overall, 64 characters per key, 1024 per string. Numbers must be finite, integer magnitude at most 9223372036854775807. Duplicate JSON keys rejected. ASCII identifiers (alphanumeric, hyphen, underscore) 1–64 characters; UTC seconds ending Z; timestamps checked against the server clock plus 300 s by default where required. Observation missing list matches null channels (at most five). Inspection reference 1–512 and reason 1–500, not whitespace-only. No description, free metadata or extra operation fields. At most 20 prior action identifiers; 1–25 steps; only the four named Hansville hypothetical fields within simulation schema bounds. Business store limits and rationale in the S4 remediation note.

## Errors

Application errors have code and error strings. Optional context includes dedup_key, current_version, max_clock_skew_s, window_s, limit or status/detail; never branch on prose. Validation may precede authentication. Unsupported methods return JSON 405 with Allow for recognized paths; HEAD has no body. Connection failures before a parseable request or after a disconnect cannot guarantee a response.

| HTTP | Codes |
|---|---|
| 401 | AUTHENTICATION_REQUIRED |
| 403 | CLOSURE_FORBIDDEN, DUTY_REQUIRED, INCIDENT_UNAVAILABLE, NOT_ASSIGNED, NOT_ROSTERED_FOR_ASSET, NO_EXTREME_WEATHER, SESSION_EXPIRED, TWIN_GATE |
| 404 | NOT_FOUND |
| 405 | METHOD_NOT_ALLOWED |
| 409 | CONFLICTING_DUPLICATE, IDEMPOTENCY_CONFLICT, INVALID_STATE, NO_CHANGE, OUT_OF_ORDER, REPLAY, SIMULATION_RUNNING, STALE_VERSION, WEATHER_ALREADY_ACTIVE, WEATHER_CHANGED, WEATHER_CLEARED, WEATHER_NOT_ACTIVE |
| 413 | BODY_TOO_LARGE |
| 422 | FUTURE_TIMESTAMP, INCOMPLETE_EVIDENCE, INELIGIBLE_ASSIGNEE, INVALID_JSON, INVALID_OBSERVATION, INVALID_PARAMETERS, INVALID_PAYLOAD, INVALID_TIMESTAMP, INVALID_WEATHER, PREDICATES_FALSE, STALE_EVIDENCE, UNKNOWN_SCENARIO, UNREGISTERED_ASSET |
| 429 | RATE_LIMITED, RUN_LIMIT |
| 500 | INTERNAL_ERROR |
| 503 | AUDIT_UNAVAILABLE, SIMULATION_UNAVAILABLE |
| 507 | OBSERVATION_STORE_FULL, OPERATION_STORE_FULL, STORE_FULL |
| protocol | HTTP_ERROR |
