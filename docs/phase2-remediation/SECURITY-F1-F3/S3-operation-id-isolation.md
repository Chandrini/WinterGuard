# S3 — Principal-bound replay protection

**Status: RESOLVED** (local Phase 2 scope only).

## Original problem and root cause
Unqualified incident and simulation keys shared a namespace between different principals within each operation family.

## Change and rationale
Use subject and key per family. Incident operations deliberately preserve v1 rejection: an authorized valid reuse, identical or changed, receives 409 REPLAY, no historical contents. Read current incident state. A simulation retry with equal decoded input returns 200, a changed request 409. Reauthorize before cache lookup and before run publication. Per-asset observation identity stays global to prevent duplicate measurements. Verify two same-key owners, duty handover, invalidated permission during compute, failed retries and duplicate concurrent ingestion.

## Implementation and contract files
- `backend/api.py`
- `backend/store.py`
- `tests/test_security_remediation.py`

`backend/api.py:346–352` _replay_or_stale, `backend/api.py:482–556` post_simulation, `backend/api.py:558–606` _compute

## Regression evidence
- `tests/test_security_remediation.py:84–100` test_updates_and_invalidation_rollback_and_retry
- `tests/test_security_remediation.py:102–113` test_weather_simulation_and_revocation_atomicity
- `tests/test_security_remediation.py:115–127` test_parallel_retries_commit_once_and_chain_orders_distinct_writes
- `tests/test_security_remediation.py:129–139` test_same_principal_replays_conflicts_other_principal_independent
- `tests/test_security_remediation.py:141–150` test_cache_authorization_conflict_and_duty_change
- `tests/test_security_remediation.py:152–163` test_access_rechecked_before_simulation_commit

All listed methods passed on CPython 3.12.6. The dedicated security suite passed 23/23; both full runs passed 214/214. See evidence/run.json, final command stdout/stderr and file manifests. These are local regression checks, not deployment certification.

## Limits
Subject identity must be stable within the single synthetic registry. No tenant abstraction. Replays are remembered only during the life of the store.
