# Connected header replay | 20 Dec 2026

Feature branch feature/aws-alerts. AWS integration for the synthetic case-1 header. Supersedes the standalone demo at 2a4647d. No merge, AWS deployment or live delivery was performed by the development agent.

## What travels through the system

The operator launches a two-reading synthetic replay using alerts.py. The signed IoT data-plane publish uses the existing web/src/operator/replay.json on the exact topic winterguard/demo/header/pressure. The AWS IoT Core rule invokes Lambda. Lambda allow-lists those two rows, uses the existing simulated alarm flag and signs a short-lived POST to the winterguard CloudFront distribution. Its /api/* behavior forwards to the EC2 gateway. Lambda also sends the flagged reading via SNS to the single confirmed demo inbox representing the lead. Duplicate receipts are suppressed. If EC2 fails during the alarm, SNS still attempts delivery and the run reports failure. A failed SNS attempt after backend receipt requires a fresh run. No exactly-once guarantee.

The EC2 LAB backend pairs samples by run, rejects missing or older-than-five-minute baselines, computes the +120 Pa change and +2 Pa/s rate over 60 replay seconds and stores separate synthetic evidence in SQLite. Only the most recent paired event from the past day is shown. Rows are purged on subsequent writes, up to 500 runs per day. No new entry in the operational case store. No changes to solver, Hansville, local incident workflow, acknowledgement or closure. No automatic simulation or field action.

S3 serves the app via CloudFront. The Cognito-authenticated duty or gas A/B operator sees an AWS replay card in Overview, Alerts and Active incidents that refreshes every ten seconds. Selecting it opens the existing twin on header and case-1, with the received pressure and run ID above the model. The 3D model is a separate teaching simulation. No header forecast is available. Branch A forecasts still require the declared weather event and fresh LAB data. Other dashboard incidents remain local replay.

## Files and verification

- deploy/aws/alerts/stack.json, alerts.py and test_alerts.py provide the IoT rule, Lambda, SNS, CLI and tests.
- deploy/aws/gateway.py, backend/api.py, backend/dev_server.py and backend/header_replay.py connect the signed request and restricted read to the actual LAB server. Enabled for the existing EC2 state path or an explicit WG_HEADER_REPLAY=1 local test, never for archive or rehearsal.
- web/src/operator/CloudHeader.tsx and Dashboard.tsx add the evidence card and twin handoff. web/tests/aws.spec.ts checks the authenticated handoff.
- 14 alert tests including the template handler through loopback gateway and LAB server, plus 8 gateway tests passed. AWS services, Cognito, TLS edge and inbox were mocked. The new card passed isolated strict TypeScript checking. A Node test with mocked hooks, dependencies and twin boundary checked the dashboard event, run, asset and return. The partial checkout lacks the full suite, browser executable and complete web dependencies. Full build, Playwright, AWS template validation and live teardown remain for the release operator.

## Review and deployment order

Run from the branch root with Python 3.12+, Node and AWS CLI v2. Review the diff and follow CONSTRAINTS.md. Do not change the EC2 tracking branch or point deployment at an unreviewed feature branch. Check budget, credit eligibility, remaining balance and expiry. Keep the 30% reserve. The incremental demonstration is two small IoT messages, two rule actions, two Lambda invocations at 128 MB for up to 25 seconds each, confirmation and one SNS email, a day of log retention, plus CloudFront traffic and dashboard polling. Estimate under US$0.01 for a short successful replay at typical request prices, excluding the existing hosting stack, repeated polling, retries and other account usage. No spending cap. Close the demo after use.

    python -m unittest discover -s deploy/aws/alerts -b
    python -m unittest deploy.aws.test_gateway -b
    python tools/check.py
    cd web
    npm.cmd ci --no-audit --no-fund
    npm.cmd run build
    npx.cmd playwright test tests/aws.spec.ts
    cd ..

1. After review, the authorized team merges into integration/b-baseline. An existing EC2 installation follows that branch automatically. The operator must also refresh the clean WinterGuard-deploy copy and run deploy/aws/deploy.ps1 on integration/b-baseline to publish the matching frontend. If the base stack failed, resolve it first. Require a working CloudFront URL, Cognito user and EC2 LAB. The base distribution currently uses HTTP on its origin hop. Limit to synthetic demo data and demo identities. Require transport hardening before any real use.
2. Use the same Windows profile and host as the base deploy. Never share the origin secret. The CLI derives a scoped signing key locally from the existing deployment file. The key is passed as a NoEcho CloudFormation parameter via a temporary file to Lambda configuration. Restrict access to Lambda configuration and the laptop. Reprovision the alert stack after rotation. The Lambda IAM role grants SNS publish on its own topic and logging on its own group. Invocation permission is scoped to the IoT rule ARN and account. The setup requires IoT discovery, CloudFormation, provisioning and passing the scoped role. The sender needs IoT publish, SNS subscription listing and CloudWatch Logs filtering. No device credentials are created.
3. If the previous isolated stack already exists, stop and review removal of winterguard-alerts only before setup. Setup is create-only. Never delete the base stack to upgrade alerts. With the winterguard profile signed in and the reviewed code deployed, run

    python deploy/aws/alerts/alerts.py setup

The runner checks the account, Sydney endpoint and signed backend readiness before creation. Type CREATE only after release and spending approval. Confirm the SNS subscription in your own demo inbox. Run

    python deploy/aws/alerts/alerts.py send

Check the recipient and type SEND. Expect NORMAL, EC2_ACCEPTED and SNS_ACCEPTED. Check the same run ID in the delivered email, AWS replay card and twin banner. SNS acceptance alone cannot prove delivery. Never show credentials or subscription links in the recording. If any step fails inspect /aws/lambda/winterguard-demo-alerts and run the errors command for stack failures.

    python deploy/aws/alerts/alerts.py errors

## Stop and rollback

Disable winterguard_demo_header in IoT Core to stop intake. Save redacted evidence. With deletion approval, remove only the alert stack, including logs, and verify the waiter returns.

    python deploy/aws/alerts/alerts.py remove

The prompt requires winterguard-alerts. Pending subscriptions may remain until expiry. For source rollback revert the connected commit via reviewed PR and rebuild the web deployment. The earlier feature version was standalone. Restoring the base application does not require deleting the main stack. The isolated replay database stays on the EC2 disk until separately removed by the owner.

## Windows cleanup fix after f54a6f3

Windows Python 3.14 reported WinError 32 while removing test.sqlite after test_connected and test_pairs. backend/header_replay.py now explicitly closes SQLite handles after transaction exit for creation, reads and writes. The new test in deploy/aws/alerts/test_alerts.py retains references across normal, refused and duplicate operations and verifies that all connections are closed before temporary directory cleanup. It failed on the original code and passed after the fix. Linux Python 3.12.16 passed 15 alert tests and 8 gateway tests. Repeat both suites on Windows before release. No schema, event, IAM or infrastructure changes. Revert this commit to roll back the cleanup change.
