#!/usr/bin/env bash
# Pipeline step (bonus C1): build the gateway Docker image on the EC2 worker, push it to Amazon ECR and
# roll it out to the ECS Fargate service behind the ALB (listener 8080). The container reads the same
# s3://<bucket>/deploy/service.json as the EC2 instances, so it serves the model chosen by the pipeline.
set -euo pipefail
set -a; source /etc/semcache.env; set +a
cd /opt/semcache
AWS=/snap/bin/aws
OUT="results/$RUN_ID"
REGISTRY="${ECR_REPO%%/*}"
TAG="$RUN_ID"

$AWS ecr get-login-password | docker login --username AWS --password-stdin "$REGISTRY"
t0=$(date +%s)
docker build -q -t "$ECR_REPO:$TAG" -t "$ECR_REPO:latest" -f Dockerfile .
build_s=$(( $(date +%s) - t0 ))
docker push -q "$ECR_REPO:$TAG"
docker push -q "$ECR_REPO:latest"
size_mb=$(docker image inspect "$ECR_REPO:$TAG" --format '{{.Size}}' | awk '{printf "%.0f", $1/1e6}')

$AWS ecs update-service --cluster "$ECS_CLUSTER" --service "$ECS_SERVICE" \
  --desired-count 1 --force-new-deployment >/dev/null
echo "[image] pushed $ECR_REPO:$TAG ($size_mb MB, build ${build_s}s); waiting for the Fargate task ..."
for i in $(seq 1 80); do
  if h=$(curl -fs --max-time 5 "$FARGATE_URL/healthz") && echo "$h" | grep -q '"provider":"AWS ECS Fargate"'; then
    break
  fi
  sleep 15
done
echo "$h" > "$OUT/fargate_healthz.json"
$AWS ecr describe-images --repository-name "${ECR_REPO#*/}" --image-ids imageTag="$TAG" \
  --query 'imageDetails[0].{digest:imageDigest,pushed:imagePushedAt,size_bytes:imageSizeInBytes,tags:imageTags,scan:imageScanStatus.status}' \
  > "$OUT/ecr_image.json"
$AWS ecs describe-services --cluster "$ECS_CLUSTER" --services "$ECS_SERVICE" \
  --query 'services[0].{status:status,desired:desiredCount,running:runningCount,launchType:launchType,taskDefinition:taskDefinition,deployments:deployments[].{status:status,rollout:rolloutState,running:runningCount}}' \
  > "$OUT/ecs_service.json"
printf '{"image":"%s:%s","build_seconds":%s,"image_size_mb":%s}\n' "$ECR_REPO" "$TAG" "$build_s" "$size_mb" > "$OUT/image_build.json"
for f in fargate_healthz.json ecr_image.json ecs_service.json image_build.json; do
  $AWS s3 cp "$OUT/$f" "s3://$S3_BUCKET/results/$RUN_ID/$f" --only-show-errors
done
echo "[image] Fargate gateway answers on $FARGATE_URL: $(cat "$OUT/fargate_healthz.json" | head -c 300)"
