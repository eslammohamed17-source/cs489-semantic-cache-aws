#!/usr/bin/env bash
# One-screen status: worker state and bootstrap, web group and target health, Fargate, latest pipeline log.
#   ./infra/aws/status.sh [log-window, default 30m]
source "$(dirname "$0")/common.sh"
WID="$(worker_id)"
echo "== worker $WID: $(aws ec2 describe-instances --instance-ids "$WID" --query 'Reservations[0].Instances[0].[State.Name,InstanceType,Placement.AvailabilityZone]' --output text)"
echo "== web Auto Scaling group"
aws autoscaling describe-auto-scaling-groups --auto-scaling-group-names "$PROJECT-web-asg" \
  --query 'AutoScalingGroups[0].{desired:DesiredCapacity,min:MinSize,max:MaxSize,instances:Instances[].[InstanceId,AvailabilityZone,LifecycleState,HealthStatus]}' --output json
TG="$(aws elbv2 describe-target-groups --names "$PROJECT-web-tg" --query 'TargetGroups[0].TargetGroupArn' --output text)"
echo "== ALB target health"
aws elbv2 describe-target-health --target-group-arn "$TG" --query 'TargetHealthDescriptions[].[Target.Id,TargetHealth.State,TargetHealth.Reason]' --output text
echo "== Fargate service: $(aws ecs describe-services --cluster "$PROJECT-cluster" --services "$PROJECT-gateway" --query 'services[0].[desiredCount,runningCount]' --output text) (desired, running)"
echo "== bootstrap (last lines)"
aws logs tail "/$PROJECT/bootstrap" --since 3h 2>/dev/null | grep -E "BOOTSTRAP DONE|bootstrap .*role=|ERROR|Error" | tail -n 8 || true
echo "== pipeline log (last ${1:-30m})"
aws logs tail "/$PROJECT/pipeline" --since "${1:-30m}" 2>/dev/null | tail -n 25 || true
echo "Demo: $(out AlbUrl)    Fargate: $(out FargateUrl)    Dashboard: $(out DashboardUrl)"
