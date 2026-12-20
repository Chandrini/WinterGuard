# WinterGuard

**Winter monitoring and recovery checks for landfill gas collection networks**  
Team redshift · AWS Winter Hacks 2026

**The pump is running again. Have the wells recovered?**

WinterGuard helps landfill operators answer that question during a cold snap. It brings pressure readings, a 3D pipe inspection and a physics-based winter scenario into one incident review. A restart alone cannot close the incident. Operators need fresh evidence of recovery and a human sign-off.

[Open WinterGuard](https://d135n2jqqvnc6z.cloudfront.net/) · [Working branch](https://github.com/Chandrini/WinterGuard/tree/integration/b-baseline) · [Try the demo](#try-the-demo) · [Run locally](#run-locally) · [AWS integration](#aws-integration) · [Verification](#verification)

> **Prototype scope** — The operating demo uses synthetic readings. Hansville is a separate historical archive. WinterGuard does not operate field equipment or provide validated site forecasts.

## The problem

Moisture condenses as landfill gas cools. Liquid can collect where pipes dip, especially after settlement. A restricted shared header can disturb suction at multiple wells. WinterGuard explores how cold conditions and impaired drainage could compound that problem.

The operator sees a pressure change. The cause is still uncertain. In the included replay, header gauge pressure moves from **−300 Pa to −180 Pa** over 60 simulated seconds. That is a rise of 120 Pa, or 2 Pa/s, toward atmospheric pressure. Suction has weakened. Those readings alone cannot identify an ice plug or locate an obstruction.

## Follow one incident

1. **Detect a change.** The monitoring view shows the affected asset, the responsible sector and the quality of the available readings.
2. **Explore the cause.** A duty supervisor can declare extreme weather and compare a reference run against a colder scenario on a supported branch.
3. **Test a response.** The operator can inspect changes in ice and liquid volume, compare proposed interventions and examine the pipe in 3D. Field actions require human approval.
4. **Verify recovery.** A recovery review keeps the incident open when evidence is stale or incomplete, even after equipment restarts.

## Try the demo

[Start the local services](#run-locally) and follow this route through the operator workspace. For a quick visual tour, open the [standalone pipe viewer](http://127.0.0.1:5173/simulation-lab) with the frontend running.

| Operator question | What to do | What to look for |
| --- | --- | --- |
| Which assets need attention? | Choose Winnipeg and open the synthetic LAB as the duty supervisor. Inspect the header incident, sectors and sensor health. | The shared header connects the two branches. Check reading freshness before interpreting the alarm. |
| What might happen in colder weather? | Declare extreme weather, collect fresh LAB readings and run the Branch A comparison. | Compare the baseline, cold scenario and intervention options. Missing inputs can prevent a run. |
| Where could flow be restricted? | Open the digital twin. Move from the network to a pipe cutaway, then inspect a station and the cross-section. | Follow the available gas passage as water accumulates and ice forms. The model illustrates a possible internal state. |
| Is recovery real? | Select the false recovery storyline and open the recovery monitor. | A restarted component can coexist with weak suction. Review fresh readings and the outstanding human check. |

**Why Branch A?** It has the configured LAB inputs for a thermal scenario. The header replay shows evidence of a pressure change. Selecting the header does not produce a header freeze forecast. The four-well preview is conceptual and the simulated network has two wells.

## How the model works

- **Geometry** — Pipe elevation, bore and station positions provide a reference for low points and cross-sections. The Branch A example has a 200 mm bore and a low point at 4 m along the pipe.
- **Thermal scenario** — The solver accounts for heat transfer, storage and phase change. Removing heat can cool liquid and then freeze it. Simulated heating can melt ice, while drainage determines how much liquid remains.
- **Interpretation** — The charts compare configured scenarios. The 3D view illustrates the selected pipe and time. Flow tracers are visual cues. Neither a tracer nor a rendered ice boundary is a sensor reading.
- **Decision** — Operators compare options and check recovery evidence. Simulated interventions do not command heaters, pumps or valves.

The simulation uses physical calculations. AI coding tools assisted development. See the [engineering assumptions and unit checks](https://github.com/Chandrini/WinterGuard/blob/integration/b-baseline/physics/network/ENGINEERING.md) for material references and limitations.

## Run locally

Use Python 3.12 or newer, Node.js 22.12+ on the 22.x line or Node.js 24 LTS, npm and Git. These commands use macOS or Linux. On Windows, install `tzdata` into the same Python environment and follow the [PowerShell session instructions](https://github.com/Chandrini/WinterGuard/blob/integration/b-baseline/docs/frontend-development.md).

### Terminal 1 · Start the Python services

```bash
git clone --branch integration/b-baseline https://github.com/Chandrini/WinterGuard.git
cd WinterGuard
python3 -m backend.dev_server
```

Keep this terminal open. The LAB listens on loopback port 8765, the archive on 8766 and the local session service on 8767. Stop with Ctrl+C.

### Terminal 2 · Start the operator workspace

From the same repository root in another terminal, run the following commands.

```bash
npm --prefix web ci --no-audit --no-fund
export WG_DEV_TARGET=lab
WG_DEV_TOKEN="$(python3 -m backend.dev_session)" &&
  test -n "$WG_DEV_TOKEN" &&
  WG_DEV_TOKEN="$WG_DEV_TOKEN" npm --prefix web run dev
```

Open [WinterGuard on 127.0.0.1](http://127.0.0.1:5173/). Use that exact host and port for the development proxy. Keep the session token private. Do not put it in browser code, a screenshot or a committed file. The local development session works independently of Cognito.

To explore historical records, stop Vite and restart with the [archive session](https://github.com/Chandrini/WinterGuard/blob/integration/b-baseline/docs/frontend-development.md). Keep the synthetic scenario separate from the Hansville data.

## AWS integration

Both CloudFormation stacks reached `CREATE_COMPLETE` in US East (N. Virginia), `us-east-1`, on 20 December 2026. [Open the hosted dashboard](https://d135n2jqqvnc6z.cloudfront.net/) with a demo account or [run the local version](#run-locally) without AWS credentials.

```mermaid
flowchart TD
    User["Operator browser"] -->|Sign in| Auth["Amazon Cognito"]
    User -->|HTTPS| Edge["CloudFront"]
    Edge -->|Web assets| S3["Private S3 bucket"]
    Edge -->|API requests| EC2["EC2 gateway and Python LAB"]
    EC2 --> DB["SQLite state"]
    Replay["Two synthetic pressure readings"] --> IoT["AWS IoT Core rule"]
    IoT --> Fn["Lambda"]
    Fn -->|Signed replay| Edge
    Fn -->|Flagged sample| SNS["SNS email"]
    Fn --> Logs["CloudWatch Logs"]
```

**Hosting.** The [base template](https://github.com/Chandrini/WinterGuard/blob/integration/b-baseline/deploy/aws/winterguard.yaml) provisions the web and API paths, authentication and a monthly budget alert. The gateway checks Cognito tokens and restricts access to demo roles. EC2 follows the integration branch. Frontend changes require a fresh build and upload. The CloudFront-to-origin hop uses HTTP. Keep this deployment limited to synthetic demo identities and data.

**Alert replay.** The [alert template](https://github.com/Chandrini/WinterGuard/blob/integration/b-baseline/deploy/aws/alerts/stack.json) routes two predefined readings through IoT Core and Lambda. Lambda checks the expected samples and submits a signed request to the gateway. The backend pairs readings by run ID. The flagged sample triggers an SNS email attempt. The dashboard card links the evidence to the header view. The replay leaves the operational incident and its closure state unchanged.

### Live AWS replay results

The team sent the two synthetic header readings through the deployed IoT rule `winterguard_demo_header` and Lambda function `winterguard-demo-alerts`. The runner reported these results for the same run.

| Reading | Result | What it verifies |
| --- | --- | --- |
| −300 Pa | `NORMAL` | Lambda processed the baseline. |
| −180 Pa | `EC2_ACCEPTED` | The backend accepted the simulated alarm. |
| −180 Pa | `SNS_ACCEPTED` | SNS accepted the notification for publication. |

The **Latest EC2 receipt** card is separate from the dashboard’s built-in incident replay. To verify delivery, match the run ID from the terminal with the card and the email in the demo inbox. The recorded results confirm backend receipt and SNS acceptance. Inbox delivery and the matching dashboard display remain unverified.

<details>
<summary>Deployment prerequisites, replay checks and cleanup</summary>


1. Confirm the AWS account, region, spending approval and CloudFront access. The base stack needs a default VPC. Check the [deployment script](https://github.com/Chandrini/WinterGuard/blob/integration/b-baseline/deploy/aws/deploy.sh) before running it. Its fallback Node installer targets Linux, so install a supported Node version first on macOS.
2. Deploy the base stack first. Confirm the site loads, create a demo user with [the account helper](https://github.com/Chandrini/WinterGuard/blob/integration/b-baseline/deploy/aws/add-user.sh) and verify sign-in plus a LAB request.
3. The [alert runner](https://github.com/Chandrini/WinterGuard/blob/integration/b-baseline/deploy/aws/alerts/alerts.py) in this branch still targets the original Sydney environment. The N. Virginia run used a locally adapted runner. Before using another environment, review the account, region and IoT endpoint checks together. Keep all three checks enabled. Skip setup if the connected alert stack already exists. Keep the original deployment secret private.
4. Follow the [connected replay instructions](https://github.com/Chandrini/WinterGuard/blob/integration/b-baseline/docs/progress/aws-alerts.md). Confirm the SNS subscription, then match one run ID across logs, the received email and the dashboard. SNS acceptance alone does not establish inbox delivery.
5. After judging, review resources with the account owner. Remove the alert stack, empty only the dedicated deployment bucket and remove the hosting stack when no longer needed. Verify cleanup in the deployment region. The budget alert does not cap spending.

</details>

## Verification

These local and mocked checks are separate from the live replay above. The team recorded them on [commit 80c35a9](https://github.com/Chandrini/WinterGuard/commit/80c35a9). Stop the development host before tests that bind its ports.

| Check | Recorded result |
| --- | --- |
| Backend and physics suite | 416 passed |
| Alert tests | 15 passed |
| Gateway tests | 8 passed |
| AWS browser scenarios | 2 passed |

```bash
python3 tools/check.py
python3 -m unittest discover -s deploy/aws/alerts -b
python3 -m unittest deploy.aws.test_gateway -b
cd web
npm run build
npx playwright install chromium
npx playwright test tests/aws.spec.ts
```

## Limits and next steps

The archive helps operators explore historical records. It does not calibrate the synthetic facility. Before a field trial, the team would need surveyed pipe elevations, measured material properties and timestamped pressure, flow and temperature data. A useful first validation would compare predicted restrictions against inspections and measure how often the recovery check flags a premature restart.

## Code and credits

| Location | Contents |
| --- | --- |
| [web](https://github.com/Chandrini/WinterGuard/tree/integration/b-baseline/web) | React, TypeScript, Vite, Three.js, React Three Fiber and ECharts |
| [physics](https://github.com/Chandrini/WinterGuard/tree/integration/b-baseline/physics) | Facility geometry, engineering checks and physical models |
| [backend](https://github.com/Chandrini/WinterGuard/tree/integration/b-baseline/backend) | Python services, incident logic, replay evidence and SQLite |
| [deploy/aws](https://github.com/Chandrini/WinterGuard/tree/integration/b-baseline/deploy/aws) | CloudFormation, gateway, deployment and alert tools |
| [tests](https://github.com/Chandrini/WinterGuard/tree/integration/b-baseline/tests) | Backend and engineering regression tests |

**Team redshift** developed WinterGuard for AWS Winter Hacks 2026. [Project history](https://github.com/Chandrini/WinterGuard/commits/integration/b-baseline) records individual contributions. The team used ChatGPT for planning and documentation, Codex for implementation and testing, and Claude for development and integration review.

**References and dependencies**

- [US EPA, Landfill Gas Energy Project Development Handbook, Chapter 7](https://www.epa.gov/sites/default/files/2020-03/documents/pdh_chapter7.pdf) covers collection piping, settlement, condensate and drainage. It provides engineering context for the scenario.
- [Engineering notes](https://github.com/Chandrini/WinterGuard/blob/integration/b-baseline/physics/network/ENGINEERING.md) link the HDPE material study, pipe heat-transfer equations and ground heat-flow references.
- [Frontend dependencies](https://github.com/Chandrini/WinterGuard/blob/integration/b-baseline/web/package.json) and [locked versions](https://github.com/Chandrini/WinterGuard/blob/integration/b-baseline/web/package-lock.json) identify the libraries, map packages and fonts used by the interface. Third-party materials remain subject to their respective licenses.
