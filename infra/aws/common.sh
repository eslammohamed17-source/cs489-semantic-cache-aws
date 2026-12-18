#!/usr/bin/env bash
# Shared helpers for the scripts that run in AWS CloudShell (bash). Nothing here needs SSH or keys:
# CloudShell is signed in as the console user, the instances are reached through AWS Systems Manager.
set -euo pipefail
STACK="${STACK:-semcache}"
PROJECT="${PROJECT:-semcache}"
export AWS_DEFAULT_REGION="${AWS_REGION:-${AWS_DEFAULT_REGION:-us-east-1}}"
REGION="$AWS_DEFAULT_REGION"
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$HERE/../.." && pwd)"

out() {  # stack output value
  aws cloudformation describe-stacks --stack-name "$STACK" \
    --query "Stacks[0].Outputs[?OutputKey=='$1'].OutputValue" --output text
}
bucket() {
  aws cloudformation describe-stack-resource --stack-name "$STACK" --logical-resource-id DataBucket \
    --query StackResourceDetail.PhysicalResourceId --output text
}
worker_id() { out WorkerInstanceId; }

pack_code() {
  tar --exclude='__pycache__' --exclude='node_modules' -czf /tmp/semcache-src.tar.gz -C "$ROOT" \
    src jobs service infra config tools Dockerfile requirements.txt requirements-serve.txt README.md
}
upload_code() {
  pack_code
  aws s3 cp /tmp/semcache-src.tar.gz "s3://$(bucket)/deploy/semcache-src.tar.gz" --only-show-errors
  echo "code archive uploaded to s3://$(bucket)/deploy/semcache-src.tar.gz ($(du -h /tmp/semcache-src.tar.gz | cut -f1))"
}

# ssm_run <instance-id | role:web | role:worker> <bash script text>
# Runs the script as root through SSM Run Command (AWS-RunShellScript) and prints each instance's output.
ssm_run() {
  local target="$1" script="$2" b64 cid tgt
  b64="$(printf '%s' "$script" | base64 -w0)"
  if [[ "$target" == role:* ]]; then
    tgt="Key=tag:Role,Values=${target#role:} Key=tag:Project,Values=$PROJECT"
  else
    tgt="Key=instanceids,Values=$target"
  fi
  # shellcheck disable=SC2086
  cid="$(aws ssm send-command --document-name AWS-RunShellScript --comment "$PROJECT" \
    --targets $tgt --timeout-seconds 3600 \
    --parameters "{\"commands\":[\"echo $b64 | base64 -d > /tmp/semcache-cmd.sh && bash /tmp/semcache-cmd.sh\"],\"executionTimeout\":[\"3600\"]}" \
    --query Command.CommandId --output text)"
  local status=""
  for _ in $(seq 1 720); do
    sleep 5
    status="$(aws ssm list-commands --command-id "$cid" --query 'Commands[0].Status' --output text)"
    case "$status" in Success|Failed|Cancelled|TimedOut) break ;; esac
  done
  aws ssm list-command-invocations --command-id "$cid" --details \
    --query 'CommandInvocations[].[InstanceId,Status,CommandPlugins[0].Output]' --output text
  [ "$status" = "Success" ]
}
