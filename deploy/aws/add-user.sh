#!/usr/bin/env bash
# Create or reset one Cognito sign-in user named after a demo role (demo-gas-A, demo-duty, ...).
#   bash deploy/aws/add-user.sh <UserPoolId> demo-gas-A
# The password is typed hidden and never stored or printed.
set -euo pipefail
POOL="${1:?UserPoolId}"; USER_NAME="${2:?user name, e.g. demo-gas-A}"
REGION="${AWS_REGION:-$(aws configure get region)}"
[[ "$USER_NAME" =~ ^demo-[A-Za-z]+(-[AB])?$ ]] || { echo 'Use a demo role name such as demo-gas-A or demo-duty.'; exit 1; }
read -rsp "Password for $USER_NAME (12+ chars, upper, lower, digit): " PASS; echo
aws cognito-idp admin-create-user --region "$REGION" --user-pool-id "$POOL" --username "$USER_NAME" \
  --message-action SUPPRESS >/dev/null 2>&1 || true
aws cognito-idp admin-set-user-password --region "$REGION" --user-pool-id "$POOL" --username "$USER_NAME" \
  --password "$PASS" --permanent || { echo 'STOPPED: password rejected (check the rules).'; exit 1; }
unset PASS; echo "OK  $USER_NAME can sign in."
