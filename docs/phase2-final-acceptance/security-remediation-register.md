# Software and security remediation register

Scope: local demonstration, not deployment certification. See `docs/phase2-final-acceptance/evidence/run.json` for exact evidence IDs. Earlier dispositions and tests remain in `docs/phase2-remediation/SECURITY-F1-F3/evidence/run.json` and `docs/phase2-remediation/SECURITY-F1-F3/adversarial-verification/evidence/run.json`. Passing tests do not establish the absence of other defects.

| Finding | Disposition proposed for review | Supporting source and verification | Residual issue |
|---|---|---|---|
| F1 | Verified for tested in-process writes | `backend/store.py:298–344`, `replay-transaction-matrix`: 55 writer-failure cases; `final-barrier` separates lost reply from rollback. | No process-loss recovery, durable delivery or multiprocess guarantee. |
| F2 | Verified for completed response comparisons | `backend/api.py:333–352`, `tests/test_security_remediation.py:301–317`, `tests/test_av01_transport.py:149–159` | Same well-formed hidden/missing response; no proof of equal timing or universal non-disclosure. |
| F3 | **Partial against deployment/authentication scope**; local controls exercised | `backend/store.py:144–221`, `backend/store.py:346–388`, `tests/test_security_remediation.py:217–275` | No real password login, disabled-user service, IdP, MFA or persistent sessions. Failure logging is bounded, not exhaustive. |
| S1 | Verified for parser samples | `backend/limits.py:27–94`, `tests/test_security_remediation.py:331–345` | Limits apply to v1 JSON, not all network resource use. |
| S2 / AV-01 | Corrected and verified on tested loopback cases | `backend/api.py:674–817`, `tests/test_av01_transport.py:141–255`, `baseline-barrier`, `final-barrier`, `wire-replay-01` through `wire-replay-10` | A send is not a delivery guarantee. Bounds, framing and deliberate disconnects matter. |
| S3 | Verified for scoped retries | `backend/api.py:353–359`, `backend/api.py:527–613`, `tests/test_security_remediation.py:115–163` | Identity is local; no distributed replay protection. |
| S4 | Verified for specified local limits | `backend/limits.py`, `backend/store.py:227–285`, `tests/test_av01_transport.py:160–245` | Closing readers are capped, not the entire server. No workload certification. |
| S5 | Verified for 24 samples across 11 envelopes | `contracts/api/v1/responses.v1.schema.json`, `replay-response-contracts` | Structural subset only, not Draft 2020-12 conformance. |
| S6 | Verified for the residual check and its negative control | `tests/test_phase2_remediation_physics.py:116–126`, `tests/test_security_remediation.py:364–380`, `replay-conservation` | Diagnostics do not replace independent physics validation. |

The original SEC-08 production identity and SEC-11 operational limitations still apply. Ten consecutive `release-security` runs each completed 23 tests; they supplement the full suites rather than adding new test cases. The active AV-01 defect from the prior verification was addressed here, not retroactively removed from prior findings. See [transport verification](AV-01-final-verification.md) for counterexamples and qualification.
