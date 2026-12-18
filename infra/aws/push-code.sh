#!/usr/bin/env bash
# Ships a code change: uploads the archive to S3, then updates the worker (and with --web every web
# instance) through SSM Run Command. New Auto Scaling instances always take the latest archive.
#   ./infra/aws/push-code.sh [--web]
source "$(dirname "$0")/common.sh"
upload_code
B="$(bucket)"
UPDATE="set -e
/snap/bin/aws s3 cp s3://$B/deploy/semcache-src.tar.gz /tmp/src.tgz --only-show-errors
tar -xzf /tmp/src.tgz -C /opt/semcache
bash /opt/semcache/infra/aws/bootstrap.sh update"
ssm_run "$(worker_id)" "$UPDATE"
if [ "${1:-}" = "--web" ]; then
  ssm_run role:web "$UPDATE"
fi
