# WinterGuard: deploy or update the whole AWS stack from Windows PowerShell 5.1 or 7.
# Run from the repository ROOT, on the branch the EC2 host will clone (pushed to GitHub first):
#   powershell -ExecutionPolicy Bypass -File deploy\aws\deploy.ps1 -BudgetEmail you@example.com
# Needs: AWS CLI v2 signed in to the ONE team account (aws sts get-caller-identity works), Node, npm.
# Region: -Region, else the CLI's configured region. Prefer deploy/aws/deploy.sh in AWS CloudShell (no keys needed).
param(
  [Parameter(Mandatory=$true)][string]$BudgetEmail,
  [string]$StackName = 'winterguard',
  [string]$Region = '',
  [string]$Branch = 'integration/b-baseline',
  [ValidateSet('true','false')][string]$SsmRole = 'false'
)
$ErrorActionPreference = 'Stop'
if (-not $Region) { $Region = "$(aws configure get region)".Trim() }
if (-not $Region) { Write-Host 'STOPPED: no region. Pass -Region or run aws configure.' -ForegroundColor Red; exit 1 }
function Step($m) { Write-Host "`n== $m" -ForegroundColor Cyan }
function Need($ok, $m) { if (-not $ok) { Write-Host "STOPPED: $m" -ForegroundColor Red; exit 1 } }

Step 'Checks'
Need (Test-Path deploy\aws\winterguard.yaml) 'Run from the repository root.'
Need (Get-Command aws -ErrorAction SilentlyContinue) 'Install AWS CLI v2 first.'
$account = aws sts get-caller-identity --query Account --output text
Need ($LASTEXITCODE -eq 0) 'AWS CLI is not signed in (aws configure / aws sso login).'
Write-Host "Account $account, region $Region, stack $StackName, branch $Branch"
$remote = (git ls-remote origin "refs/heads/$Branch") -split "\s+" | Select-Object -First 1
$local = (git rev-parse HEAD).Trim()
Need ($remote -eq $local) "Branch $Branch on GitHub ($remote) is not your HEAD ($local). The EC2 host clones GitHub, so push first."

Step 'CloudFront origin-facing prefix list'
$pl = aws ec2 describe-managed-prefix-lists --region $Region --filters Name=prefix-list-name,Values=com.amazonaws.global.cloudfront.origin-facing --query 'PrefixLists[0].PrefixListId' --output text
Need ($pl -match '^pl-') 'Could not find the CloudFront prefix list in this region.'

Step 'Origin secret (kept outside the repository, reused on updates)'
$secretFile = Join-Path $HOME '.winterguard-origin-secret'
if (-not (Test-Path $secretFile)) {
  $chars = [char[]]'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789'
  $bytes = New-Object byte[] 48; [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
  Set-Content -NoNewline -Path $secretFile -Value (-join ($bytes | ForEach-Object { $chars[$_ % $chars.Length] }))
}
$secret = (Get-Content -Raw $secretFile).Trim()

Step 'CloudFormation (first run takes about 10-15 minutes)'
aws cloudformation deploy --region $Region --stack-name $StackName --template-file deploy\aws\winterguard.yaml `
  --capabilities CAPABILITY_IAM --no-fail-on-empty-changeset --parameter-overrides `
  "OriginSecret=$secret" "CloudFrontPrefixListId=$pl" "BudgetEmail=$BudgetEmail" "RepoBranch=$Branch" "CreateSsmRole=$SsmRole"
Need ($LASTEXITCODE -eq 0) 'Stack deploy failed. See CloudFormation > Events in the console.'
$out = @{}
(aws cloudformation describe-stacks --region $Region --stack-name $StackName --query 'Stacks[0].Outputs' --output json | ConvertFrom-Json) |
  ForEach-Object { $out[$_.OutputKey] = $_.OutputValue }

Step 'Build the web app'
Push-Location web
npm.cmd ci --no-audit --no-fund; Need ($LASTEXITCODE -eq 0) 'npm ci failed'
npm.cmd run build; Need ($LASTEXITCODE -eq 0) 'build failed'
# Public values only: region and app client id. No secrets.
@{region = $out.Region; userPoolClientId = $out.UserPoolClientId} | ConvertTo-Json -Compress |
  Set-Content -NoNewline -Encoding ascii dist\wg-config.json
Pop-Location

Step 'Upload and refresh CloudFront'
aws s3 sync web\dist "s3://$($out.BucketName)" --delete --region $Region; Need ($LASTEXITCODE -eq 0) 'upload failed'
aws cloudfront create-invalidation --distribution-id $out.DistributionId --paths '/*' | Out-Null

Write-Host "`nDone. Site: $($out.SiteUrl)" -ForegroundColor Green
Write-Host "Create sign-in users with: deploy\aws\add-user.ps1 -UserPoolId $($out.UserPoolId) -Region $Region -UserName demo-gas-A"
Write-Host "The backend follows origin/${Branch}: pushes reach it within about 3 minutes. Rerun this script for web changes."
Write-Host "Backend log (no SSH, only if deployed with -SsmRole true): aws ssm start-session --target $($out.BackendInstanceId) --region $Region, then: sudo journalctl -u wg-gateway -u wg-backend -n 50"
