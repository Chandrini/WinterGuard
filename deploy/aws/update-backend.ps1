# Pull the latest pushed branch onto the EC2 host and restart the backend and gateway.
param([string]$StackName = 'winterguard', [string]$Region = 'ap-south-1')
$ErrorActionPreference = 'Stop'
$id = aws cloudformation describe-stacks --region $Region --stack-name $StackName --query "Stacks[0].Outputs[?OutputKey=='BackendInstanceId'].OutputValue" --output text
$cmd = aws ssm send-command --region $Region --instance-ids $id --document-name AWS-RunShellScript `
  --parameters 'commands=["sudo -u wg git -C /opt/wg/app pull --ff-only","systemctl restart wg-backend wg-gateway","sleep 8","systemctl is-active wg-backend wg-gateway","curl -s localhost:8080/healthz"]' `
  --query Command.CommandId --output text
Start-Sleep -Seconds 15
aws ssm get-command-invocation --region $Region --command-id $cmd --instance-id $id --query '[Status,StandardOutputContent,StandardErrorContent]' --output text
