#!/bin/sh
# Bật lại môi trường dev đã tạm dừng bằng scripts/aws-pause.sh. Mất khoảng 5–10 phút (RDS lâu nhất).
#
#   AWS_PROFILE=hdung ./scripts/aws-resume.sh
set -eu
export AWS_REGION="${AWS_REGION:-ap-south-1}"

CLUSTER=syncstream-dev
SERVICE=syncstream-api

echo "== NAT instance: bật"
NAT=$(aws ec2 describe-instances --filters Name=tag:aws:cloudformation:stack-name,Values=SyncStream-dev-Network \
  Name=instance-state-name,Values=stopped --query 'Reservations[].Instances[].InstanceId' --output text)
[ -n "$NAT" ] && aws ec2 start-instances --instance-ids $NAT --query 'StartingInstances[].CurrentState.Name' --output text

echo "== RDS: bật và chờ sẵn sàng"
DB=$(aws rds describe-db-instances --query "DBInstances[?starts_with(DBInstanceIdentifier,'syncstream-dev')].DBInstanceIdentifier" --output text)
STATE=$(aws rds describe-db-instances --db-instance-identifier "$DB" --query 'DBInstances[0].DBInstanceStatus' --output text)
[ "$STATE" = "stopped" ] && aws rds start-db-instance --db-instance-identifier "$DB" --query 'DBInstance.DBInstanceStatus' --output text
aws rds wait db-instance-available --db-instance-identifier "$DB"

echo "== ECS: API 1–6 task (target tracking CPU 60%)"
aws application-autoscaling register-scalable-target --service-namespace ecs \
  --resource-id "service/$CLUSTER/$SERVICE" --scalable-dimension ecs:service:DesiredCount \
  --min-capacity 1 --max-capacity 6 >/dev/null
aws ecs update-service --cluster "$CLUSTER" --service "$SERVICE" --desired-count 1 \
  --query 'service.desiredCount' --output text
aws ecs wait services-stable --cluster "$CLUSTER" --services "$SERVICE"

echo "Xong. Kiểm tra: curl -s https://dq0e5fo2btoub.cloudfront.net/healthz"
