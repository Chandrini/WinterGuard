# Create (or reset) one Cognito sign-in user named after a demo role, e.g. demo-gas-A or demo-duty.
# The password is typed hidden and is never written to disk or printed.
param(
  [Parameter(Mandatory=$true)][string]$UserPoolId,
  [Parameter(Mandatory=$true)][ValidatePattern('^demo-[A-Za-z]+(-[AB])?$')][string]$UserName,
  [string]$Region = ''
)
$ErrorActionPreference = 'Stop'
if (-not $Region) { $Region = "$(aws configure get region)".Trim() }
if (-not $Region) { Write-Host 'STOPPED: no region. Pass -Region or run aws configure.' -ForegroundColor Red; exit 1 }
$secure = Read-Host "Password for $UserName (12+ chars, upper, lower, digit)" -AsSecureString
$plain = [Runtime.InteropServices.Marshal]::PtrToStringAuto([Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure))
aws cognito-idp admin-create-user --region $Region --user-pool-id $UserPoolId --username $UserName --message-action SUPPRESS 2>$null | Out-Null
aws cognito-idp admin-set-user-password --region $Region --user-pool-id $UserPoolId --username $UserName --password $plain --permanent
if ($LASTEXITCODE -ne 0) { Write-Host 'STOPPED: could not set the password (check the password rules).' -ForegroundColor Red; exit 1 }
$plain = $null
Write-Host "OK  $UserName can sign in." -ForegroundColor Green
