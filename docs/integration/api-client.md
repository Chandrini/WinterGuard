# Shared API client contract (`web/src/api/`)

For the operator dashboard (Saranya) and the twin. Do not add a second transport. Extend this file instead.
Backend contract owner: Sharan (`backend-phase-3`). This client only wraps the routes that exist; it never redefines them.

```ts
import { createClient, newOperationId, ApiError } from '../api/client'
import { backendFacility, twinAsset, LAB_LABEL } from '../api/assets'
const api = createClient(backendFacility('demo-landfill'))   // synthetic-regression-v1, label SYNTHETIC LAB
```

| Method | Route (under `/api/v2/synthetic-regression-v1/`) | Notes |
|---|---|---|
| `listCases(offset, limit)` | `GET cases/{offset}/{limit}` | `{items: Case[], next_offset}` |
| `getCase(id)` | `GET cases/{id}` | `{incident, actions, action_count}` |
| `act(id, action, body)` | `POST cases/{id}/{ack,inspect,propose,confirm,escalate,reassign}` | body typed per action, exactly as the backend requires (extra keys are refused) |
| `listTasks / getTask / taskAction` | `GET tasks/{o}/{l}`, `GET tasks/{id}`, `POST tasks/{id}/{accept,begin,submit,review,approve,return,reassign}` | worker/owner task path |
| `assessment(asset)`, `twin(target)`, `sector(id)`, `registry()`, `topology()` | `GET ...` | read-only evidence |
| `run(id)`, `interventions(runId)`, `compare(a, b)` | `GET runs/...` | advisory is REVIEW_ONLY |

Rules the client enforces:
* Every write carries `expected_version`; `operation_id` is generated if omitted. **Create one id per user intent** (`newOperationId()`) and pass it again when retrying the same intent.
* Errors throw `ApiError {status, code}`. `code` is the backend's reason (`STALE_VERSION`, `NOT_ASSIGNED`, `RECOVERY_UNPROVEN`, `REVIEW_CHANGED`, `INSPECTION_EXPIRED`, ...). Key UI on `code`.
* `confirm` only type-checks with `{decision: 'HUMAN_CONFIRM_CLOSURE', safe: true}`. Call it only from an explicit human confirmation step.
* Same-origin only. Locally the Vite proxy adds the backend session (see `dev-run.md`); on AWS the Cognito token goes in `X-WG-Auth` and the gateway adds the session. Browser code never handles a backend session.

## Saranya's 8 questions: status
| # | Question | Status |
|---|---|---|
| 1 | Owner/worker sessions | **Open (Sharan).** Dev proxy and AWS gateway both act as `demo-duty`. Hackathon fallback: duty `reassign`s the case to itself, labelled "single-operator demo, no two-person evidence". |
| 2 | `whoami` | **Open (Sharan).** No route; client deliberately has no `whoami`. |
| 3 | Exact case routes | **Answered for the dev server:** `/v2/synthetic-regression-v1/cases/...` works live (verified: `cases/0/20` → 200). Adding them to the schema's `x-routes` is Sharan's. |
| 4 | Inspection evidence IDs | **Open (Sharan).** Candidate: `twin/{target}` `observations`. |
| 5 | Corrective action record | **Open (Sharan).** |
| 6 | Fresh readings | **Open (Sharan).** Stream control stays out of the incident workspace (AWS gateway allows tick/resume/pause for the duty operator only via allow-list). |
| 7 | Live updates (SSE) | **Partly answered:** the Vite proxy injects the session server-side, so `EventSource('/api/v2/.../feed/...')` can work locally. The AWS gateway does not stream, so **poll `getCase`/`listCases` every 5–10 s** for the demo. |
| 8 | Proxy | **Done:** installed in `web/vite.config.ts` (C1), identical to Sharan's spec; live smoke 7/7. |
