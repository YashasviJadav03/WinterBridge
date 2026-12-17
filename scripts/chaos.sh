#!/usr/bin/env bash
set -euo pipefail

# Chaos drill: pause the stream-triggered planner Lambda, verify claims/cancels
# stay correct while plan shows out-of-date, then restore concurrency.

STACK_NAME="${STACK_NAME:-winterbridge-dev}"
REGION="${AWS_REGION:-ap-south-1}"
ACTION="${1:-drill}"

PLANNER_FN=$(aws cloudformation describe-stacks \
  --stack-name "$STACK_NAME" \
  --region "$REGION" \
  --query "Stacks[0].Outputs[?OutputKey=='PlannerFunctionName'].OutputValue" \
  --output text)

if [ "$ACTION" = "pause" ]; then
  aws lambda put-function-concurrency \
    --function-name "$PLANNER_FN" \
    --region "$REGION" \
    --reserved-concurrent-executions 0
  echo "Planner paused ($PLANNER_FN reserved concurrency = 0)."
elif [ "$ACTION" = "restore" ]; then
  aws lambda delete-function-concurrency \
    --function-name "$PLANNER_FN" \
    --region "$REGION"
  echo "Planner restored ($PLANNER_FN concurrency limit removed)."
else
  echo "Pausing planner $PLANNER_FN..."
  aws lambda put-function-concurrency \
    --function-name "$PLANNER_FN" \
    --region "$REGION" \
    --reserved-concurrent-executions 0
  echo "Planner paused. Mutate state or test UI now, then press Enter to restore..."
  read -r _
  aws lambda delete-function-concurrency \
    --function-name "$PLANNER_FN" \
    --region "$REGION"
  echo "Planner restored. Stream will catch up."
fi
