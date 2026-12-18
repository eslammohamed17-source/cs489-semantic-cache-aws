#!/usr/bin/env bash
# Runs the experiment pipeline on the EC2 worker (started from CloudShell by infra/aws/run-experiments.sh
# through AWS Systems Manager; no SSH).
#   bash jobs/run_all.sh [RUN_ID]                                          (all jobs)
#   JOBS="exp_latency make_figures" bash jobs/run_all.sh run-20261218-1200   (resume a run)
# While it runs, a heartbeat metric SemCache/PipelineRunning tells the idle-stopper Lambda to leave the
# worker alone; the log goes to CloudWatch Logs (/semcache/pipeline) and, after every job, to S3.
set -euo pipefail
set -a; source /etc/semcache.env; set +a
export MALLOC_ARENA_MAX=2   # fewer glibc arenas: less memory fragmentation with PyTorch threads on 8 GiB
export RUN_ID="${1:-run-$(date -u +%Y%m%d-%H%M%S)}"
JOBS="${JOBS:-prepare_data finetune embed exp_threshold select_service_model exp_eviction exp_latency load_test build_image deploy_eks collect_evidence make_architecture make_drawio make_figures build_report build_slides}"
cd /opt/semcache
PY=.venv/bin/python
AWS=/snap/bin/aws
LOG_FILE="${LOG_FILE:-logs/$RUN_ID.log}"
mkdir -p "results/$RUN_ID" logs
.venv/bin/pip freeze > "results/$RUN_ID/pip_freeze.txt"

TOKEN=$(curl -fs -X PUT http://169.254.169.254/latest/api/token -H "X-aws-ec2-metadata-token-ttl-seconds: 21600")
IID=$(curl -fs -H "X-aws-ec2-metadata-token: $TOKEN" http://169.254.169.254/latest/meta-data/instance-id)
( while true; do
    $AWS cloudwatch put-metric-data --namespace "$CW_NAMESPACE" --metric-name PipelineRunning \
      --dimensions InstanceId="$IID" --value 1 --unit Count >/dev/null 2>&1 || true
    sleep 60
  done ) &
HEARTBEAT=$!
push_log() { [ -f "$LOG_FILE" ] && $AWS s3 cp "$LOG_FILE" "s3://$S3_BUCKET/results/$RUN_ID/pipeline.log" --only-show-errors || true; }
trap 'kill $HEARTBEAT 2>/dev/null || true; push_log' EXIT   # also uploads the log when a job fails

echo "RUN_ID=$RUN_ID  host=$(hostname)  instance=$IID  jobs: $JOBS"
for job in $JOBS; do
  echo "=== $(date -u +%FT%TZ) START $job"
  start=$(date +%s)
  if [ -f "jobs/$job.sh" ]; then bash "jobs/$job.sh"; else $PY "jobs/$job.py"; fi
  echo "=== $(date -u +%FT%TZ) END $job ($(( $(date +%s) - start ))s)"
  push_log
done
$AWS s3 cp "results/$RUN_ID/pip_freeze.txt" "s3://$S3_BUCKET/results/$RUN_ID/pip_freeze.txt" --only-show-errors
echo "=== ALL DONE $RUN_ID"
push_log
