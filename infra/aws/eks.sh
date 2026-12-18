#!/usr/bin/env bash
# Kubernetes layer (Amazon EKS), run from AWS CloudShell after the main stack:
#   bash infra/aws/eks.sh deploy    create/update stack semcache-eks (cluster ~12 min + node group ~4 min)
#   bash infra/aws/eks.sh status    cluster, nodes, pods, ALB targets on :8081
#   bash infra/aws/eks.sh delete    remove the EKS stack (the main stack is not touched)
# The gateway itself is deployed to the cluster by the pipeline job jobs/deploy_eks.sh on the EC2 worker:
#   bash infra/aws/run-experiments.sh <run-id> "deploy_eks"
source "$(dirname "$0")/common.sh"
EKS_STACK="${EKS_STACK:-$PROJECT-eks}"
res() { aws cloudformation describe-stack-resource --stack-name "$STACK" --logical-resource-id "$1" \
          --query StackResourceDetail.PhysicalResourceId --output text; }

case "${1:-status}" in
  deploy)
    WORKER_ROLE="$(res WorkerRole)"
    WORKER_ROLE_ARN="$(aws iam get-role --role-name "$WORKER_ROLE" --query Role.Arn --output text)"
    ALB_ARN="$(res LoadBalancer)"
    ALB_DNS="$(aws elbv2 describe-load-balancers --load-balancer-arns "$ALB_ARN" --query 'LoadBalancers[0].DNSName' --output text)"
    aws cloudformation deploy --stack-name "$EKS_STACK" --template-file "$HERE/eks.yaml" \
      --capabilities CAPABILITY_NAMED_IAM --no-fail-on-empty-changeset \
      --tags Project="$PROJECT" \
      --parameter-overrides Project="$PROJECT" VpcId="$(res Vpc)" \
        PrivateSubnetA="$(res PrivateSubnetA)" PrivateSubnetB="$(res PrivateSubnetB)" \
        AlbSecurityGroupId="$(res AlbSecurityGroup)" WorkerSecurityGroupId="$(res WorkerSecurityGroup)" \
        LoadBalancerArn="$ALB_ARN" LoadBalancerDns="$ALB_DNS" \
        ServePolicyArn="$(res ServePolicy)" WorkerRoleArn="$WORKER_ROLE_ARN" WorkerRoleName="$WORKER_ROLE"
    aws cloudformation describe-stacks --stack-name "$EKS_STACK" --query 'Stacks[0].Outputs' --output table
    # Register the managed node group's instances with the ALB target group (port 30080); new nodes join it too
    ASG="$(aws eks describe-nodegroup --cluster-name "$PROJECT-eks" --nodegroup-name "$PROJECT-nodes" \
            --query 'nodegroup.resources.autoScalingGroups[0].name' --output text)"
    TG="$(aws cloudformation describe-stacks --stack-name "$EKS_STACK" \
            --query "Stacks[0].Outputs[?OutputKey=='EksTargetGroupArn'].OutputValue" --output text)"
    aws autoscaling attach-load-balancer-target-groups --auto-scaling-group-name "$ASG" --target-group-arns "$TG"
    echo "node group $ASG attached to $TG"
    # kubectl in CloudShell (the console role is cluster admin through the creator access entry)
    aws eks update-kubeconfig --name "$PROJECT-eks" --alias "$PROJECT-eks" >/dev/null && kubectl get nodes -o wide || true
    ;;
  status)
    aws eks describe-cluster --name "$PROJECT-eks" \
      --query 'cluster.{name:name,status:status,version:version,endpoint:endpoint,platform:platformVersion}' --output table
    aws eks describe-nodegroup --cluster-name "$PROJECT-eks" --nodegroup-name "$PROJECT-nodes" \
      --query 'nodegroup.{status:status,instanceTypes:instanceTypes,scaling:scalingConfig,ami:amiType,release:releaseVersion}' --output json
    aws eks update-kubeconfig --name "$PROJECT-eks" --alias "$PROJECT-eks" >/dev/null 2>&1 || true
    kubectl get nodes -o wide 2>/dev/null || true
    kubectl -n "$PROJECT" get deploy,pods,svc,hpa -o wide 2>/dev/null || true
    TG="$(aws cloudformation describe-stacks --stack-name "$EKS_STACK" \
            --query "Stacks[0].Outputs[?OutputKey=='EksTargetGroupArn'].OutputValue" --output text)"
    aws elbv2 describe-target-health --target-group-arn "$TG" \
      --query 'TargetHealthDescriptions[].{target:Target.Id,port:Target.Port,az:Target.AvailabilityZone,state:TargetHealth.State}' --output table
    ;;
  delete)
    aws cloudformation delete-stack --stack-name "$EKS_STACK"
    echo "deleting $EKS_STACK (about 10 minutes): aws cloudformation wait stack-delete-complete --stack-name $EKS_STACK"
    ;;
  *) echo "usage: $0 deploy|status|delete"; exit 1 ;;
esac
