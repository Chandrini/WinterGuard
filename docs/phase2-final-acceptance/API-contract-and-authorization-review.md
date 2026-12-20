# API contracts and authorization

**Decision requested:** confirm the implemented v1 local interface and its limits. Source of record: `contracts/api/v1/API.md`, `contracts/api/v1/responses.v1.schema.json`, `contracts/api/v1/error.v1.schema.json`, `backend/api.py:139–185` and `backend/api.py:740–819`. The transport revision did not change the request or response schemas, status decisions or authorization predicates.

| Local operation | Governing rule | Success or denial to verify |
|---|---|---|
| GET /v1/facilities/hansville | Valid active session | 200 for the partial facility, not an authenticated network prediction |
| POST /v1/observations | Current asset-sector assignment or duty | 201 new; 200 exact duplicate; 409 conflicting repeat or out of order; vacant sector grants no rights |
| GET /v1/incidents/{id} | Current eligible sector reader or duty | 200 visible; 403 INCIDENT_UNAVAILABLE for a well-formed hidden or missing ID |
| POST /v1/incidents/{id}/ack | Still-authorized human owner | OPEN and version required |
| POST /v1/incidents/{id}/review | Same ownership rule | ACKNOWLEDGED plus evidence; only READY_FOR_REVIEW, never closure |
| POST /v1/incidents/{id}/reassign | Current human duty | Eligible assignee; resets readiness and versioned ownership, not sector-wide visibility |
| POST /v1/weather | Duty | Declare or clear the named episode |
| POST /v1/simulations | Duty | New requests require active extreme weather; a matching subject-scoped replay retrieves history |
| GET /v1/reports/{id} | Duty before lookup | 200 stored report or 404 for an absent authorized lookup |
| POST /v1/sessions/revoke | Active session, self only | 200 revocation; no public issuance route |

A syntactically invalid resource ID can return 422 before resource lookup. A former owner may retain authorized sector reading independently of action rights. A request envelope can fail before authentication. There is no generic update, incident list, deletion or public password-login endpoint. Wrong-method and excessive declared POST cases are covered by the [AV-01 checks](AV-01-final-verification.md). Response equivalence does not prove constant-time operation or universal absence of disclosure.

## Replayed service checks

`replay-response-contracts` in `docs/phase2-final-acceptance/evidence/run.json` reuses the analytical-review measurement, not an independent standards validator. All 24 decoded cases matched the expected status and service envelope; all 11 named definitions were observed. Existing fixture and authorization controls are in `tests/test_phase2_remediation_backend.py:50–145`, `tests/test_phase2_remediation_backend.py:189–284` and `tests/test_security_remediation.py:301–360`. Delivery over a real client connection was checked separately, not inferred from object serialization.

| Sample | Status | Envelope | Code |
|---|---:|---|---|
| facility | 200 | facility | — |
| invalid identifier | 422 | error | INVALID_PAYLOAD |
| absent report | 404 | error | NOT_FOUND |
| invalid observation | 422 | error | INVALID_OBSERVATION |
| ingest | 201 | ingest | — |
| duplicate | 200 | duplicate | — |
| conflict | 409 | error | CONFLICTING_DUPLICATE |
| detail | 200 | incident | — |
| ack | 200 | incident | — |
| ack replay | 409 | error | REPLAY |
| review | 200 | incident | — |
| reassign | 200 | incident | — |
| weather | 201 | declare | — |
| repeat | 200 | already | — |
| hansville | 201 | simulation | — |
| hansville retry | 200 | simulation | — |
| hansville report | 200 | report | — |
| hansville changed | 409 | error | IDEMPOTENCY_CONFLICT |
| synthetic_regression | 201 | simulation | — |
| synthetic_regression retry | 200 | simulation | — |
| synthetic_regression report | 200 | report | — |
| synthetic_regression changed | 409 | error | IDEMPOTENCY_CONFLICT |
| clear | 200 | clear | — |
| revoke | 200 | revoke | — |

The validator covers selected properties, types, required fields and constraints, not every schema keyword or error case. Scientific subdocuments remain extensible. The interpreter reported no jsonschema package; none was installed. Review semantic ranges, clocks, evidence basis, contextual permissions and version checks directly in the source.
