#!/usr/bin/env bash
# Creates or updates the whole stack (infra/aws/semcache.yaml) and ships the code to S3.
# Run in AWS CloudShell from the repository root:
#   ./infra/aws/deploy.sh
# Optional overrides: WORKER_TYPE=m7i-flex.large WEB_TYPE=c7i-flex.large WEB_MIN=2 WEB_MAX=4 FARGATE=1 \
#                     MODEL=amazon.nova-lite-v1:0 ALARM_EMAIL=you@example.com ./infra/aws/deploy.sh
source "$(dirname "$0")/common.sh"
WORKER_TYPE="${WORKER_TYPE:-m7i-flex.large}"
WEB_TYPE="${WEB_TYPE:-c7i-flex.large}"
WEB_MIN="${WEB_MIN:-2}"
WEB_MAX="${WEB_MAX:-4}"
FARGATE="${FARGATE:-0}"
MODEL="${MODEL:-amazon.nova-lite-v1:0}"
AZ_A="${AZ_A:-${REGION}a}"
AZ_B="${AZ_B:-${REGION}b}"

echo "== account / region"
aws sts get-caller-identity --query '{account:Account,arn:Arn}' --output table
echo "region: $REGION   availability zones: $AZ_A, $AZ_B"

echo "== EC2 on-demand vCPU quota (standard instance families)"
aws service-quotas get-service-quota --service-code ec2 --quota-code L-1216C47A \
  --query 'Quota.Value' --output text || true

echo "== Bedrock check: $MODEL"
aws bedrock-runtime converse --model-id "$MODEL" \
  --messages '[{"role":"user","content":[{"text":"Reply with the single word OK."}]}]' \
  --inference-config '{"maxTokens":5,"temperature":0}' --query '{reply:output.message.content[0].text,usage:usage}' --output json

echo "== deploying stack $STACK"
aws cloudformation deploy --stack-name "$STACK" --template-file "$HERE/semcache.yaml" \
  --capabilities CAPABILITY_NAMED_IAM --no-fail-on-empty-changeset \
  --tags Project="$PROJECT" \
  --parameter-overrides Project="$PROJECT" AzA="$AZ_A" AzB="$AZ_B" \
    WorkerInstanceType="$WORKER_TYPE" WebInstanceType="$WEB_TYPE" WebMinSize="$WEB_MIN" WebMaxSize="$WEB_MAX" \
    BedrockModelId="$MODEL" FargateDesiredCount="$FARGATE" AlarmEmail="${ALARM_EMAIL:-}"

echo "== shipping code"
upload_code
aws cloudformation describe-stacks --stack-name "$STACK" --query 'Stacks[0].Outputs' --output table
echo "The instances pick the code up from S3 and bootstrap themselves (worker ~10 min, web ~6 min)."
echo "Next: ./infra/aws/status.sh   then   ./infra/aws/run-experiments.sh"
