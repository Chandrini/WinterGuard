# S2 — HTTP error consistency

**Status: RESOLVED** (local Phase 2 scope only).

## Original problem and root cause
Unsupported methods reached a standard library HTML fallback. Handler failures could escape without a structured reply.

## Change and rationale
Route-aware 405 and Allow, JSON protocol error handling, no-store headers and generic internal error responses. Suppress server/date metadata on the local response. Requests with valid GET and POST paths still dispatch normally. Tests exercise PUT, DELETE, PATCH, wrong verbs for valid paths, a controlled internal exception and a successful subsequent call.

## Implementation and contract files
- `backend/api.py`
- `tests/test_security_remediation.py`

`backend/api.py:665–669` send_error, `backend/api.py:671–682` _send, `backend/api.py:713–723` do_GET, `backend/api.py:81–103` _boundary

## Regression evidence
- `tests/test_security_remediation.py:301–317` test_hidden_and_absent_responses_match_exactly
- `tests/test_security_remediation.py:319–329` test_json_unsupported_methods_and_internal_error
- `tests/test_security_remediation.py:347–360` test_http_full_and_authentication_failures

All listed methods passed on CPython 3.12.6. The dedicated security suite passed 23/23; both full runs passed 214/214. See evidence/run.json, final command stdout/stderr and file manifests. These are local regression checks, not deployment certification.

## Limits
HEAD intentionally omits its body. Transport disconnects, timeouts or failures before an HTTP request exists do not guarantee JSON.
