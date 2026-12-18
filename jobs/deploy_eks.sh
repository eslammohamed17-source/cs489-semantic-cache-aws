#!/usr/bin/env bash
# Pipeline step: deploy the gateway Docker image (Amazon ECR, built by build_image) to Kubernetes on
# Amazon EKS (cluster from infra/aws/eks.yaml), from the EC2 worker:
#   kubectl + kubeconfig (worker role = EKS access entry) -> metrics-server -> namespace, secret, Deployment,
#   NodePort Service, HorizontalPodAutoscaler, PodDisruptionBudget (infra/k8s/gateway.yaml) -> rollout ->
#   ALB :8081 health -> evidence files -> HPA load test (jobs/eks_hpa_test.py).
set -euo pipefail
set -a; source /etc/semcache.env; set +a
cd /opt/semcache
export PATH="/snap/bin:$HOME/.local/bin:$PATH"
AWS=/snap/bin/aws
OUT="results/$RUN_ID"
CLUSTER="$PROJECT-eks"
NS="$PROJECT"
export EKS_URL="${ALB_URL}:8081"
mkdir -p "$OUT" "$HOME/.local/bin"

# 1. kubectl matching the cluster's Kubernetes version
VER="$($AWS eks describe-cluster --name "$CLUSTER" --query cluster.version --output text)"
if ! kubectl version --client 2>/dev/null | grep -q "v$VER"; then
  REL="$(curl -fsSL "https://dl.k8s.io/release/stable-$VER.txt")"
  curl -fsSL -o "$HOME/.local/bin/kubectl" "https://dl.k8s.io/release/$REL/bin/linux/amd64/kubectl"
  chmod +x "$HOME/.local/bin/kubectl"
fi
$AWS eks update-kubeconfig --name "$CLUSTER" --alias "$CLUSTER" >/dev/null
echo "[eks] cluster $CLUSTER (Kubernetes $VER), kubectl $(kubectl version --client -o json | grep -m1 gitVersion | tr -d ' ",')"
kubectl get nodes -o wide

# 2. metrics-server (needed by the HorizontalPodAutoscaler): EKS add-on, else the upstream manifest
if ! kubectl -n kube-system get deploy metrics-server >/dev/null 2>&1; then
  $AWS eks create-addon --cluster-name "$CLUSTER" --addon-name metrics-server >/dev/null 2>&1 \
    && echo "[eks] metrics-server EKS add-on requested" \
    || kubectl apply -f https://github.com/kubernetes-sigs/metrics-server/releases/latest/download/components.yaml
  for i in $(seq 1 40); do kubectl -n kube-system get deploy metrics-server >/dev/null 2>&1 && break; sleep 10; done
fi
kubectl -n kube-system rollout status deploy/metrics-server --timeout=300s || true

# 3. namespace, API-key secret (from Secrets Manager via /etc/semcache.env), workload objects
kubectl create namespace "$NS" --dry-run=client -o yaml | kubectl apply -f -
umask 077; printf '%s' "$SEMCACHE_API_KEY" > /tmp/semcache-key
kubectl -n "$NS" create secret generic "$PROJECT-api-key" --from-file=key=/tmp/semcache-key \
  --dry-run=client -o yaml | kubectl apply -f -
rm -f /tmp/semcache-key; umask 022
export IMAGE="$ECR_REPO:latest"
.venv/bin/python -c "import os,string,sys; sys.stdout.write(string.Template(open(sys.argv[1]).read()).safe_substitute(os.environ))" \
  infra/k8s/gateway.yaml > "$OUT/k8s_gateway_applied.yaml"
kubectl apply -f "$OUT/k8s_gateway_applied.yaml"
kubectl -n "$NS" rollout restart deploy/"$PROJECT-gateway"   # pull the image of this run
kubectl -n "$NS" rollout status deploy/"$PROJECT-gateway" --timeout=900s

# 4. the node group's Auto Scaling group behind the ALB target group (idempotent; eks.sh does it too)
ASG="$($AWS eks describe-nodegroup --cluster-name "$CLUSTER" --nodegroup-name "$PROJECT-nodes" \
        --query 'nodegroup.resources.autoScalingGroups[0].name' --output text)"
TG="$($AWS elbv2 describe-target-groups --names "$PROJECT-eks-tg" --query 'TargetGroups[0].TargetGroupArn' --output text)"
$AWS autoscaling attach-load-balancer-target-groups --auto-scaling-group-name "$ASG" --target-group-arns "$TG" \
  || echo "[eks] (attach skipped - already attached by infra/aws/eks.sh)"
for i in $(seq 1 60); do
  if h=$(curl -fs --max-time 5 "$EKS_URL/healthz") && echo "$h" | grep -q '"provider":"Amazon EKS'; then break; fi
  sleep 10
done
echo "$h" > "$OUT/eks_healthz.json"
echo "[eks] gateway answers through the ALB on $EKS_URL: $(head -c 400 "$OUT/eks_healthz.json")"

# 5. evidence
{
  echo "# kubectl get nodes -o wide"; kubectl get nodes -o wide
  echo; echo "# kubectl -n $NS get deploy,rs,pods,svc,hpa,pdb -o wide"; kubectl -n "$NS" get deploy,rs,pods,svc,hpa,pdb -o wide
  echo; echo "# kubectl -n kube-system get pods -o wide"; kubectl -n kube-system get pods -o wide
  echo; echo "# kubectl top nodes / pods"; kubectl top nodes || true; kubectl -n "$NS" top pods || true
} > "$OUT/eks_kubectl.txt" 2>&1
$AWS eks describe-cluster --name "$CLUSTER" --query 'cluster.{name:name,version:version,status:status,platformVersion:platformVersion,endpointPublic:resourcesVpcConfig.endpointPublicAccess,endpointPrivate:resourcesVpcConfig.endpointPrivateAccess,subnets:resourcesVpcConfig.subnetIds,clusterSecurityGroup:resourcesVpcConfig.clusterSecurityGroupId,authMode:accessConfig.authenticationMode,logging:logging.clusterLogging[0].types}' > "$OUT/eks_cluster.json"
$AWS eks describe-nodegroup --cluster-name "$CLUSTER" --nodegroup-name "$PROJECT-nodes" --query 'nodegroup.{name:nodegroupName,status:status,instanceTypes:instanceTypes,amiType:amiType,capacityType:capacityType,scaling:scalingConfig,subnets:subnets,asg:resources.autoScalingGroups[0].name,release:releaseVersion}' > "$OUT/eks_nodegroup.json"
$AWS eks list-addons --cluster-name "$CLUSTER" > "$OUT/eks_addons.json"
$AWS eks list-pod-identity-associations --cluster-name "$CLUSTER" > "$OUT/eks_pod_identity.json"
$AWS elbv2 describe-target-health --target-group-arn "$TG" \
  --query 'TargetHealthDescriptions[].{target:Target.Id,port:Target.Port,az:Target.AvailabilityZone,state:TargetHealth.State}' > "$OUT/eks_targets.json"
for f in k8s_gateway_applied.yaml eks_healthz.json eks_kubectl.txt eks_cluster.json eks_nodegroup.json eks_addons.json eks_pod_identity.json eks_targets.json; do
  $AWS s3 cp "$OUT/$f" "s3://$S3_BUCKET/results/$RUN_ID/$f" --only-show-errors
done
cat "$OUT/eks_kubectl.txt"

# 6. Kubernetes autoscaling under load (HorizontalPodAutoscaler)
.venv/bin/python jobs/eks_hpa_test.py
