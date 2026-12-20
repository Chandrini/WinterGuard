# Persistence, restart and operational limits

**WinterGuard · Phase 4** &nbsp; / &nbsp; Backend candidate · local only · 19 December 2026

**COMPLETE for the tested local single-writer repository.** Multi-process correctness, power-loss certification, encrypted backups, replicated recovery and production operations are not established. No dependency installation, service, cloud or deployed database change was necessary. CPython 3.12.6 includes the tested SQLite 3.45.3 adapter. `:memory:` is explicitly disposable; give `OperationsStore` a file path for restart persistence.

## Schema and migration

`backend/phase4/storage.py:30:127` specializes the previous `DevelopmentStore`, preserving the existing map and replace-only transaction interface. The first open of a blank SQLite database creates schema version 1. Existing unknown tables, unsupported versions, different configuration, incomplete section lists, checksum mismatches and failed audit verification stop initialization. No implicit conversion of historical in-memory data or edits to an earlier database.

| Table | Columns | Meaning |
|---|---|---|
| `wg_version` | singleton primary key, schema_id, generation, config, checksum | Single generation marker and the trusted site, graph, initial sensors, parameters, options, form, policy, retention and event-limit configuration. The same definitions must be provided on reopen. |
| `wg_sections` | name primary key, payload BLOB | Typed JSON maps preserving tuples, datetimes and a whitelist of application records. No executable deserialization. |

| Checkpoint group | Section keys |
|---|---|
| Inherited v2 | `observations`, `events`, `slots`, `imports`, `cases`, `actions`, `studies`, `operation_ids` |
| Operations | `virtual`, `streams`, `frames`, `generated`, `diagnostics`, `diagnostic_history`, `risk_log`, `snapshots`, `runs`, `tasks`, `submissions`, `timeline`, `task_changes` |
| Legacy v1 | `incidents`, `weather_episodes`, `seen_observations`, `latest_by_stream`, `latest_by_sensor`, `simulation_runs`, `reports`, `sim_idempotency`, `simulation_times`, `active_weather_id` |
| Audit and notification | `audit_log`, `outbox`, `security_log`, `security_anchor`, `security_evictions`, `suppressed_failures` |

The operation ledger is principal-scoped and shared with inherited commands. `events` is the canonical ingestion identity index; `timeline` is the ordered delivery journal. `virtual` stores additions to the trusted registry. The local simulation index and run reports survive restart. Sessions, bearer material, active threads, subscriber sockets and v2 in-process rate counters are not restored. The local negative-authentication event chain is separate from successful business audit. Denial of a roster issuance does not create a successful session.

## Commit and failure boundary

- A reentrant lock serializes application reads and writes. Business changes, their associated event(s), outbox items, idempotency receipt(s) and hash-verified audit append(s) are checked before publishing. A generation-checked `BEGIN IMMEDIATE` transaction replaces the bounded typed checkpoint. SQLite uses `synchronous=FULL` and a two-second busy timeout. Readers waiting for SSE are notified after commit. A stale writer cannot replace a later generation; this is a guard, **not** a distributed locking solution.
- A failed SQL write rolls back SQLite, restores affected maps, session indexes, active weather and list tails and returns a structured failure. Denial history may be recorded separately. Rate accounting is not a business mutation. If the repository becomes unavailable, stop serving and reopen a verified generation before attempting further work. A lost network response is ambiguous; check the authorized receipt and current status. Sending the same key is not a distributed exactly-once protocol.
- On reopen, checksum, configuration and both chain verifiers run before service. Running streams become PAUSED. Claimed unfinished runs become INTERRUPTED. No scheduled work resumes on its own. Recovery notices have up to 144 extra journal positions reserved for the maximum retained job set. Full checkpoint, unavailable disk space or audit exhaustion can still prevent a safe recovery transaction; fail closed and restore under operator control. No normal write may use that journal reserve.
- The application serializes **all** sections for a checkpoint. Work therefore grows with stored history; this favors local correctness and reuse over throughput. There is no claim that every individual limit is reachable simultaneously. A long solver has separate atomic claim and publication stages, as described in `docs/phase4/phase4-digital-twin-orchestration.md`.

## Capacity and retention

| Default bound | Scope |
|---|---|
| 32 MiB | Total encoded section payloads; not total SQLite disk footprint, journal size, RAM or backups. |
| 10,000 / 2,000 / 128 | v2 observations / import receipts including live batches / Phase 3 studies. |
| 1,000 / 5,000 / 512 / 5,000 | v2 cases / case actions / tasks / task changes. |
| 20,000 / 40,000 / 2,048 | Delivery events / diagnostic history / playback frames. |
| 128 each / 512 KiB each | Snapshot and managed-run counts / frozen snapshot and serialized solver result. |
| 10,000 / 100,000 / 20,000 | Operation identities / business audit entries / outbox rows, before aggregate checkpoint limit. |
| 512 / 2,048 | Local session slots / bounded separate security records with retention anchor and suppression. |
| 16 / 8 / 1 / 1 | Phase 4 HTTP handlers / finite SSE readers / player / active managed solve per store. |

No silent deletion to make room for new telemetry. At capacity, stop controlled work, record the decision, export a verified backup, then authorize a distinct database epoch. Do not rotate away unresolved cases or discard required audit. The bounded negative-event chain is the specific exception. Business and listener limits do not establish fleet-scale storage, throughput or total host resource bounds.

## Backup, verification and rollback

1. Quiesce the local writer. Use `store.backup(new_path)` on the open file-backed instance; a preexisting destination is refused. The SQLite backup API and integrity check are used under the lock. No periodic backup service is assumed. Treat a failed backup as incomplete. Do not expose snapshots as a download endpoint.
2. Protect the backup, code/fixture version and exact trusted configuration separately. Restore into a **new** restricted local path with the same composition root. Open it, verify both chains and compare expected generation, latest events, measurements and outstanding reviews. Reissue local sessions deliberately. Review any PAUSED/INTERRUPTED work. Retain the original. Never reuse an old database concurrently or as an implicit cross-site import.
3. Rollback of this candidate is by stopping its processes, preserving its evidence/database and running the untouched source copy for prior functions. The old service does not understand this checkpoint. Future schema migrations require versioned export, restore rehearsal, explicit conversion and owner approval. Encryption, key custody, remote audit anchoring, RPO/RTO targets, disk monitoring and independent restore testing remain deployment requirements.

**Evidence:** `tests/test_phase4_persistence.py` covers reopen, new-process read, backup, stale-writer rejection, decline at capacity, interruption between claim/publication, SQL failure after writes, idempotent retry and integrity checks. Commands 32–33 and 37 demonstrate event and audit continuity. These do not emulate a pulled power supply, media failure or arbitrary filesystem semantics.

---

[Run the local demonstration](phase4-demo-runbook.md). Historical execution records are local only.
