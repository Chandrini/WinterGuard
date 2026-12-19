# Resources and deployment readiness

**Not production-ready.** The demonstrated scope is an attended local loopback service with synthetic identities and observations. It provides no operational infrastructure or permission to deploy. The defaults below are limits on specific objects, not a proof of sustainable memory, throughput or denial-of-service resistance.

| Local control | Value and meaning | Where to verify |
|---|---|---|
| JSON acceptance | 65,536 raw/compact UTF-8 bytes, 16 container levels, 64 entries per collection, 1,024 values, 64-character keys, 1,024-character general strings; bounded integer magnitude and finite numbers | `backend/limits.py:5–94` |
| Domain limits | Identifiers 64; inspection reference 512; reason 500; at most 20 previous action IDs and 25 simulated steps | `contracts/api/v1/API.md` and route-specific checks |
| Socket behavior | 10 s server setting, 4 s test client. Ordinary body-read budget 10 s; unread close phase uses 0.5 s total and at most 131,072 bytes, chunks up to 8,192 bytes, 16 concurrent discard readers per server | `backend/api.py:38–42`, `backend/api.py:674–717` |
| Business retention | 10,000 observations, operations and incidents each; 20,000 outbox entries, 1,000 weather episodes; 100,000 audit records up to 8 KiB each by default | `backend/store.py:227–285`, `backend/store.py:390–409` |
| Identity and failure history | 512 sessions by default with purge on issuance. Separate retained chain of 2,048 failure records. After 30 denied decisions in a rolling 60 s per store, marker and aggregate suppression; not individual long-term history | `backend/store.py:133–221`, `backend/store.py:346–388` |
| Computation | 25 saved runs by default, 4 MiB combined run/report envelope, 5 attempts per duty subject per rolling 60 s with one computation lock | `backend/api.py:125–137`, `backend/api.py:527–613` |

The 16-slot gate does not bound all handler threads or header parsing. If busy, no discard wait is queued; delivery for that extra peer is best effort. Malformed or ambiguous framing is not drained as though its length were trustworthy. The ordinary payload and the discard envelope must not be added together as permitted JSON capacity. The deadline uses a monotonic clock; scheduler latency can extend elapsed wall time. No arbitrary sleep or transport retry is used.

`final-barrier` tested four simultaneous requests, not a load rating. The earlier small Python allocation study at `docs/phase2-remediation/SECURITY-F1-F3/adversarial-verification/aggregate-resource-review.md` was in-process, not RSS or aggregate HTTP throughput. The limited scope matters even after successful tests. No claim of validated socket exhaustion behavior, total memory limits or long-running capacity.

## Required before any deployment decision

- Real authenticated identity, protected credential lifecycle, TLS, MFA as required, revocable persistent sessions, role governance and monitored ingress. No public password authenticator currently exists. Do not use the synthetic registry as a deployment identity provider.
- Durable storage transactions, restart recovery, independently retained audit anchors, export/retention controls, reliable outbox and capacity recovery. Business audit exhaustion can also prevent a revocation write.
- Workload and fault qualification of connection handling, queues, time budgets and aggregate resources; recheck OS-specific behavior on target hosts. Support/monitoring, dependency management and formal deployment authorization remain separate.
- Instrument calibration, evidence acquisition and physical validation before facility use. No real control or autonomous sign-off.
