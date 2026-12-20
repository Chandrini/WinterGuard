#!/usr/bin/env bash
# WinterGuard: deploy or update the whole AWS stack from AWS CloudShell (already signed in).
#   bash deploy/aws/deploy.sh you@example.com
# Optional environment: BRANCH (default integration/b-baseline), STACK (default winterguard),
#   SSM_ROLE=true (only if your account can create IAM roles), DIST_ZIP=~/dist.zip (skip the build
#   and upload a web/dist you built on your laptop, zipped and uploaded via CloudShell Actions > Upload file).
# Uses the console's current region. Never prints secrets. Safe to rerun: it updates in place.
set -euo pipefail
EMAIL="${1:?usage: bash deploy/aws/deploy.sh <email for the cost alarm>}"
STACK="${STACK:-winterguard}"
BRANCH="${BRANCH:-integration/b-baseline}"
REPO="${REPO:-https://github.com/Chandrini/WinterGuard.git}"
SSM_ROLE="${SSM_ROLE:-false}"
REGION="${AWS_REGION:-$(aws configure get region || true)}"
step() { printf '\n== %s\n' "$*"; }
stop() { printf 'STOPPED: %s\n' "$*" >&2; exit 1; }
[ -n "$REGION" ] || stop 'No region. Pick a region in the console top bar, then reopen CloudShell.'

step "Account and region"
aws sts get-caller-identity --query Account --output text >/dev/null || stop 'CloudShell is not signed in.'
echo "region=$REGION stack=$STACK branch=$BRANCH"

step "Fresh copy of $BRANCH from GitHub (the EC2 host follows the same branch)"
WORK=/tmp/wg-deploy
rm -rf "$WORK"; git clone --quiet --depth 1 --branch "$BRANCH" "$REPO" "$WORK" || stop "Branch $BRANCH not on GitHub. Push it first."
cd "$WORK"; echo "commit $(git rev-parse --short HEAD)"

step "CloudFront origin-facing prefix list"
PL=$(aws ec2 describe-managed-prefix-lists --region "$REGION" \
  --filters Name=prefix-list-name,Values=com.amazonaws.global.cloudfront.origin-facing \
  --query 'PrefixLists[0].PrefixListId' --output text)
[[ "$PL" == pl-* ]] || stop "No CloudFront prefix list in $REGION (or EC2 read is denied)."

step "Origin secret (kept in your CloudShell home, reused on updates)"
SECRET_FILE="$HOME/.winterguard-origin-secret"
if [ ! -s "$SECRET_FILE" ]; then
  (umask 077; python3 -c 'import secrets,string; a=string.ascii_letters+string.digits; print("".join(secrets.choice(a) for _ in range(48)), end="")' > "$SECRET_FILE")
fi

step "CloudFormation stack (first run about 10-15 min)"
aws cloudformation deploy --region "$REGION" --stack-name "$STACK" \
  --template-file deploy/aws/winterguard.yaml --capabilities CAPABILITY_IAM --no-fail-on-empty-changeset \
  --parameter-overrides "OriginSecret=$(cat "$SECRET_FILE")" "CloudFrontPrefixListId=$PL" \
  "BudgetEmail=$EMAIL" "RepoBranch=$BRANCH" "CreateSsmRole=$SSM_ROLE" \
  || stop "Stack failed. Console > CloudFormation > $STACK > Events shows the first red line: send it to Claude."
out() { aws cloudformation describe-stacks --region "$REGION" --stack-name "$STACK" \
  --query "Stacks[0].Outputs[?OutputKey=='$1'].OutputValue" --output text; }
BUCKET=$(out BucketName); DIST_ID=$(out DistributionId); POOL=$(out UserPoolId)
CLIENT=$(out UserPoolClientId); SITE=$(out SiteUrl); DEPLOYED=$(out DeployedBranch)
[ "$DEPLOYED" = "$BRANCH" ] || echo "WARNING: the EC2 host follows $DEPLOYED, not $BRANCH (user data runs once). Keep merging into $DEPLOYED."

step "Web app"
if [ -n "${DIST_ZIP:-}" ]; then
  rm -rf web/dist && mkdir -p web/dist && unzip -q "$DIST_ZIP" -d web/dist
  [ -f web/dist/index.html ] || { [ -f web/dist/dist/index.html ] && mv web/dist/dist/* web/dist/; }
  [ -f web/dist/index.html ] || stop "$DIST_ZIP has no index.html"
else
  need() { node -e 'const [a,b]=process.versions.node.split(".").map(Number);process.exit(a>22||a===22&&b>=12||a===20&&b>=19?0:1)' 2>/dev/null; }
  if ! need; then
    ARCH=$(uname -m); [ "$ARCH" = aarch64 ] && ARCH=arm64 || ARCH=x64
    NAME=$(curl -fsSL https://nodejs.org/dist/latest-v22.x/SHASUMS256.txt | awk "/linux-$ARCH.tar.xz/{print \$2}")
    echo "installing $NAME into /tmp (CloudShell's Node is too old for Vite 7)"
    curl -fsSL "https://nodejs.org/dist/latest-v22.x/$NAME" | tar -xJ -C /tmp
    export PATH="/tmp/${NAME%.tar.xz}/bin:$PATH"
  fi
  (cd web && npm ci --no-audit --no-fund --loglevel=error && npm run build) || stop 'Web build failed.'
fi
printf '{"region":"%s","userPoolClientId":"%s"}' "$REGION" "$CLIENT" > web/dist/wg-config.json   # public values only

step "Upload and refresh CloudFront"
aws s3 sync web/dist "s3://$BUCKET" --delete --region "$REGION" --only-show-errors
aws cloudfront create-invalidation --distribution-id "$DIST_ID" --paths '/*' --query Invalidation.Id --output text >/dev/null

printf '\nDone.\n  Site:        %s\n  User pool:   %s\n  Add a user:  bash deploy/aws/add-user.sh %s demo-gas-A\n' "$SITE" "$POOL" "$POOL"
printf '  Backend:     follows %s on GitHub; picks up new pushes within about 3 min. First boot needs 3-4 min.\n' "$DEPLOYED"
