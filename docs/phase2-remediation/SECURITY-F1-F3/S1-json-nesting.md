# S1 — Bounded JSON decoding

**Status: RESOLVED** (local Phase 2 scope only).

## Original problem and root cause
A byte limit alone did not constrain recursive parsing, and the transport did not handle recursion errors.

## Change and rationale
Count containers outside escaped strings before parsing, including the root. Reject depth above 16 (room for extensions beyond the two levels needed today). Validate object structure iteratively, reject duplicate names, invalid Unicode, nonfinite numbers and malformed framing. Check normal, depth 16, depth 17 and depth 20000 fixtures, then a valid facility request. Invalid objects produce 422, oversize bodies 413.

## Implementation and contract files
- `backend/limits.py`
- `backend/api.py`
- `tests/test_security_remediation.py`

`backend/limits.py:68–94` decode_object, `backend/limits.py:27–58` within_limits; `backend/api.py:699–711` _read_json

## Regression evidence
- `tests/test_security_remediation.py:331–345` test_depth_limits_malformed_and_responsive

All listed methods passed on CPython 3.12.6. The dedicated security suite passed 23/23; both full runs passed 214/214. See evidence/run.json, final command stdout/stderr and file manifests. These are local regression checks, not deployment certification.

## Limits
This is a local input envelope, not a network ingress or distributed traffic control.
