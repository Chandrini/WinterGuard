# WinterGuard: integration status and AWS deployment handover

Written Dec 20, 2026 by Claude for the next assistant (ChatGPT/Codex), who owns the AWS deployment from here.
Deadline: midnight IST tonight (18:30 UTC). **Claude has NOT deployed anything to AWS.**

## 1. Project and hard rules
WinterGuard (team redshift, AWS Winter Hacks 2026) predicts and explains cold-weather failures in landfill gas
collection (condensate freezing, blockages, vacuum loss, false recovery) with a physics-only digital twin (no ML),
a 3D landfill/pipeline view, a SYNTHETIC LAB backend, and an operator dashboard.
Repo: https://github.com/Chandrini/WinterGuard (public). Deploy branch: **`integration/b-baseline`**. Never touch `main`.

Rules: physics only; never fabricate readings or results; keep the Hansville archive, synthetic LAB and teaching
scenarios separate (the archive is NOT exposed on AWS); incidents never auto-close; never hardcode or share
credentials/tokens; free-tier resources only; ask the team before anything billable beyond the planned stack.

## 2. Code state
* `integration/b-baseline` on GitHub = the verified implementation (see §3). The final commit adds the
  "Simulated replay" labels on incidents and this handover at `docs/integration/HANDOVER-AWS.md`.
* Previous commit a0b8e5d (tree e9659793) = forecast panel cleanup + test timeouts, on top of 542abc0 (backend
  ce43771 rehearsal merge).

## 3. What was verified on the Windows laptop (real runs)
| Check | Result |
|---|---|
| Backend unit tests | `python -m unittest discover -s tests` → **416/416 OK** (Python 3.14) |
| Gateway tests | `python -m unittest deploy.aws.test_gateway` → **8/8 OK** |
| Production build | `cd web; npm ci; npm run build` (= `tsc --noEmit && vite build`) → OK. Only a chunk-size warning. No `localhost`/`127.0.0.1`/`:8765` in `web/dist/assets/*.js`. |
| Browser tests | Full Playwright suite: see §3a. |
| Live browser check on the real backend | Real `backend.dev_server` + Vite dev proxy. Winnipeg → demo-duty → Declare extreme weather (`POST /v1/weather` 201) → Collect fresh LAB readings → 4 sensors HEALTHY after ~2 min → Run for branch-a → `runs`, `runs/{id}/start`, `runs/{id}`, `runs/{a}/compare/{b}`, `runs/{id}/interventions` all 200/201 → "Cold forcing on branch-a: MORE ICE (+0.884 kg ice)", 10-step charts, 3 interventions, "Human approval NOT GRANTED". Digital twin opens from the incident; "False recovery detection" storyline works; Recovery monitor keeps incidents OPEN. Screenshots in `/mnt/project-files/aws-no-cloudshell/live-check/`. |
| AWS account probe | 15/15 PASS in ap-southeast-2 incl. EC2 t3.micro dry run (see §7). |

Expected console noise: `POST …/streams/winter/tick` → 409 when the next synthetic sample is not due; the UI shows
"not due yet". Not a bug.

### 3a. Playwright on Windows
* Full suite on the pushed baseline a0b8e5d: **55/56 passed** (17.6 min). The 1 failure was
  `tests/aws.spec.ts` "deployed onboarding…": a 45 s timeout while the WebGL globe renders on CPU-only Chromium.
* Fixed in the final commit (`test.setTimeout(120_000)`, same as the other onboarding specs), plus two app changes (§2a).
  After rebuilding: `aws.spec`, `operator.spec`, `ui-fixes.spec`, `weather-forecast.spec`, `secrets.spec` → **17/17 passed**.

### 2a. Changes in the final commit (on top of a0b8e5d)
* `web/src/operator/Dashboard.tsx`, `operator.css`: "Simulated replay" tag on incident lists and the incident record.
* `web/src/operator/Forecast.tsx`: **bug fix.** The backend keeps the active weather declaration (persisted SQLite) and refuses a
  second declare (`409 WEATHER_ALREADY_ACTIVE`); after a reload/new login the duty supervisor was stuck. The browser now remembers
  the event id it declared (localStorage key `wg-weather-event`, not a secret) and resumes it (backend answers `ALREADY_DECLARED`).
  A declaration made from a *different* browser still blocks: end it there, or on a local machine restart with a fresh
  `instance/winterguard-dev` folder. On AWS the EC2 SQLite persists, so always end the declaration after a rehearsal.
* `web/tests/aws.spec.ts`: 120 s timeout. `docs/integration/HANDOVER-AWS.md`: this file.

## 4. Which features use the real backend and which use local data
| Feature | Source | Files | Backend endpoints (browser path → backend) |
|---|---|---|---|
| Extreme-weather declaration (duty only) | **Real backend** | `web/src/operator/Forecast.tsx`, `web/src/api/client.ts` (`weather`) | `POST /api/v1/weather` |
| LAB parameter sets | **Real backend** | Forecast.tsx (`parameters`) | `GET /api/v2/synthetic-regression-v1/parameters` |
| Fresh LAB sensor feed (SIMULATED provenance) | **Real backend** | Forecast.tsx (`streams`, `streamAction`, `tick`) | `GET …/streams/0/20`, `POST …/streams/{id}/resume|pause|tick` |
| Sensor health chips (HEALTHY/SUSPECT) | **Real backend** | Forecast.tsx (`twin`) | `GET …/twin/{asset}` |
| Physics forecast (baseline vs cold forcing) | **Real backend** solver | Forecast.tsx, `ForecastChart.tsx` | `POST …/runs`, `POST …/runs/{id}/start`, `GET …/runs/{id}` |
| Run comparison | **Real backend** | Forecast.tsx (`compare`) | `GET …/runs/{a}/compare/{b}` |
| Intervention comparison + approval status | **Real backend** | Forecast.tsx (`interventions`) | `GET …/runs/{id}/interventions` |
| Cognito sign-in (AWS only) | Cognito + `/wg-config.json` | `web/src/api/auth.ts`, `web/src/operator/Onboarding.jsx` | Cognito `InitiateAuth`; token sent only as `X-WG-Auth` |
| Operator incidents, alerts, notifications, acknowledgement, recovery monitor, incident history | **Local replay (SIMULATED)**, labelled "Simulated replay" | `web/src/operator/Dashboard.tsx`, `web/src/operator/replay.json` | none |
| Overview metrics (header pressure, branch A snapshot, workload) | Local synthetic replay/snapshot | `web/src/operator/Metrics.tsx` | none |
| Digital twin 3D view, playback, storylines, cross-sections | **In-browser physics solver** (synthetic network, no backend) | `web/src/digital-twin/**`, `web/src/landfill/**` | none |
| Location weather on the globe | Open-Meteo, called from the browser | `web/src/operator/Locate.jsx` | `api.open-meteo.com`, `geocoding-api.open-meteo.com` (external, no key) |

## 5. Remaining `/cases` integration (not built; dashboard is Saranya's area)
The dashboard incident workflow still uses `replay.json`. To move it onto the backend:
* Client is ready in `web/src/api/client.ts`: `listCases/cases`, `getCase/caseById`, `act(id, action, body)`,
  `listTasks`, `getTask`, `taskAction`. Exact bodies are typed in `CaseBody` (from `backend/phase3/incidents.py`):
  `ack {expected_version}`, `inspect {expected_version, reference, safe, evidence[]}`, `propose {expected_version, resolution}`,
  `confirm {expected_version, decision:'HUMAN_CONFIRM_CLOSURE', safe:true}`, `escalate {expected_version, reason_ref}`,
  `reassign {expected_version, owner, reason_ref}`. Every write also carries an `operation_id` (generated).
* Endpoints: `GET /api/v2/synthetic-regression-v1/cases/{offset}/{limit}`, `GET …/cases/{id}`,
  `POST …/cases/{id}/(ack|inspect|propose|confirm|escalate|reassign)`, `GET …/tasks/{offset}/{limit}`, `GET …/tasks/{id}`,
  `POST …/tasks`, `POST …/tasks/{id}/(accept|begin|submit|review|approve|return|reassign)`.
  The AWS gateway allow-list (`deploy/aws/gateway.py` `ALLOWED`) already permits all of these.
* UI work: replace `replay.alerts` in `Dashboard.tsx` with `listCases()`, map `Case.state`
  (OPEN/ACKNOWLEDGED/INSPECTED/READY_FOR_REVIEW/CLOSED), send `act()` with the `version` the user saw, show 409 conflicts.
  Closure needs fresh recovery evidence + human confirmation; never auto-close.
* Blockers: (1) the ordinary backend starts with **0 cases**; only `python -m backend.dev_server --rehearsal` seeds 3
  (in memory, reset on restart). (2) Every request through the dev proxy and the AWS gateway acts as **demo-duty**, so the
  owner (`demo-gas-A`) cannot acknowledge/confirm; mapping Cognito users to backend personas changes the gateway and
  needs Sharan's security review. Details: `/mnt/project-files/backend-rehearsal/README.md`, `docs/integration/api-client.md`.

## 6. Configuration (no hardcoded localhost in production)
* **Browser → API:** always same-origin relative paths `/api/v1/...` and `/api/v2/...` (`web/src/api/client.ts`).
  In production CloudFront routes `/api/*` to the EC2 gateway; there is no API URL to configure. If you host the API
  on another origin, you must add CORS in the gateway and an API base in the client; not recommended tonight.
* **Browser sign-in:** `web/dist/wg-config.json` = `{"region":"ap-southeast-2","userPoolClientId":"<client id>"}`
  (public values only), written by `deploy/aws/deploy.ps1` after the stack exists. Without that file the app runs with
  the local demo login (dev/tests).
* **Vite dev proxy** (`web/vite.config.ts`, development only, never in the build): `WG_DEV_TARGET=lab|archive`,
  `WG_DEV_TOKEN=<from python -m backend.dev_session>`. Must run on 127.0.0.1:**5173** (it checks the Host header).
* **Gateway env** (`/opt/wg/gateway.env` on EC2, written by CloudFormation user data): `WG_COGNITO_REGION`,
  `WG_COGNITO_POOL_ID`, `WG_COGNITO_CLIENT_ID`, `WG_ORIGIN_SECRET` (32+ alphanumerics; CloudFront sends it as
  `X-Origin-Verify`), optional `WG_GATEWAY_PORT` (default 8080). The gateway forwards only to the LAB listener
  127.0.0.1:8765 on the same host and obtains its own backend session (`backend.dev_session.request_session`).
* **Backend:** no env vars. `python -m backend.dev_server` (LAB 127.0.0.1:8765, ARCHIVE :8766, control :8767, loopback
  only). Pure standard library, Python 3.12+. State under `instance/`.
* Commands:
  * Web build: `cd web; npm ci; npm run build` → `web/dist` (Node 20.19+ or 22.12+; laptop has 24.11).
  * Web tests: `cd web; npx playwright test` (serves the build with `vite preview` on 127.0.0.1:5174).
  * Backend tests: `python -m unittest discover -s tests`; gateway: `python -m unittest deploy.aws.test_gateway`.
  * Local integrated run: `docs/integration/dev-run.md`.
  * On EC2 (systemd, from user data): `python3.12 -m backend.dev_server` and `python3.12 -m deploy.aws.gateway`,
    plus `wg-update.timer` (git fetch of the branch every 3 min, restart on change).

## 7. AWS: account, infrastructure files, steps
**Account:** 702021854889, an "AWS (new)" team **project** owned by Vasandhan (VASANDHAN P.K.G 2028). Region locked to
**ap-southeast-2 (Sydney)**. CloudShell refused (verification pending), so deploy from the laptop.
**Laptop state:** AWS CLI 2.44.5 (`%LOCALAPPDATA%\Programs\Amazon\AWSCLIV2\aws.exe`), profile `winterguard` signed in via
`aws login` (AccountFullAccessRole; sessions last up to 12 h, re-run `aws login --profile winterguard` and open the link in
the browser where the console is signed in). Clean deploy copy: `C:\Users\chand\Projects\WinterGuard-deploy`.
**Probe (15/15 PASS):** default VPC, CloudFront prefix list `pl-b8a742d1`, AL2023 AMI, EC2 t3.micro dry run "would have
succeeded", S3 create+delete, CloudFront, CloudFront Functions, Cognito, Budgets, CloudFormation, template validates.
**Untested risk:** a NEW CloudFront distribution while verification is pending. If the stack fails with "Your account must
be verified before you can add new CloudFront resources": delete the stack (below); Plan B = AWS Support case from the owner,
or a teammate's verified account (they run it or grant access; never share passwords; check the hackathon rules).

**Infrastructure files** (all in the repo):
* `deploy/aws/winterguard.yaml` — CloudFormation: private S3 + CloudFront (OAC, SPA rewrite function, `/api/*` behavior
  to EC2 with `X-Origin-Verify`), EC2 t3.micro AL2023 (8 GB gp3, IMDSv2, port 8080 open only to the CloudFront prefix list,
  user data installs Python 3.12, clones `RepoBranch`, systemd units), Cognito user pool + public app client, $5 budget.
  Optional SSM role (`CreateSsmRole=false` default). Outputs: SiteUrl, BucketName, DistributionId, UserPoolId,
  UserPoolClientId, Region, BackendInstanceId, DeployedBranch.
* `deploy/aws/deploy.ps1` — Windows deploy (prefix list, origin secret in `%USERPROFILE%\.winterguard-origin-secret`,
  `cloudformation deploy`, web build, `wg-config.json`, `s3 sync`, CloudFront invalidation). `deploy.sh` is the CloudShell twin
  (don't use it in Git Bash: CRLF in aws text output).
* `deploy/aws/add-user.ps1` / `add-user.sh` — create Cognito users named after demo roles (`demo-duty`, `demo-gas-A`, …).
* `deploy/aws/gateway.py` + `test_gateway.py` — the API gateway. `docs/integration/aws-deploy.md` — design notes.
* `amplify.yml` in the repo root is NOT used by this plan.

**Steps (new PowerShell window):**
```powershell
cd C:\Users\chand\Projects\WinterGuard-deploy
git switch integration/b-baseline; git pull --ff-only; git status   # clean, matches GitHub
$env:Path = "$env:LOCALAPPDATA\Programs\Amazon\AWSCLIV2;$env:Path"   # only if 'aws' is not found
$env:AWS_PROFILE = 'winterguard'
aws sts get-caller-identity                                          # 702021854889
powershell -ExecutionPolicy Bypass -File deploy\aws\deploy.ps1 -BudgetEmail <alarm email> -Region ap-southeast-2
powershell -ExecutionPolicy Bypass -File deploy\aws\add-user.ps1 -UserPoolId <UserPoolId> -Region ap-southeast-2 -UserName demo-duty
powershell -ExecutionPolicy Bypass -File deploy\aws\add-user.ps1 -UserPoolId <UserPoolId> -Region ap-southeast-2 -UserName demo-gas-A
```
`deploy.ps1` refuses to run if local HEAD differs from GitHub (the EC2 host clones GitHub). First run ~10-15 min.

**Verify** (wait 4 min after Done): private window `https://<site>/api/v2/synthetic-regression-v1/registry` →
`{"error": "sign in required"}`; `…/api/v2/hansville-landfill/archive` → 404; sign in as demo-duty and repeat the §3 flow;
DevTools: `/api/...` 200/201 with `X-WG-Auth`, no `Authorization`. 502/504 > 5 min → EC2 → Get system log.

**If the stack fails:**
```powershell
aws cloudformation describe-stack-events --stack-name winterguard --region ap-southeast-2 --query "reverse(StackEvents[?contains(ResourceStatus,'FAILED')])[0:3].[LogicalResourceId,ResourceStatusReason]" --output text
aws cloudformation delete-stack --stack-name winterguard --region ap-southeast-2
aws cloudformation wait stack-delete-complete --stack-name winterguard --region ap-southeast-2
```
**Redeploys:** backend changes reach EC2 by `git push` to the branch (≤3 min). Web changes: rerun `deploy.ps1`. Never change
the branch name. **Cleanup after judging:** `aws s3 rm s3://<BucketName> --recursive`, then delete-stack; `aws logout --profile winterguard`.

## 8. Demo notes
* Video rules: under 3 min, must SHOW AWS (CloudFront URL in the address bar + CloudFormation stack, EC2 instance, Cognito users).
* Click **Collect fresh LAB readings** early: ~2 min until 4 sensors are HEALTHY. Show the twin meanwhile.
* Only branch-a has a LAB parameter set; the header incident offers "Run for branch-a instead" honestly.
* Say: synthetic LAB, simulated, not a validated Hansville prediction; incidents are a simulated replay; interventions need
  human approval; recovery needs fresh evidence + human confirmation; incidents never auto-close; the Severe 109% inventory
  conflict is a known solver limitation that the renderer flags.
