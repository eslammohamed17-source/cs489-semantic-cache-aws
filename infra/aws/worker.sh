#!/usr/bin/env bash
# Start / stop the batch worker (the idle-stopper Lambda also stops it after 45 idle minutes), or scale
# the web tier down to zero and back for the night.
#   ./infra/aws/worker.sh start|stop|status
#   ./infra/aws/worker.sh web-off|web-on        (web Auto Scaling group to 0 / back to 2-4)
#   ./infra/aws/worker.sh apikey                 (demo API key from Secrets Manager)
source "$(dirname "$0")/common.sh"
WID="$(worker_id)"
case "${1:-status}" in
  start)  aws ec2 start-instances --instance-ids "$WID" --output text; aws ec2 wait instance-running --instance-ids "$WID"; echo "worker running" ;;
  stop)   aws ec2 stop-instances --instance-ids "$WID" --output text; echo "worker stopping" ;;
  status) aws ec2 describe-instances --instance-ids "$WID" --query 'Reservations[0].Instances[0].[InstanceId,State.Name,InstanceType]' --output text ;;
  web-off) aws autoscaling update-auto-scaling-group --auto-scaling-group-name "$PROJECT-web-asg" --min-size 0 --desired-capacity 0
           aws ecs update-service --cluster "$PROJECT-cluster" --service "$PROJECT-gateway" --desired-count 0 >/dev/null; echo "web tier and Fargate scaled to 0" ;;
  web-on)  aws autoscaling update-auto-scaling-group --auto-scaling-group-name "$PROJECT-web-asg" --min-size 2 --max-size 4 --desired-capacity 2
           aws ecs update-service --cluster "$PROJECT-cluster" --service "$PROJECT-gateway" --desired-count 1 >/dev/null; echo "web tier back to 2 instances, Fargate to 1 task" ;;
  apikey) echo "API key for the demo page: $(aws secretsmanager get-secret-value --secret-id "$(out ApiKeySecretArn)" --query SecretString --output text)" ;;
  *) echo "usage: $0 start|stop|status|web-off|web-on|apikey"; exit 1 ;;
esac
