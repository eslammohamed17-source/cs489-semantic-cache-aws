#!/usr/bin/env bash
# Starts the experiment pipeline on the EC2 worker through SSM Run Command (no SSH), as a transient
# systemd unit so it keeps running after this command returns.
#   ./infra/aws/run-experiments.sh                         new run, all jobs
#   ./infra/aws/run-experiments.sh run-20261218-1500 "make_figures build_report"   resume / rerun jobs
# Follow it with:  aws logs tail /semcache/pipeline --follow     or   ./infra/aws/status.sh
source "$(dirname "$0")/common.sh"
RUN_ID="${1:-run-$(date -u +%Y%m%d-%H%M%S)}"
JOBS="${2:-}"
WID="$(worker_id)"
state="$(aws ec2 describe-instances --instance-ids "$WID" --query 'Reservations[0].Instances[0].State.Name' --output text)"
if [ "$state" != "running" ]; then
  echo "worker $WID is $state - starting it"; aws ec2 start-instances --instance-ids "$WID" >/dev/null
  aws ec2 wait instance-status-ok --instance-ids "$WID"
fi
ssm_run "$WID" "set -e
test -f /opt/semcache/READY || { echo 'worker bootstrap not finished yet - see ./infra/aws/status.sh'; exit 1; }
unit=semcache-$RUN_ID-\$(date +%H%M%S)
log=/opt/semcache/logs/$RUN_ID.log
systemctl reset-failed 'semcache-run-*' 2>/dev/null || true
if [ -f \$log ]; then n=\$(ls /opt/semcache/logs/$RUN_ID.part*.log 2>/dev/null | wc -l); mv \$log /opt/semcache/logs/$RUN_ID.part\$((n+1)).log; fi
systemd-run --unit \"\$unit\" --uid ubuntu --gid ubuntu --setenv HOME=/home/ubuntu \
  --setenv JOBS='$JOBS' --setenv LOG_FILE=\$log --working-directory /opt/semcache \
  /bin/bash -c \"bash jobs/run_all.sh $RUN_ID >> \$log 2>&1\"
echo \"started \$unit on \$(hostname): run $RUN_ID, jobs: ${JOBS:-all}\""
echo "Dashboard: $(out AlbUrl)/results/$RUN_ID/      Live log: aws logs tail /$PROJECT/pipeline --follow"
