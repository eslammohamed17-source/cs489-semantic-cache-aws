#!/usr/bin/env bash
# Ships a code change: uploads the archive to S3, then updates the worker (and with --web every web
# instance) through SSM Run Command. New Auto Scaling instances always take the latest archive.
#   ./infra/aws/push-code.sh [--web]
# Files are copied with cp --remove-destination (new inode), so a pipeline that is running keeps executing the
# copy of run_all.sh it already opened; the new code is used by the next job / the next run.
source "$(dirname "$0")/common.sh"
upload_code
B="$(bucket)"
UPDATE="set -e
if systemctl list-units --type=service --state=running 'semcache-run-*' --no-legend 2>/dev/null | grep -q semcache-run; then
  echo 'note: a pipeline run is active - files are replaced safely (new inodes); running jobs keep their code'
fi
/snap/bin/aws s3 cp s3://$B/deploy/semcache-src.tar.gz /tmp/src.tgz --only-show-errors
rm -rf /tmp/semcache-src && mkdir -p /tmp/semcache-src && tar -xzf /tmp/src.tgz -C /tmp/semcache-src
cp -a --remove-destination /tmp/semcache-src/. /opt/semcache/
bash /opt/semcache/infra/aws/bootstrap.sh update"
ssm_run "$(worker_id)" "$UPDATE"
if [ "${1:-}" = "--web" ]; then
  ssm_run role:web "$UPDATE"
fi
