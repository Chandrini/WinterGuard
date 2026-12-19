# F2 — Uniform resource visibility

**Status: RESOLVED** (local Phase 2 scope only).

## Original problem and root cause
The incident lookup distinguished a missing record from a record invisible to the caller. Mutation prechecks exposed the same distinction.

## Change and rationale
Use one 403 INCIDENT_UNAVAILABLE for absent or invisible well-formed incident IDs before payload-specific mutation decisions. This preserves the existing 403 sector contract. Use opaque random incident IDs. Retain same-sector reading independently from ownership; only an authorized current human owner acts. Only duty reassigns. Duty-only report access checks role before lookup. The HTTP test compares status, reason, every response header and raw body for GET, ack, review, reassign and unsupported PUT/DELETE. It checks the missing list route and shift change.

## Implementation and contract files
- `backend/api.py`
- `tests/test_security_remediation.py`

`backend/api.py:326–333` get_incident, `backend/api.py:335–344` _mutation_preamble, `backend/api.py:609–618` get_report

## Regression evidence
- `tests/test_security_remediation.py:141–150` test_cache_authorization_conflict_and_duty_change
- `tests/test_security_remediation.py:301–317` test_hidden_and_absent_responses_match_exactly

All listed methods passed on CPython 3.12.6. The dedicated security suite passed 23/23; both full runs passed 214/214. See evidence/run.json, final command stdout/stderr and file manifests. These are local regression checks, not deployment certification.

## Limits
No administrator role separate from duty supervision, incident list or delete action exists. Retaining a rostered sector can legitimately preserve read access after losing ownership. This is response equivalence, not a constant-time guarantee.
