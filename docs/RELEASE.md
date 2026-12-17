# AWS release checklist | no live commands run by this kit

## What to write before AWS

Keep your calculation functions independent of AWS. The handler validates input, calls the same function you tested locally and saves results through a storage interface. Use local test doubles for the clock, repository, event source and alert outbox. Keep the app pointed at a local API until a reviewed stage exists. Put AWS resources, access policies and alarms in a reviewed SAM or CloudFormation template. AWS SAM is a deployment tool. GitHub stores the template and code.

| Local development | AWS deployment and runtime | Evidence to collect |
|---|---|---|
| Python scenario feeder emits observation JSON | A registered simulator publishes through IoT Core MQTT. Telemetry-only rule invokes ingestion Lambda | One event ID across publish, validation and persisted record |
| Ordinary Python functions | Lambda runs short ingestion, analysis and API handlers | Compare to local reference outputs with agreed numerical tolerance |
| Local key-value store | DynamoDB stores readings, episodes, assignments, incident versions and idempotency records | Test duplicate, concurrent and stale updates |
| Local API and synthetic principals | API Gateway forwards authorized HTTP requests to API Lambda. Use Cognito or an existing trusted OIDC provider and a JWT authorizer | Missing identity, wrong sector and changed assignments denied. Use test users and fresh tokens |
| Local outbox | Alert worker delivers only to approved test recipients through SNS | Delivery and acknowledgement tracked separately, retry and escalation tested |
| Local React build | Amplify Hosting serves the reviewed frontend | UI shows correct version, errors and assigned sector. No credentials in JS |
| Local logs | CloudWatch operational logs and alarms, CloudTrail management audit | Correlation IDs, error alarms and log retention. Exclude sensitive payloads |
| Mock credentials or no credentials | IAM policies and service roles apply only to each component | Negative permission tests under actual roles |
| Local scenario coordinator | Optional Step Functions sequences one forecast per extreme episode | Deduplicated start, timeouts, bounded retries and human review |
| Files and weather fixtures | Optional private S3 holds large reports and data. EventBridge Scheduler refreshes weather if needed | Versioned data, retention and disabled unused schedules |

### Credible fallback

If IoT access is blocked, use an authenticated HTTP simulator endpoint and call it a replay over HTTP. Do not call it MQTT. If cloud numerical execution exceeds limits, run the validated solver locally and label which calculations run locally. Preserve the API, incident record and authorized review. If the team cannot safely provision authentication, run the interactive operator app locally and host only a sanitised read-only replay. Never publish an unauthenticated control API.

## Release order

1. **Billing and identity.** Confirm the team submitted only one [event request](https://www.wemakedevs.org/forms/winter-hacks-credits-request). In the selected AWS cloud account check [Credits](https://console.aws.amazon.com/billing/home#/credits), applicable services and expiry. No redemption into the disposable sandbox. [Free plan restrictions](https://aws.amazon.com/free/free-tier-faqs/) may require a paid plan for external promo credits. No upgrade without explicit informed consent. Validate region and services before choosing Mumbai or another supported region. Budget using gross spend as well as net billed amount. Set low team-agreed alerts. Do not assume notifications cap spend.
2. **Local gate.** On a clean clone of the approved SHA run all application and security checks. Use locked dependencies. Build web and backend artifacts. Record hashes and source SHA. Review the actual template, deployment role and change set before execution. A packaged upload or change-set creation can itself create AWS resources. Do it only after authorization. Reject unexpected IAM changes, public buckets, API exposure, database replacements or paid extras.
3. **Staging.** Use a separate short-lived release identity on a clean machine. Verify account and region privately. Provision isolated resource names and tables, authentication, private logs, alerts to test recipients, backend handlers and scoped IoT rule. Enable throttles, bounded concurrency, timeouts and dead-letter handling. Use safe synthetic inputs. Keep production or real equipment unreachable.
4. **Publish the UI deliberately.** Use a manual static bundle deployment to Amplify Hosting or a separately protected release branch. Disable uncontrolled main and PR preview auto-publishing. Use a public, non-secret runtime config for the correct API base URL. Review CORS for the exact UI origin and keep authorization enforced on every private route. Avoid secrets in Vite or frontend bundles.
5. **Prove behaviour.** Replay the acceptance cases in PLAN.md. Compare measurements and decisions to the local run. Verify AWS logs, ordinary alert delivery, denied cross-sector requests, no autonomous closure and actual sign-off by an assigned test user. Test reset only inside the simulation namespace. Record commit, artifact digests, dataset version, results, log references, costs and limitations.
6. **Promote.** A different reviewer authorizes the exact version for demo. Promote trusted artifacts with reviewed environment-specific configuration. Run smoke tests again. Keep the previous known-good version. Never elevate developer or agent permissions to fix AccessDenied without reviewing the precise blocked action.
7. **Rollback.** Stop new ingress and schedules if needed, preserve authorized monitoring and logs, revert to a known-good compatible UI and Lambda version or reviewed stack, and run smoke tests. Prefer backward-compatible expand/migrate/contract database changes. Restoring a table creates a separate recovery task. Verify backups, restore to an isolated table and validate before controlled cutover. Do not assume code rollback restores data.
8. **Close out.** After judging and approval, save only required sanitized results, disable MQTT credentials and schedules, revoke temporary access, remove approved disposable stacks, hosting, leftover artifacts and subscriptions. Check retained tables, backups, logs, buckets, images and charges again. Do not delete needed evidence.

### Release record to copy per attempt

- Release ID, commit and artifact digests
- Environment, authorized operator and independent reviewer
- Change-set reference, database impact, estimated gross cost and verified eligibility
- Test evidence, open limitations, fallback version and rollback owner
- Decision, timestamps, post-release smoke result and cleanup owner

[Billing eligibility](https://aws.amazon.com/free/free-tier-faqs/) · [Budgets delay](https://docs.aws.amazon.com/cost-management/latest/userguide/budgets-managing-costs.html) · [IoT Lambda rule](https://docs.aws.amazon.com/iot/latest/developerguide/lambda-rule-action.html) · [API JWT](https://docs.aws.amazon.com/apigateway/latest/developerguide/http-api-jwt-authorizer.html) · [Conditional writes](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/Expressions.ConditionExpressions.html) · [Manual Amplify deployment](https://docs.aws.amazon.com/amplify/latest/userguide/manual-deploys.html) · [SAM deployment](https://docs.aws.amazon.com/serverless-application-model/latest/developerguide/sam-cli-command-reference-sam-deploy.html)
