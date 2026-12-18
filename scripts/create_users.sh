#!/usr/bin/env bash
set -euo pipefail

# Creates the three synthetic demo users in Cognito using passwords from env vars.
# Required env vars: STACK_NAME, COORD_PW, VOLUNTEER1_PW, VOLUNTEER2_PW

STACK_NAME="${STACK_NAME:-winterbridge-dev}"
REGION="${AWS_REGION:-ap-south-1}"

: "${COORD_PW:?Set COORD_PW in environment}"
: "${VOLUNTEER1_PW:?Set VOLUNTEER1_PW in environment}"
: "${VOLUNTEER2_PW:?Set VOLUNTEER2_PW in environment}"

POOL=$(aws cloudformation describe-stacks \
  --stack-name "$STACK_NAME" \
  --region "$REGION" \
  --query "Stacks[0].Outputs[?OutputKey=='UserPoolId'].OutputValue" \
  --output text)

create_user() {
  local email="$1"
  local password="$2"
  local group="$3"

  aws cognito-idp admin-create-user \
    --user-pool-id "$POOL" \
    --region "$REGION" \
    --username "$email" \
    --message-action SUPPRESS >/dev/null || true

  aws cognito-idp admin-set-user-password \
    --user-pool-id "$POOL" \
    --region "$REGION" \
    --username "$email" \
    --password "$password" \
    --permanent

  aws cognito-idp admin-add-user-to-group \
    --user-pool-id "$POOL" \
    --region "$REGION" \
    --username "$email" \
    --group-name "$group"
}

create_user "${COORD_EMAIL:-coord@example.com}" "$COORD_PW" "coordinator"
create_user "${VOLUNTEER1_EMAIL:-volunteer1@example.com}" "$VOLUNTEER1_PW" "volunteer"
create_user "${VOLUNTEER2_EMAIL:-volunteer2@example.com}" "$VOLUNTEER2_PW" "volunteer"
if [ -n "${VIEWER_PW:-}" ]; then
  create_user "${VIEWER_EMAIL:-viewer@example.com}" "$VIEWER_PW" "viewer"
fi

echo "Created/updated users in pool $POOL"
