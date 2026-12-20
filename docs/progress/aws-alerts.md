# Synthetic header alert demo | 20 Dec 2026

AWS integration work on feature/aws-alerts, based on 3c64bb8. Adds only deploy/aws/alerts/stack.json, alerts.py, test_alerts.py and this note. No change to the existing winterguard stack, EC2, solver, dashboard, archive, or incident state.

## What it demonstrates

The signed AWS CLI publishes two existing web/src/operator/replay.json readings over HTTPS to AWS IoT Core on winterguard/demo/header/pressure. The IoT rule forwards them to Lambda. The function accepts only those synthetic header samples, checks the existing simulated alarm flag and reports the +120 Pa difference. It neither infers ice nor invents a pressure threshold. SNS sends the case-1 notice to one confirmed team demo mailbox representing the lead. Both affected sectors are identified. The dashboard independently shows the same replay. No live sensor feed, browser-triggered publish, direct operator directory integration, EC2 call, automatic acknowledgement or recovery. The 60 seconds is replay time. Messages can arrive more than once. Match the run ID.

## Before deployment

Use the team release procedure in CONSTRAINTS.md. A second reviewer should check the exact release, IAM, account, Sydney region, budget and teardown. Confirm eligible credits and expiry, preserve 30% and obtain cost approval. Estimate for one normal and one alarm sample plus one email and confirmation is under US$0.01 incremental at typical request rates, excluding unrelated resources, retries, background traffic and account-specific fees. This is an estimate, not a cap. No dedicated server or provisioned concurrency. Use one run and remove after recording. This stack has no budget alarm of its own.

The runner uses the team's winterguard AWS CLI v2 profile, Python 3.12+ and the Sydney account check. No access keys in code. Account must allow IoT endpoint discovery, publish, CloudFormation and provisioning the template resources including role creation/pass, plus SNS subscription listing and CloudWatch Logs filtering. The role grants only publishing to this topic and writing this log group. The rule and account restrict IoT invocation. The runner does not create device credentials or grant publish access. Other authorized account publishers can potentially replay the two samples. Lambda async retries are disabled, logs expire after one day and no ongoing publisher is installed. The subscriber address is visible to authorized SNS administrators. Use your own demo inbox only.

## Run from the isolated branch root in PowerShell

    python -m unittest discover -s deploy/aws/alerts -b
    python tools/check.py
    python deploy/aws/alerts/alerts.py setup

Setup checks the account and IoT endpoint and validates the template before prompting. CREATE provisions only winterguard-alerts and requests email confirmation. Confirm via the link in the AWS email. After stack creation and confirmation run

    python deploy/aws/alerts/alerts.py send

Check the displayed address before typing SEND. Wait for NORMAL then SNS_ACCEPTED and verify the matching run ID in the delivered message. If logging is delayed, review /aws/lambda/winterguard-demo-alerts before retrying. For the recording show IoT Core message routing rule winterguard_demo_header, the matching CloudWatch log lines and the redacted email beside Active incidents. Hide account details, addresses and subscription links.

## Failure and rollback

On endpoint denial stop before provisioning. On stack creation failure use

    python deploy/aws/alerts/alerts.py errors

Check the first failure and redact private details. Do not rerun setup over an existing stack. To stop new alerts disable winterguard_demo_header in IoT Core. Save redacted evidence before teardown. To delete only this isolated stack and logs run

    python deploy/aws/alerts/alerts.py remove

Type winterguard-alerts when prompted. Confirm deletion in CloudFormation. Pending subscriptions may remain pending until AWS expires them. No merge is required.

## Evidence

11 offline tests passed with Python 3.12, including executing the template Lambda with a mocked SDK, normal and alarm paths, malformed samples, permission failure, IAM scope, inbox confirmation, setup sequence and bounded polling. The full tools/check.py run was blocked by the missing tests directory and Git index in the partial workspace. AWS validation, provisioning, email delivery and live teardown remain unverified. No AWS resources were created from the development workspace.
