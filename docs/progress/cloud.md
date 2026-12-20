# cloud progress

Owner and backup to assign. Append one entry per milestone.

- Date, issue, branch and commit
- Contract consumed and produced
- Files changed and reason
- Tests actually run, evidence and failures
- Risks, decisions, blockers and next reproducible action

## 2026-12-19 | Local frontend development host

Branch `backend-phase-3`; based on `33ba412720db16f1dca39237e5bca173ba78333d`, uncommitted.
Added `~/WinterGuard/backend/dev_server.py` and `~/WinterGuard/backend/dev_session.py`:
loopback LAB and archive instances, separate SQLite stores, existing session manager and
existing HTTP contracts. No equation, demo, frontend, AWS or public API changes.
`~/WinterGuard/tests/test_dev_server.py` covers seed, restart, isolation, role checks,
expiry, refusal, revocation and one-line issuance. `~/WinterGuard/docs/frontend-development.md`
documents the private control channel, fixed ports and proposed Vite integration.

Python 3.13.11: focused 7/7, final project checks 397/397 and unittest discovery 397/397.
An earlier check hit a child-process timeout on the refusal test. The refusal parser is
now tested directly; a separate CLI smoke test verified exit 2 with empty stdout. All
four existing demos passed. Two process launches verified authorized LAB + archive reads,
old-token rejection on restart and clean shutdown. No bearer captured in documentation.
Keep the local state private and ports 8765-8767 free. Next: `python -m backend.dev_server`,
then capture `python -m backend.dev_session` in the frontend terminal. The Vite example is
not installed or browser-tested. No production deployment or authentication is implied.

## 19 Dec 2026 — Milestone B local LAB follow-up

`backend-phase-3` at `33ba412720db16f1dca39237e5bca173ba78333d` plus uncommitted changes. The LAB-only
shutdown transition reuses the existing solver. The v2 operations contract adds a
network experiment and advisory evidence. V1 history reranking remains separate.
Heating stays unavailable without verified policy. No physical commands, frontend,
physics equation, cloud or release changes. Changed source/test files in this pass:

- `~/WinterGuard/backend/phase3/forecast.py`
- `~/WinterGuard/backend/phase4/advisory.py`
- `~/WinterGuard/backend/phase4/service.py`
- `~/WinterGuard/backend/phase4/twin.py`
- `~/WinterGuard/contracts/api/v2/operations.v2.schema.json`
- `~/WinterGuard/simulation/engine.py`
- `~/WinterGuard/simulation/risk.py`
- `~/WinterGuard/tests/test_dev_server.py`
- `~/WinterGuard/tests/test_milestone_b.py`
- `~/WinterGuard/tests/test_phase4_persistence.py`

Baseline discovery 397/397. Focused acceptance 12/12. Initial full discovery and
project checks each had 409 passes and one 10 s persistence child timeout.
Both prior timeout cases passed three serial isolated repeats. A timed diagnostic
showed variability before first Python statement. Isolated only the two stdlib test
children from Python site startup with -S, retaining 10/20 s and all assertions.
Final discovery 410/410 (70.101 s), project checks 410/410 (75.457 s); four demos OK.
47 actual authenticated LAB exchanges, 12 raw bodies, 35 supporting responses,
20 schema subset matches. Restart, authorization and revocation checks passed.
Fresh flow with missing wall evidence left the original case OPEN. Disposable host
closed; original databases preserved. Synthetic only. No approved heater envelope,
accepted 2.3D frontend verification, account owner, region or cloud approvals.

Handoff: `~/WinterGuard/integration-artifacts/milestone-b/HANDOFF.md`.
ZIP `~/WinterGuard/integration-artifacts/WinterGuard-Milestone-B.zip` SHA-256
`f21416a11a1a6cdf02c723d6e2d3bbd4bbdb3ebd94e9b81dfa2ab92ad08a196b`. The ZIP contains evidence, not the uncommitted source.
Next: verify the ZIP, review the additive contract with the frontend owner, then
reproduce using private disposable state. Roll back only these local milestone
changes together, retaining existing development work and unrelated edits.

## 20 Dec 2026 — Local demo readiness

Branch `backend-phase-3`, `473d37735d649e0f73e0b181b77b0636a434430d` plus local changes.
`~/WinterGuard/backend/dev_server.py` and `~/WinterGuard/backend/dev_session.py` add
isolated in-memory LAB rehearsal and five rostered personas. Foreground playback:
`~/WinterGuard/backend/dev_rehearsal.py`. Six tests: `~/WinterGuard/tests/test_dev_rehearsal.py`.
Existing v2 interfaces and owner/worker gates retained. Freshness test clarified the
post-gap diagnostic hold. Real CLI start, tick, play, identity reads and reset passed.
First full run: one existing CLI timeout. Deferred optional roster loading; unchanged
test deadlines. Final discovery: 416/416 in 52.691 s. No public gateway verification:
source absent. No deployment. Next: `python -m backend.dev_server --rehearsal`, then
`python -m backend.dev_rehearsal status`. Stop the rehearsal host to discard only its
in-memory exercise. See `~/WinterGuard/DEMO_READINESS_REPORT.md` for evidence and limits.
