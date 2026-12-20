# S5 — Response and method contracts

**Status: RESOLVED** (local Phase 2 scope only).

## Original problem and root cause
The old request schemas and generic error contract omitted the success envelopes, session revocation and route-specific behavior.

## Change and rationale
Publish Draft 2020-12 definitions covering all ten route/method combinations with error, success and retry shapes, captured fixture pairs, authorization, status and limit tables. Narrow request properties to match implementation limits. Structural checks exercise actual run/report responses for both facility types and captured records, reject missing fields and a wrong generated-inputs type, and reject extra revoke keys.

## Implementation and contract files
- `contracts/api/v1/API.md`
- `contracts/api/v1/responses.v1.schema.json`
- `contracts/api/v1/response-examples.json`
- `contracts/api/v1/session_revoke.v1.schema.json`
- `contracts/api/v1/incident_review.v1.schema.json`
- `contracts/api/v1/incident_reassign.v1.schema.json`
- `contracts/api/v1/incident_ack.v1.schema.json`
- `contracts/api/v1/observation.v1.schema.json`
- `contracts/api/v1/simulation.v1.schema.json`
- `contracts/api/v1/weather.v1.schema.json`
- `tests/test_security_remediation.py`

`tests/test_security_remediation.py:389–412` check_shape, `tests/test_security_remediation.py:425–437` test_live_both_run_and_report_envelopes

## Regression evidence
- `tests/test_security_remediation.py:414–423` test_captured_success_error_examples_and_negative_controls
- `tests/test_security_remediation.py:425–437` test_live_both_run_and_report_envelopes

All listed methods passed on CPython 3.12.6. The dedicated security suite passed 23/23; both full runs passed 214/214. See evidence/run.json, final command stdout/stderr and file manifests. These are local regression checks, not deployment certification.

## Limits
The tests implement a structural subset, not a certified JSON Schema validator. Application checks still govern chronology, roster, units and semantic state. Scientific subdocuments remain extensible objects.
