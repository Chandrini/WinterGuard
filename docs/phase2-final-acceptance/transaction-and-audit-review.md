# Transaction, audit and delivery boundaries

**Scope:** one process, one cooperating in-memory store. `replay-transaction-matrix` in `docs/phase2-final-acceptance/evidence/run.json` reproduced the prior 55-case result. This is not a durable write-ahead log, cross-process transaction, or delivery acknowledgement.

## What is in each write

`backend/api.py:79–119` declares participating maps and error conversion. `backend/store.py:298–344` holds the lock, copies touched maps and restores old references, the active weather pointer and append-only tails on exceptions. Existing rows must be replaced, not changed in place. The audit append checks sequence, predecessor, event, actor, payload and hash. Full business storage is not evicted to create room. `backend/store.py:390–423` computes and verifies local chained records. The chain is not proof against privileged rewriting or removal of an unanchored tail.

| Request / boundary | State and required history |
|---|---|
| Synthetic observation | Stream, observation and sensor indexes, any opened incidents and notifications; REVIEWS_INVALIDATED blocks if needed, then INGEST_OBSERVATION. A recognized identical observation is a no-op. |
| Owner actions | Replace incident, stage operation key, append INCIDENT_ACK or INCIDENT_READY_FOR_REVIEW. |
| Reassignment | Replace owner and clear old review state, stage key and outbox notification, append INCIDENT_REASSIGN. |
| Weather | Episode record and pointer with WEATHER_DECLARE or WEATHER_CLEAR. |
| Forecast | Check duty before cache; compute under the separate simulation lock. Recheck duty, session and episode before run, report, cache and RUN_SIMULATION. Unaccepted physics can log SIMULATION_UNAVAILABLE without a saved result. Attempt charging is retained. |
| Session | Separate session-map checkpoint nested in store transaction, with SESSION_ISSUED or SESSION_REVOKED. Failures are separate bounded security events rather than successful business records. |

Replay keys can be staged before audit but remain behind the lock until completion; denial, stale state and failed publication do not reserve new successful keys. One subject's valid repeated incident operation is rejected with 409 REPLAY even if the arguments differ. A matching simulation request for the same duty subject returns stored history; conflicting parameters yield 409. Observation identity is a stream fact, not per-user. See `backend/api.py:333–478` and `backend/api.py:489–614`.

## Failure and concurrency evidence

Eleven operation classes were exercised under writer exceptions before and after append, silent no-append, interruption and exhausted capacity. All compared state reverted except documented simulation-attempt timestamps for five simulations. Audit integrity survived and subsequent legitimate operations succeeded. Concurrent acknowledgements produced one 200 and three 409 responses, one operation record, incident version 2 and one acknowledgement event. A partial two-event invalidation is covered separately by `tests/test_security_remediation.py:439–454`. Exception handling at every possible instruction, incomplete context-manager exit, external writers, outbox transport and host failure are not established.

## Intentional client loss, not an atomicity failure

The separate `final-barrier` case `drop_after_commit` stopped the client after the service selected 201 and before the reply was delivered. The trace recorded a server write exception, no client bytes, one observation, one incident, one outbox entry and one INGEST_OBSERVATION. The follow-up `duplicate_after_discard` returned 200 DUPLICATE_NOOP without state change. The two calls are an explicit reconciliation experiment, not a hidden transport retry. By contrast, rejected requests in the same harness left compared state unchanged. The observer compared attempts, observations, incidents, stream/sensor maps, audit history, security history, outbox, replay and run maps, sessions, lookup tables, roster, configuration, weather and compute lock. Sensitive session-table contents were not exported.

**Operational rule:** receiving no response cannot tell the caller whether work committed. Reconcile state according to the operation's contract. Atomic state changes do not imply exactly-once client-visible delivery.
