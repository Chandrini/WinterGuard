# S4 — Request and storage envelope

**Status: RESOLVED** (local Phase 2 scope only).

## Original problem and root cause
The wire limit did not constrain in-process values or retained strings, sessions, outbox or weather history. A large inspection reference was accepted.

## Change and rationale
See contracts/api/v1/API.md for the complete request inventory. The widest existing form is the 13-key observation and the largest business list is 20 action IDs. Limits leave headroom: 64 members per collection, 1024 values, 64-character keys and 1024-character general strings; narrower domain limits take precedence. The 512-character evidence pointer is for references, not attachments. Reason is at most 500 characters. No generic incident description or metadata collection exists. Reject rather than truncate. Bound all direct API calls as well as HTTP requests.

Default per-store count limits: 10000 observations (at most five indexed sensor readings per observation and one stream index per unique stream), 10000 operations, 10000 incidents, 20000 outbox notifications (initial plus reassignment capacity), 1000 weather episodes, 512 active sessions with expiry/revocation purge on issuance, 100000 non-evicting business records of at most 8192 compact UTF-8 bytes each and 2048 retained security failures. These are local demonstration budgets, not production sizing. Session maps are paired; other than explicit security retention, exhaustion rejects rather than evicting history or replay protection. Reassignment and ingestion are atomic with outbox capacity. Reserve 4 MiB combined per simulation and report, 25 runs by default, one cache record per run. The captured 25-step synthetic case used 1044601 bytes; Hansville used 23784. Five simulation attempts per 60 seconds by duty subject. Stale time buckets pruned on computation. Bearer value at most 256 characters. Socket timeout 10 seconds. Tests include exact and over limits, full storage, expiry purge, audit detail capacity and forced report-size failure.

## Implementation and contract files
- `backend/api.py`
- `backend/store.py`
- `backend/limits.py`
- `contracts/api/v1/API.md`
- `contracts/api/v1/incident_review.v1.schema.json`
- `contracts/api/v1/incident_reassign.v1.schema.json`
- `contracts/api/v1/incident_ack.v1.schema.json`
- `contracts/api/v1/observation.v1.schema.json`
- `contracts/api/v1/simulation.v1.schema.json`
- `contracts/api/v1/weather.v1.schema.json`
- `tests/test_security_remediation.py`

`backend/limits.py:27–58` within_limits; `backend/store.py:298–324` transaction, `backend/store.py:152–179` issue, `backend/store.py:390–409` record_audit

## Regression evidence
- `tests/test_security_remediation.py:165–180` test_outbox_incident_weather_operation_limits
- `tests/test_security_remediation.py:182–203` test_request_fields_and_audit_boundaries
- `tests/test_security_remediation.py:205–213` test_run_limits_and_arrays
- `tests/test_security_remediation.py:261–275` test_session_capacity_expiry_and_failed_issuance
- `tests/test_security_remediation.py:331–345` test_depth_limits_malformed_and_responsive
- `tests/test_security_remediation.py:439–454` test_atomic_multi_event_invalidation

All listed methods passed on CPython 3.12.6. The dedicated security suite passed 23/23; both full runs passed 214/214. See evidence/run.json, final command stdout/stderr and file manifests. These are local regression checks, not deployment certification.

## Limits
Compact JSON size is not resident memory. Store internals and constructor configuration are trusted. This is not a bounded worker pool or total-process memory guarantee.
