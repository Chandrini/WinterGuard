# Frontend handoff — local cumulative backend

Use the complete **integrated** checkout, not the base commit alone. Older copied reports reference the candidate workspaces, historical test counts and private evidence. Those are historical labels, not paths to run here. Resolve source paths against this checkout; do not recreate private manifests. See [rights and release holds](third-party-scientific-sources.md).

## Run and connect

From the repository root with CPython 3.12.6, SQLite and timezone data for America/Los_Angeles (tested Windows with SQLite 3.45.3 and tzdata 2026.3):

```powershell
$env:PYTHONDONTWRITEBYTECODE = '1'
$env:PYTHONUTF8 = '1'
python tools/check.py
python -m unittest discover -s tests -v
python -m backend.demo
python -m backend.phase3.demo
python -m backend.phase4.demo
```

These demos exit. The last is a disposable simulated winter exercise with HTTP, finite SSE and SQLite reopen; its scripted owner is not real human approval. See [exercise chronology](phase4/phase4-demo-runbook.md), **not** its historical directory/manifest instructions. No permanent listener or browser login is installed.

For an interactive, empty, in-memory LAB server, run `python` from the root, paste the following and **keep the interpreter open**. It uses real UTC for scheduling instead of the fixed script clock, not real sensor data.

```python
from datetime import datetime, timezone
from threading import Thread
from backend import create_http_server
from backend.phase4.demo import laboratory, DUTY, profiles, plan
api, clock = laboratory(clock=lambda: datetime.now(timezone.utc))
server = create_http_server(api, host='127.0.0.1', port=0)
token, session = api.store.sessions.issue(DUTY)
thread = Thread(target=server.serve_forever, daemon=True)
thread.start()
base = 'http://127.0.0.1:' + str(server.server_address[1])
print(base, '/' + api.base)
```

Use the printed `http://127.0.0.1:<port>` and `/v2/synthetic-regression-v1/`. The trusted local process holds `token` for the duty fixture. Use a private development proxy that attaches `Authorization: Bearer <issued token>` server-side, or a local in-process HTTP client. Never commit, log, put in URLs or ship tokens in browser bundles. No HTTP issuance/login, TLS or cross-origin browser setup is provided. Provision separate approved role sessions in the trusted fixture using `api.store.sessions.issue(subject)`; the duty token is not a worker or case-owner substitute. See [role fixtures and request sequence](../backend/phase4/demo.py). Self-revoke via **POST** `/v1/sessions/revoke` with JSON `{}`. Reissue after restart. Stop in the interpreter:

```python
server.shutdown()
server.server_close()
thread.join()
api.store.close()
```

## Wire contract

- GET with no body. POST UTF-8 `application/json`, accurate Content-Length, no transfer encoding, 65,536-byte limit. No query parameters. Use UTC whole seconds. Send fresh, principal-scoped `operation_id` on every v2 POST and current `expected_version` where specified. Reconcile after a lost reply by reading history. Idempotent writes may return the original 200 receipt; task and case actions can return 409 on repeat. A 201 does not imply every row was valid or a simulation completed. Handle `code` and `error`, 401/403, 409, 413/422, 429 and storage failures explicitly. Do not assume a forbidden resource exists.
- [v1 reference](../contracts/api/v1/API.md) · [requests](../contracts/api/v1/fixtures.json) · [replies](../contracts/api/v1/response-examples.json). `GET /v1/facilities/hansville`, `POST /v1/observations`, `GET /v1/incidents/{id}` and POST `ack`, `review`, `reassign` under that incident. No generic v1 close. Duty declares an episode with `POST /v1/weather`, runs `POST /v1/simulations` and reads `GET /v1/reports/{id}`.
- [v2 core](phase3/API-contracts.md) · [examples](../contracts/api/v2/examples.json) · [requests](../contracts/api/v2/requests.v2.schema.json) · [responses](../contracts/api/v2/responses.v2.schema.json). Below, routes are relative to the printed facility prefix. GET `registry`, `topology`, `assessment/{asset}`, `history/{asset}/{stream}/{offset}/{limit}`. POST `measurements` or `batches`. Read each row's provenance and quality. Use `next_offset`, page size 1–50 where paginated.
- [v2 operations](phase4/phase4-api-contracts.md) · [route map and named definitions](../contracts/api/v2/operations.v2.schema.json) · [61 examples](../contracts/api/v2/operations.examples.json). Example IDs are not portable. Use the route-specific definitions rather than the union. Examples and tests exercise a subset of JSON Schema, not every keyword.

## LAB workflow

1. As duty, POST `virtual` with `sensors` from `profiles()`, POST `streams` with `plan(specs)` and a separate operation ID per write. POST `streams/winter/start` with the returned version. Start alone does not generate data. POST `streams/winter/tick` for due samples, or use the bounded [Playback](../backend/phase4/streams.py) service. Pause, resume, fault and stop are stream-owner commands. GET `diagnostics/flow` and `twin/branch-a`.
2. With an active v1 weather episode POST `snapshots`, then `runs` with the returned snapshot reference or supported `current` state. POST `runs/{id}/start`, GET `runs/{id}` for terminal status; render FAILED or UNAVAILABLE and reasons. Compare via GET `runs/{id}/compare/{other}` and `runs/{id}/interventions`. The synthetic network supports S0–S5. An imposed restriction is not proof of ice. No automatic intervention approval.
3. GET `cases/0/20`. Assigned owner POSTs `cases/{id}/ack`. Duty POSTs `tasks` with case, worker, due and case version. Read `tasks/{id}`; assigned worker POSTs `accept`, `begin`, `submit` beneath it. Supply current evidence and metadata, not binary uploads. Owner `review` then `return` or `approve` with case version. Form-bound assets reject direct inspection. Recovery needs qualifying stable signals, case `propose`, then separate authorized `confirm` with `safe: true` and `decision: HUMAN_CONFIRM_CLOSURE`. Never auto-confirm from the UI.
4. GET `events/0/50`; persist the returned exclusive `cursor` after processing. GET `feed/{cursor}` with the same bearer using a fetch-based SSE reader, not unauthenticated native EventSource. Parse complete UTF-8 frames and deduplicate by event ID. Up to 25 frames per response; an idle comment-only page is normal. Reconnect after EOF using the last processed ID; one `Last-Event-ID` overrides the path. Respect 429 and back off. On a no-longer-visible cursor, recheck access before resync from 0. Duty can GET `audit/0/50`.

LAB readings are SIMULATED, even on the live processing stream. Do not combine v1 incidents with v2 cases. No full Hansville network, live broker, field calibration, equipment control or production identity system. SQLite persistence is local single-writer checkpointing; the interactive example is ephemeral. Never use the synthetic registry to make field decisions.
