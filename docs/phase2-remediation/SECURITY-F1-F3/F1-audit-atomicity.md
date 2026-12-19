# F1 — Atomic business and audit updates

**Status: RESOLVED** (local Phase 2 scope only).

## Original problem and root cause
The old lock serialized writers but could not undo changes made before an audit append failed. The old observation path wrote stream and sensor maps, incidents, and outbox before the capacity check in record_audit. Ack, reassignment, review, weather, sessions and simulation results had similar ordering.

## Change and rationale
In-process transaction under one reentrant lock: retain prior map references, copy only participating indexes, replace modified rows rather than editing shared rows, and checkpoint append-only outbox and audit lengths and the active weather pointer. Session tables use the same boundary. On exception including interruption restore all references and tails. Validate each required append against its predecessor, sequence, event, caller, detail and hash. Return 507 on capacity, 503 on audit I/O failure. A business failure cannot leave a successful audit event. No append eviction from business history.

Observation commits INGEST_OBSERVATION, including its stream, step and opened IDs. Prior ready reviews reset in the same transaction with REVIEWS_INVALIDATED blocks of at most 64. Incident transitions commit one of INCIDENT_ACK, INCIDENT_REASSIGN (including delivery) or INCIDENT_READY_FOR_REVIEW with the operation key. Declare/clear, issue/revoke, and simulation result/report/cache commit with their respective events. No direct administrative roster management endpoint exists. Simulation compute remains outside the store lock; hold the computation lock through publication and recheck authority and weather. Failed physics can generate SIMULATION_UNAVAILABLE, never a successful run. Attempts still count for rate limiting.

Checks include no-op writer, capacity full, exception before and after append, BaseException between staged mutation and append, partial multi-event capacity, and eight simultaneous requests for four unique observations. The tests compare the complete relevant state, retry, counts and chain, not just HTTP status.

## Implementation and contract files
- `backend/api.py`
- `backend/store.py`
- `backend/limits.py`
- `tests/test_security_remediation.py`

`backend/store.py:298–324` transaction, `backend/store.py:326–344` audit, `backend/store.py:390–409` record_audit, `backend/store.py:133–142` _transaction; `backend/api.py:106–112` _atomic, `backend/api.py:558–606` _compute

## Regression evidence
- `tests/test_security_remediation.py:51–62` test_capacity_before_ingest_with_and_without_alarm
- `tests/test_security_remediation.py:64–82` test_interrupted_staged_business_write_recovers_before_retry
- `tests/test_security_remediation.py:84–100` test_updates_and_invalidation_rollback_and_retry
- `tests/test_security_remediation.py:102–113` test_weather_simulation_and_revocation_atomicity
- `tests/test_security_remediation.py:115–127` test_parallel_retries_commit_once_and_chain_orders_distinct_writes
- `tests/test_security_remediation.py:152–163` test_access_rechecked_before_simulation_commit
- `tests/test_security_remediation.py:165–180` test_outbox_incident_weather_operation_limits
- `tests/test_security_remediation.py:261–275` test_session_capacity_expiry_and_failed_issuance
- `tests/test_security_remediation.py:347–360` test_http_full_and_authentication_failures
- `tests/test_security_remediation.py:439–454` test_atomic_multi_event_invalidation

All listed methods passed on CPython 3.12.6. The dedicated security suite passed 23/23; both full runs passed 214/214. See evidence/run.json, final command stdout/stderr and file manifests. These are local regression checks, not deployment certification.

## Limits
No durable persistence exists. Recovery means rollback within the running store. Process exit discards all tables and both chains together; there is no restart replay, durable delivery or exactly-once network guarantee. All access must use cooperating locked writers/readers, not direct table mutation.
