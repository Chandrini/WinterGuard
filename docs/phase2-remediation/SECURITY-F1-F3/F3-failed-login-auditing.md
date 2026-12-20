# F3 — Denied authentication history

**Status: PARTIALLY RESOLVED** (local Phase 2 scope only).

## Original problem and root cause
The actual service verified server-issued actors without logging rejected requests. Trusted roster issuance could also reject an unknown identity without a record. There is no account/password login API.

## Change and rationale
Record denied authentication with UTC, fixed category, outcome, random correlation ID, sequence and hash links. No free-form identifiers, raw credentials, verifier hashes, token hashes or session IDs enter these records. Issuance and revocation are separately audited in business history. Unknown roster identity and a trusted adapter denial use generic failure text. Negative provider decisions for invalid credentials and disabled identity are exercised as injected categories only. HTTP tests compare generic invalid bearer replies.

A separate bounded in-memory chain retains the most recent 2048 failures and an eviction anchor/count. After 30 logged denials in a rolling 60 s per store, one overflow marker and a suppression count prevent business audit exhaustion. Valid sessions still work. Logging failures deny access; issuance rollback removes any candidate session. Tests check tampering, full windows, expiry, audit errors and exact field allowlist.

## Implementation and contract files
- `backend/store.py`
- `backend/api.py`
- `backend/limits.py`
- `tests/test_security_remediation.py`

`backend/store.py:346–379` authentication_failure, `backend/store.py:144–150` deny_issuance, `backend/store.py:381–388` verify_security_chain, `backend/store.py:152–179` issue; `backend/api.py:132–142` _authenticate

## Regression evidence
- `tests/test_security_remediation.py:217–232` test_unknown_identity_and_negative_adapter_decisions
- `tests/test_security_remediation.py:234–246` test_success_failure_and_secret_exclusion
- `tests/test_security_remediation.py:248–259` test_failure_rate_window_retention_and_business_isolation
- `tests/test_security_remediation.py:261–275` test_session_capacity_expiry_and_failed_issuance
- `tests/test_security_remediation.py:347–360` test_http_full_and_authentication_failures

All listed methods passed on CPython 3.12.6. The dedicated security suite passed 23/23; both full runs passed 214/214. See evidence/run.json, final command stdout/stderr and file manifests. These are local regression checks, not deployment certification.

## Limits
Real incorrect-password verification and disabled-account authentication were NOT VERIFIED: no password verifier, disabled account store, IdP or login route exists. Adding one would be a new identity service. The original missing 401/expired/roster audit is addressed. Suppression aggregates counts; neither chain is externally anchored. No real credentials were used.
