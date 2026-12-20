# WinterGuard · Demo readiness | 20 December 2026

**Scope:** private loopback software rehearsal on `backend-phase-3`, commit `473d37735d649e0f73e0b181b77b0636a434430d` plus local uncommitted changes. Run commands from `~/WinterGuard/`. Stop any existing development host before using its fixed ports. Run one player at a time. No real data, equipment commands, ML or automatic sign-off. No AWS calls or deployments.

**Evidence key:** VERIFIED = exercised directly or checked against the current files as specified. REPORTED = inherited from the handover, not proof. NOT VERIFIED = missing evidence, not a pass. Time-controlled tests use the actual loopback API with only the LAB clock advanced. The separate subprocess check uses real time.

## 1. Demo incident seeding

**Regression evidence.** REPORTED baseline 410/410. VERIFIED by `python -m unittest discover -s tests -v`: 416 distinct passes, 52.691 s, exit 0, including 410 existing and six new. The first full attempt had 415 passes and one timeout in the existing invalid-address CLI subprocess test. A standalone retry refused the address with exit 2 and empty stdout. Roster loading was deferred to explicit rehearsal requests, without changing the existing timeout or assertions. The cause of the timeout is not established. The final full run passed. The six focused tests in `~/WinterGuard/tests/test_dev_rehearsal.py` cover repeat seed, isolation, identities/sector access, stale recovery, a ten-frame controlled-clock run, reassignment and owner confirmation. Only the two development modules `~/WinterGuard/backend/dev_server.py` and `~/WinterGuard/backend/dev_session.py` plus the new client `~/WinterGuard/backend/dev_rehearsal.py` implement the changes. No shared permission, incident, monitoring or physics rules changed.

**Real-time subprocess evidence, VERIFIED before the final parser-only change:** in a disposable copy the actual host reported PAUSED frame 1 v6, resume RUNNING v7, manual tick frame 2 v8, pause v9, foreground `play --frames 1` PAUSED frame 3 v12. Flow timestamps advanced from 07:11:36Z to 07:11:57Z to 07:12:12Z. The same three case IDs remained. CLI-issued HTTP reads returned 200 and case counts 3, 2 and 1 for duty, gas A and gas B respectively; each worker received 200 and an empty pre-assignment task list. Two clean shutdowns, three new cases on restart, no rehearsal database files or leftover control descriptor. Both original persistent database hashes remained unchanged. The final parser was exercised again through the full suite; a second real-time ten-frame demo was not performed.

**VERIFIED — isolated seeded LAB.** Start this in terminal A and leave it open:

```powershell
python -m backend.dev_server --rehearsal
```

In terminal B, run the following before playing any recovery frames:

```powershell
python -m backend.dev_rehearsal status
```

This is a new opt-in development mode, not a production seed endpoint. It opens the LAB HTTP listener on `http://127.0.0.1:8765`, and the private development control listener on `127.0.0.1:8767`. It does not construct the archive instance or bind 8766. The store is in memory. The ordinary persistent mode, databases and the ordinary 16-channel profile are separate. Use this **seven-channel** exercise for incidents, not for forecasts that require the original inputs.

Server startup registers seven virtual channels, creates the `winter` stream, starts it, marks `wall-b` missing, emits one frame, clears that fault for future frames, then pauses. The normal monitoring service opens cases from the trigger evidence. The seed checks LAB scope and the synthetic facility, commits atomically, uses stable operation IDs and returns without writing when `winter` already exists. The three distinct assets avoid the existing one-active-case-per-asset rule. No direct case insertion, sensor overwrite or weather declaration.

**Expected API results, VERIFIED:** all v2 paths below are relative to `/v2/synthetic-regression-v1/`. Startup uses the authorized in-process v2 service; the separate status command reads the results over HTTP. `POST virtual`, `POST streams`, and the stream `start`, first `fault`, `tick`, clearing `fault`, `pause` each require 201 on the initial seed. `GET streams/winter` returns HTTP 200; selected fields are `id: winter`, `state: PAUSED`, `version: 6`, `speed: 4`, `samples: 80`, `provenance: SIMULATED`, scenario `SIMULATED-three-cases`, one count per channel. `GET cases/0/20` returns 200 with three `items`. The CLI combines data into one JSON view with `provenance`, `state`, `count`, `cases`, `due`, `readings` and `version`; it does not print the bearer.

| SIMULATED exercise | Case asset and owner | Initial evidence from GET assessment/{asset} (200) | Case status |
|---|---|---|---|
| Suspected freezing / reduced flow | `branch-a` · `demo-gas-A` | `flow` 0.005 m³/s dry actual and `wall` 270 K. Other causes remain possible. | WATCH / OPEN v1 |
| Blower suction loss | `blower` · `demo-gas-A` | `blower_state` 0 running feedback and `blower-gauge` 0 Pa gauge. Explicit synthetic off/no-vacuum boundary, not missing input. | WATCH / OPEN v1 |
| Sensor failure | `branch-b` · `demo-gas-B` | `wall-b` null. The source is SIMULATED; the unavailable value remains UNAVAILABLE. | UNCERTAIN / OPEN v1 |

Each case has `synthetic_fixture: true`. The SIMULATED label belongs on the exercise, not an assertion that raw incident records have an extra provenance field. Use `incident_id` from the response and `asset_id` for binding, not fixed IDs, array position or inferred root causes. The labels above are demo interpretations, not new diagnoses. No ice is confirmed. Keep REAL, DERIVED, ASSUMED, GENERATED and SIMULATED distinct. Do not convert UNKNOWN/UNAVAILABLE or null to zero. Startup evidence ages, so check immediately; original incident actions remain historical after subsequent samples.

**VERIFIED reset:** repeated seed on the same instance leaves all three IDs unchanged. Status reads are not seeds. For a clean exercise, stop terminal A with Ctrl+C and run the original rehearsal command again. A second launch creates three new IDs, never a cumulative list. The old exercise and its sessions are discarded. Preserve any needed demonstration notes before stopping. Do not delete, copy or reset any persistent database. Do not run both hosts concurrently.

## 2. Demo authentication and authorized workflow

**REPORTED:** five existing demo identities. **VERIFIED:** each received a local development session via the opted-in rehearsal mechanism and successfully read its allowed HTTP route. `--rehearsal-user` accepts named LAB principals only. No password login, identity provider, browser login page or proof of different people is implied. Anyone with access to this private demo environment can select a synthetic persona. Use only on a trusted single-user machine. This mechanism is not production authentication or independently verified separation of human identities.

| User | Roster | VERIFIED behavior |
|---|---|---|
| `demo-duty` | supervision A and B | Three cases; streams and task assignment/reassignment. Cannot acknowledge or confirm the case owned by gas A. |
| `demo-gas-A` | gas A | Two cases; Branch A owner acknowledgement, evidence review, approval, proposal and explicit confirmation. No stream administration. |
| `demo-gas-B` | gas B | One case; Branch B owner. Denied Branch A detail and confirmation, and stream access. |
| `demo-mechanical-A` | mechanical A | Eligible assigned worker. Accepts, loses task access after reassignment. No gas case list, stream administration or owner confirmation. |
| `demo-thermal-A` | thermal A | Eligible replacement worker. Accepts, begins and submits inspection evidence. No gas case list, stream administration or owner confirmation. |

Use the official CLI on the same machine in a private PowerShell session. Example for the gas A owner; replace the user with any **one** roster name from the table for a separate session. Stop the frontend proxy before changing roles. Never print, persist or paste a bearer, or put it in browser code, URLs or logs.

```powershell
$env:WG_DEV_TARGET = 'lab'
$env:WG_DEV_TOKEN = python -m backend.dev_session --rehearsal-user demo-gas-A
if ($LASTEXITCODE -ne 0 -or -not $env:WG_DEV_TOKEN) { throw 'No rehearsal session' }
```

Use only an approved private server-side client. The existing local proxy proposal is documented in `~/WinterGuard/docs/frontend-development.md`; browser wiring is **NOT VERIFIED**. Revoke each session through authenticated `POST /v1/sessions/revoke` with `{}` (200; subsequent use 401). Clear the server-side shell variables with `Remove-Item Env:WG_DEV_TOKEN, Env:WG_DEV_TARGET -ErrorAction SilentlyContinue`. Reissue after expiry (configured default 900 s), revocation or restart. The plain `python -m backend.dev_session` targets the ordinary duty-only host, not the rehearsal. Ordinary hosts reject rehearsal issuance. No account switching by HTTP header claims. Do not proxy control port 8767 or serve the private state folder.

**VERIFIED — Branch A workflow via private local sessions and real HTTP, test clock.** Every POST below uses a new `operation_id` and the current `expected_version` for that resource. Normal mutation result is 201. Retrieve `C` from `cases/0/20` and `T` from the task receipt. Versions below are for the tested sequence only. The simulation runner never submits a task or confirms a case. Explicit owner decisions in the regression test are simulated human-principal requests, not real inspection sign-off.

1. Gas A owner: `POST cases/{C}/ack` v1 → ACKNOWLEDGED v2. Duty cannot acknowledge on the owner’s behalf.
2. Duty: `POST tasks` with case C, `worker=demo-mechanical-A`, `due=null`, expected case v2 → ASSIGNED task v1. Mechanical worker: `POST tasks/{T}/accept` v1 → ACCEPTED v2.
3. Duty: `POST tasks/{T}/reassign` v2 with `worker=demo-thermal-A`, `reason_ref=demo` → ASSIGNED v3. Previous worker loses access (403). Thermal worker: `accept` v3 and `begin` v4 on that task → IN_PROGRESS v5.
4. Advance ten new 15 s frames without gaps and pause. Verify valid signals and no conflicts. The measured recovery policy separately requires a 120 s clean window after opening, at least two valid samples per required channel (pressure, flow, wall, level), ≤60 s gaps, ≤5 s synchronization and fresh, consistent evidence. A new sample is not sufficient by itself.
5. The assigned worker reads `GET tasks/{T}` → `current_evidence`. `POST tasks/{T}/submit` v5 with actual current measurement IDs, UTC inspection time, safety decision, note, evidence metadata, form answers and readings. The exercise test uses the existing SIMULATED `visit` fixture, verified UTF-8 field-note hash and all three checklist answers. Do not pre-fill safety or substitute simulated evidence in a real workflow.
6. Gas A owner: `review` v6 then `approve` v7 with `case_version=2` on the task → task COMPLETED, case INSPECTED v3. `POST cases/{C}/propose` v3 with `resolution=demo` → READY_FOR_REVIEW v4. This is the software stop point.
7. **Only after an explicit human decision** may the same current authorized owner send `POST cases/{C}/confirm` v4, `decision=HUMAN_CONFIRM_CLOSURE`, `safe=true`. The test observed 403 for duty, both workers and gas B, then CLOSED for the owner. Revalidate freshness, unchanged evidence and inspection time: the 60 s limit applies to worker inspection at approval and owner inspection at review/confirmation. Do not advance between inspection approval and confirmation. If timing is missed, refresh the records and repeat required evidence/review; never override a hold. Unsafe access stays open and escalates.

**NOT VERIFIED:** browser workflow, independent human identity proof and full closure of the blower or branch B cases. Those two are alarm/troubleshooting examples, not closure demonstrations: they lack the full four-channel recovery set. No SINGLE-OPERATOR DEMO fallback was added. The distinct worker and owner requirements remain intact.

## 3. LAB playback and freshness

**REPORTED and VERIFIED:** ordinary local development starts with one paused `winter` sample. The rehearsal also starts paused after one tick. Resume is a state transition only, not a continuously running scheduler. There is no background feeder in either launch command. The optional cooperative player in `~/WinterGuard/backend/phase4/streams.py` is not started here.

**Rehearsal commands** (terminal B). Pick a single path. Each command gets a temporary duty session and revokes it on exit. `status` reports cases and channel timestamps without ticking. No pasted bearer required.

```powershell
python -m backend.dev_rehearsal status
python -m backend.dev_rehearsal resume
# Wait until the reported UTC due time, then:
python -m backend.dev_rehearsal tick
python -m backend.dev_rehearsal pause
```

Or, from a fresh three-case rehearsal, use the foreground player, which resumes if paused, waits for the server's due timestamps, advances a bounded number of frames and pauses on normal completion:

```powershell
python -m backend.dev_rehearsal play --frames 10
python -m backend.dev_rehearsal status
```

No separate daemon or automatic closure. One frame per due tick, no catch-up fabrication. The rehearsal uses 4× speed (15 s between samples), 80 total frames including the seed and a 1–20 frame foreground limit per command. Ten further samples take approximately 150 s from the seed if started promptly. Use the server's `due`, not assumed exact wall-clock duration. Start early enough to avoid an initial stale gap. Keep this command running in the foreground, not concurrently with manual ticking.

**Manual API equivalents** for a current duty session: `GET streams/winter` (200), then POST `streams/winter/resume` and `streams/winter/pause` with the current `expected_version` and fresh `operation_id`. POST `streams/winter/tick` with a fresh `operation_id` only. Success 201. An early tick gives 409 `NOT_DUE`; re-read `due` and wait. The seeded stream is already started, so do not send another `start`. The persistent ordinary LAB uses the original 1× cadence (60 s) and 20-frame plan, not these opt-in CLI controls.

**VERIFIED with controlled UTC:** compare assessment `at` against each `observed_at` and examine `health`, `quality`, `value`, `missing` and `inconsistencies`. Use assessment time as the reference; 90 s is included, 91 s becomes STALE. A new valid packet after a gap may have a current timestamp yet remain DIAGNOSTIC_HOLD. A first version of the new test incorrectly expected immediate VALID. The corrected test asserts the hold and then VALID after eight more 15 s intervals. The diagnostic rule requires at least three distinct usable observations spanning 120 s, independent of case closure. Never clear a hold manually or replace missing values with zero.

If stalled, use `status`. PAUSED: resume or play. RUNNING with no changes: issue a due tick or use play. Recheck versions on 409, reissue the correct identity on expiry, and stop on permission errors. If interrupted, verify state and pause if needed. For exhausted frames, expired calibration (configured 7200 s), lost rehearsal state or a clean next demo, stop and relaunch the rehearsal host. Do not assume a restart of the ordinary persistent server reseeds or recalibrates it. Exhaustion and a two-hour calibration wait were **NOT VERIFIED** in real time.

## 4. AWS gateway security and deployment decision

**NO-GO for public exposure. NOT VERIFIED as a deployment.** The requested `~/WinterGuard/deploy/aws/gateway.py` is absent. VERIFIED by checking this checkout, `git ls-files deploy`, locally reachable Git history for that path and the supplied source archive member list. No corresponding gateway deployment scripts were present in the tracked deployment tree. No external branch was fetched. There is no grounded way to identify that gateway’s dependencies, production auth, network policy or effective configuration from this material. The development host is not a replacement gateway. No deployment, account access, public exposure, live requests to cloud infrastructure or credentials review took place.

The ranks below are **release priorities for missing assurance**, not discovered vulnerabilities or proof that a hypothetical implementation is insecure. There are no verified CRITICAL/HIGH implementation findings against absent code. A public go-ahead requires affirmative evidence; missing evidence is not a pass.

| Priority | Evidence status and scope | Required defensive action before release |
|---|---|---|
| CRITICAL | NOT VERIFIED — production authentication, authorization, principal provenance and route coverage. Gateway source, identity configuration and deployment template unavailable. | Require trusted human identities, least privilege, server-side facility, sector, task, ownership and current-role checks on every operation. Preserve explicit confirmation. Require separate evidence for archive read-only enforcement. |
| CRITICAL | VERIFIED local-only design in `~/WinterGuard/backend/dev_server.py` and `~/WinterGuard/backend/dev_session.py`; NOT VERIFIED deployment exclusion. | Exclude development hosts, all persona selection, simulated issuance and private control from production packaging and routing. Never publish, tunnel or reverse-proxy port 8767. No development HTTP server or bearer bootstrap in a deployed stack. |
| HIGH | NOT VERIFIED — public/private bindings, edge routes, allowed origins, TLS and reverse-proxy trust. No deployed routing/configuration supplied. | Require private origins, an approved HTTPS edge, trusted proxy boundaries, explicit origin and method allowlists, narrowly scoped CORS, and no direct public backend listener. Do not carry the local Vite proxy into production. |
| HIGH | NOT VERIFIED — production sessions, revocation, identity provider, secrets, environment injection and logging. Local sessions and revocation were exercised only. | Use managed identity and secret storage, limited lifetimes, rotation, revocation and server-only configuration. Keep tokens out of URLs, browser builds, logs and error bodies. Provide redacted configuration evidence, not secret values. |
| HIGH | NOT VERIFIED — gateway request validation and overload limits. | Require route/method allowlists, content and size constraints, schema and version checks, bounded concurrency, timeouts and rate limits. Validate authorization at the application as well as the edge. |
| MEDIUM | NOT VERIFIED — gateway exception translation, access/audit logs and operational response. | Use sanitized errors, correlation IDs, access-controlled audit trails, redaction and retention controls; verify ownership and alert handling. |
| LOW | NOT VERIFIED — gateway version, maintainers and deployment runbook. | Supply exact revision, entry point, dependency lock, reviewed infrastructure and rollback owner. Keep development and release instructions separate. |

Needed from the gateway owner: the actual source revision, referenced modules, route/deployment manifests and redacted identity/ingress policy. Keep the gateway private and unapproved pending independent review and environment-specific evidence. Do not send keys or session material.
