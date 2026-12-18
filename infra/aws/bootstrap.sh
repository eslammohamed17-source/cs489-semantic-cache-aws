#!/usr/bin/env bash
# First-boot setup of an EC2 instance. Called as root by the user data of the launch templates in
# infra/aws/semcache.yaml, after the code archive was copied from s3://<bucket>/deploy/.
#   bootstrap.sh worker   batch instance: preprocessing, fine-tuning, experiments, report, Docker image
#   bootstrap.sh web      Auto Scaling group instance: the cache gateway behind the ALB (port 8000)
#   bootstrap.sh update   re-install the code that is now in /opt/semcache (used by push-code.sh)
set -euo pipefail
MODE="$1"
APP=/opt/semcache
AWS=/snap/bin/aws
set -a; source /etc/semcache.env; set +a   # defines ROLE (worker|web) for this instance
export DEBIAN_FRONTEND=noninteractive
log() { echo "[bootstrap $(date -u +%T)] $*"; }

if [ "$MODE" = "update" ]; then
  chown -R ubuntu:ubuntu "$APP"
  sudo -u ubuntu -H "$APP/.venv/bin/pip" install -q -r "$APP/requirements.txt"
  if [ "$ROLE" = "web" ]; then
    cp "$APP/infra/aws/semcache-api.service" /etc/systemd/system/semcache-api.service
    systemctl daemon-reload && systemctl restart semcache-api
    for i in $(seq 1 90); do curl -fs http://127.0.0.1:8000/healthz >/dev/null && break; sleep 2; done
    curl -fs http://127.0.0.1:8000/healthz && echo
  else
    sudo -u ubuntu -H bash "$APP/infra/docs_setup.sh" | tail -n 1
  fi
  log "code updated on $ROLE"
  exit 0
fi
ROLE="$MODE"

log "role=$ROLE"
apt-get update -y -q
apt-get install -y -q python3-venv python3-dev build-essential curl jq

# CloudWatch agent: log files -> CloudWatch Logs, memory/disk -> CloudWatch metrics (namespace CWAgent)
if [ ! -x /opt/aws/amazon-cloudwatch-agent/bin/amazon-cloudwatch-agent-ctl ]; then
  curl -fsSL -o /tmp/cwa.deb https://amazoncloudwatch-agent.s3.amazonaws.com/ubuntu/amd64/latest/amazon-cloudwatch-agent.deb
  dpkg -i -E /tmp/cwa.deb
fi
mkdir -p "$APP/logs" /var/log/semcache
sed "s|__PROJECT__|$PROJECT|g" "$APP/infra/aws/cloudwatch-agent-$ROLE.json" \
  > /opt/aws/amazon-cloudwatch-agent/etc/semcache.json
/opt/aws/amazon-cloudwatch-agent/bin/amazon-cloudwatch-agent-ctl -a fetch-config -m ec2 -s \
  -c file:/opt/aws/amazon-cloudwatch-agent/etc/semcache.json

# demo API key: read from AWS Secrets Manager with the instance role (never stored in code)
if ! grep -q '^SEMCACHE_API_KEY=' /etc/semcache.env; then
  key="$($AWS secretsmanager get-secret-value --secret-id "$API_SECRET_ID" --query SecretString --output text)"
  echo "SEMCACHE_API_KEY=$key" >> /etc/semcache.env
fi
mkdir -p "$APP"/{data,results,.hf}
chown -R ubuntu:ubuntu "$APP" /var/log/semcache
chown ubuntu:ubuntu /etc/semcache.env
chmod 600 /etc/semcache.env

# Python environment. Web instances reuse the venv + model cache the worker published to S3, so a
# scale-out instance is ready in about a minute; otherwise it is built from requirements.txt.
if [ "$ROLE" = "web" ] && $AWS s3 cp "s3://$S3_BUCKET/deploy/venv-web.tar.gz" /tmp/venv.tgz --only-show-errors; then
  log "using prebuilt venv from S3"
  sudo -u ubuntu tar -xzf /tmp/venv.tgz -C "$APP"
else
  log "building venv"
  sudo -u ubuntu -H bash -c "cd $APP && python3 -m venv .venv && .venv/bin/pip install -q --upgrade pip wheel \
    && .venv/bin/pip install -q torch --index-url https://download.pytorch.org/whl/cpu \
    && .venv/bin/pip install -q -r requirements.txt"
fi
sudo -u ubuntu -H env HF_HOME="$APP/.hf" ROLE="$ROLE" "$APP/.venv/bin/python" - <<'EOF'
from sentence_transformers import SentenceTransformer
import os
models = ["sentence-transformers/all-MiniLM-L6-v2"]
if os.environ["ROLE"] == "worker":
    models.append("sentence-transformers/all-mpnet-base-v2")
for m in models:
    SentenceTransformer(m)
print("embedding models cached:", models)
EOF

if [ "$ROLE" = "web" ]; then
  cp "$APP/infra/aws/semcache-api.service" /etc/systemd/system/semcache-api.service
  systemctl daemon-reload
  systemctl enable --now semcache-api
  for i in $(seq 1 120); do curl -fs http://127.0.0.1:8000/healthz >/dev/null && break; sleep 2; done
  curl -fs http://127.0.0.1:8000/healthz && echo
  log "BOOTSTRAP DONE (web)"
  exit 0
fi

# ---- worker only: report/slide tools, Docker for the ECR image, publish the venv for the web group
sudo -u ubuntu -H bash "$APP/infra/docs_setup.sh"
if ! command -v docker >/dev/null; then
  apt-get install -y -q docker.io
  usermod -aG docker ubuntu
  systemctl enable --now docker
fi
if ! $AWS s3 ls "s3://$S3_BUCKET/deploy/venv-web.tar.gz" >/dev/null 2>&1; then
  log "publishing venv-web.tar.gz for fast web scale-out"
  tar -czf /tmp/venv-web.tgz -C "$APP" .venv .hf/hub/models--sentence-transformers--all-MiniLM-L6-v2
  $AWS s3 cp /tmp/venv-web.tgz "s3://$S3_BUCKET/deploy/venv-web.tar.gz" --only-show-errors
  rm -f /tmp/venv-web.tgz
fi
touch "$APP/READY"
log "BOOTSTRAP DONE (worker)"
