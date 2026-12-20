# Deploy WinterGuard on AWS

```
Browser ──HTTPS──> CloudFront ──/*─────> S3 (web app, private, Origin Access Control)
                        └──/api/*──> EC2 :8080 gateway ──loopback──> backend LAB :8765 (unchanged)
                                      │ checks Cognito token (X-WG-Auth) + CloudFront secret header
Amazon Cognito user pool  <── sign-in from the browser          AWS Budgets alarm ($5/month)
```

* Region: `ap-south-1` (Mumbai). One stack, `deploy/aws/winterguard.yaml`.
* Synthetic LAB only. Hansville ARCHIVE, the backend control port and every non-allow-listed route
  are unreachable from the internet. The backend session never leaves the EC2 host.
* EC2 accepts port 8080 from CloudFront's address list only; no SSH (use Session Manager).
* Estimated cost: t3.micro ~USD 0.25/day, CloudFront/S3/Cognito cents or free tier. Budget alarm at USD 5.

## One-time setup (Windows, about 20 min)
1. Use the **one** team AWS account that has the credits (Console → Billing → Credits). A Builder ID alone cannot deploy.
2. In that account: IAM → Users → create `wg-deployer`, attach **AdministratorAccess** for the hackathon
   (or PowerUserAccess + IAMFullAccess), then Security credentials → Create access key (CLI).
3. Install AWS CLI v2 (`msiexec.exe /i https://awscli.amazonaws.com/AWSCLIV2.msi`), open a new terminal:
   `aws configure` → paste the key, region `ap-south-1`, output `json`. Check: `aws sts get-caller-identity`.
4. Push the branch to GitHub (the EC2 host clones it): `git push origin integration/b-baseline`.

## Deploy (about 15 min, mostly waiting for CloudFront)
```powershell
powershell -ExecutionPolicy Bypass -File deploy\aws\deploy.ps1 -BudgetEmail <your email>
powershell -ExecutionPolicy Bypass -File deploy\aws\add-user.ps1 -UserPoolId <from output> -UserName demo-gas-A
powershell -ExecutionPolicy Bypass -File deploy\aws\add-user.ps1 -UserPoolId <from output> -UserName demo-duty
```
Open the printed `https://xxxx.cloudfront.net` and sign in as `demo-gas-A`.
The EC2 host needs 2-4 minutes after the stack finishes to install Python and start.

## Check
* `https://<site>/api/v2/synthetic-regression-v1/registry` without signing in → `{"error": "sign in required"}` (401).
* Signed in, the app's backend calls return 200 (browser dev tools → Network; request header `X-WG-Auth`, no `Authorization`).
* `https://<site>/api/v2/hansville-landfill/archive` → 404.

## Update after new pushes
* Web only: rerun `deploy.ps1`.
* Backend/gateway code: push, then `deploy\aws\update-backend.ps1`.

## Remove everything (stops all cost)
```powershell
$b = aws cloudformation describe-stacks --stack-name winterguard --query "Stacks[0].Outputs[?OutputKey=='BucketName'].OutputValue" --output text
aws s3 rm "s3://$b" --recursive
aws cloudformation delete-stack --stack-name winterguard
```

## Honest limits
* Backend state is SQLite on the instance disk (fine for a demo, not a production database).
* Every signed-in operator acts on the backend as the demo duty supervisor; per-person backend roles are future work.
* Only the gateway and template were tested locally (unit tests, a live run against the real backend with a
  stubbed Cognito, cfn-lint). The first real deployment is the real test.
