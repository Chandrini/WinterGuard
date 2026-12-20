# Deploy WinterGuard on AWS

```
Browser ──HTTPS──> CloudFront ──/*─────> S3 (web app, private, Origin Access Control)
                        └──/api/*──> EC2 :8080 gateway ──loopback──> backend LAB :8765 (unchanged)
                                      │ checks Cognito token (X-WG-Auth) + CloudFront secret header
Amazon Cognito user pool  <── sign-in from the browser          AWS Budgets alarm ($5/month)
```

* Region: the account's own region (the console top bar / CloudShell's region). New "free plan" accounts
  only allow us-east-1, us-west-2 and the region chosen at sign-up. One stack, `deploy/aws/winterguard.yaml`.
* Synthetic LAB only. Hansville ARCHIVE, the backend control port and every non-allow-listed route
  are unreachable from the internet. The backend session never leaves the EC2 host.
* EC2 accepts port 8080 from CloudFront's address list only; no SSH (use Session Manager).
* Estimated cost: t3.micro ~USD 0.25/day, CloudFront/S3/Cognito cents or free tier. Budget alarm at USD 5.

## Before you start (account owner, 5 min)
1. Sign in to the **one** team account that has the credits. Note the region in the console top bar.
2. Billing and Cost Management → **Credits**: the WinterHacks credit is listed and not expired.
3. Click the CloudShell icon (`>_`, top bar). It must open a terminal. If it does not, use the Windows route below.
4. The branch is pushed to GitHub (the EC2 host clones it): `integration/b-baseline`.

## Deploy from AWS CloudShell (recommended, about 15 min, no access keys)
```bash
git clone --depth 1 --branch integration/b-baseline https://github.com/Chandrini/WinterGuard.git && cd WinterGuard
bash deploy/aws/deploy.sh <email for the cost alarm>
bash deploy/aws/add-user.sh <UserPoolId from the output> demo-gas-A
bash deploy/aws/add-user.sh <UserPoolId from the output> demo-duty
```
Open the printed `https://xxxx.cloudfront.net` and sign in as `demo-gas-A`.
The EC2 host needs 2-4 minutes after the stack finishes to install Python and start.
If the web build fails in CloudShell (disk or Node download), build on a laptop (`cd web; npm ci; npm run build`),
zip the `dist` folder, upload it with CloudShell Actions → Upload file, then
`DIST_ZIP=~/dist.zip bash deploy/aws/deploy.sh <email>`.

No IAM role is created by default (some new accounts refuse IAM changes). `SSM_ROLE=true` adds a
Session Manager role for reading host logs; only use it if the account allows IAM roles.

## Deploy from Windows (alternative)
Needs AWS CLI v2 signed in to the same account (`aws configure`; check `aws sts get-caller-identity`).
```powershell
powershell -ExecutionPolicy Bypass -File deploy\aws\deploy.ps1 -BudgetEmail <your email>
powershell -ExecutionPolicy Bypass -File deploy\aws\add-user.ps1 -UserPoolId <from output> -UserName demo-gas-A
```
Region defaults to the CLI's configured region; pass `-Region` to override.

## Check
* `https://<site>/api/v2/synthetic-regression-v1/registry` without signing in → `{"error": "sign in required"}` (401).
* Signed in, the app's backend calls return 200 (browser dev tools → Network; request header `X-WG-Auth`, no `Authorization`).
* `https://<site>/api/v2/hansville-landfill/archive` → 404.

## Update after new pushes (same branch name)
* Backend and gateway: just push to `integration/b-baseline`. The EC2 host checks the branch every 3 minutes,
  resets to it and restarts both services when the commit changed.
* Web app: rerun `bash deploy/aws/deploy.sh <email>` in CloudShell (it re-clones the branch, rebuilds,
  uploads and refreshes CloudFront). Rerunning is always safe; the stack is updated in place.
* Keep the branch name. The host reads the branch name once, at first boot; deploying an existing stack
  with another `BRANCH` does not move the host to it. To switch branches, delete and recreate the stack.
* A rerun keeps the same EC2 host, unless Amazon published a newer Amazon Linux image since the last run;
  then CloudFormation replaces the host and backend state (SQLite) starts fresh.

## Remove everything (stops all cost)
```powershell
$b = aws cloudformation describe-stacks --stack-name winterguard --query "Stacks[0].Outputs[?OutputKey=='BucketName'].OutputValue" --output text
aws s3 rm "s3://$b" --recursive
aws cloudformation delete-stack --stack-name winterguard
```
(CloudShell: the same commands work in bash; replace the first line with `b=$(aws cloudformation ...)`.)

## Honest limits
* Backend state is SQLite on the instance disk (fine for a demo, not a production database).
* Every signed-in operator acts on the backend as the demo duty supervisor; per-person backend roles are future work.
* Only the gateway and template were tested locally (unit tests, a live run against the real backend with a
  stubbed Cognito, cfn-lint). The first real deployment is the real test.
