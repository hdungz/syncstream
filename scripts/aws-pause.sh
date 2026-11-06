#!/bin/sh
# Tạm dừng các phần tốn tiền theo giờ của môi trường dev khi không dùng (đêm, cuối tuần).
# Giữ nguyên dữ liệu và cấu hình; bật lại bằng scripts/aws-resume.sh.
#
#   AWS_PROFILE=hdung ./scripts/aws-pause.sh
#
# Còn tính tiền khi tạm dừng: ALB, IPv4 công khai của NAT, dung lượng RDS/S3, secret (~0,7 USD/ngày).
# RDS đã dừng sẽ tự bật lại sau 7 ngày (giới hạn của AWS).
set -eu
export AWS_REGION="${AWS_REGION:-ap-south-1}"

CLUSTER=syncstream-dev
SERVICE=syncstream-api

echo "== ECS: API về 0 task"
aws application-autoscaling register-scalable-target --service-namespace ecs \
  --resource-id "service/$CLUSTER/$SERVICE" --scalable-dimension ecs:service:DesiredCount \
  --min-capacity 0 --max-capacity 0 >/dev/null
aws ecs update-service --cluster "$CLUSTER" --service "$SERVICE" --desired-count 0 \
  --query 'service.desiredCount' --output text

echo "== RDS: dừng"
DB=$(aws rds describe-db-instances --query "DBInstances[?starts_with(DBInstanceIdentifier,'syncstream-dev')].DBInstanceIdentifier" --output text)
STATE=$(aws rds describe-db-instances --db-instance-identifier "$DB" --query 'DBInstances[0].DBInstanceStatus' --output text)
if [ "$STATE" = "available" ]; then
  aws rds stop-db-instance --db-instance-identifier "$DB" --query 'DBInstance.DBInstanceStatus' --output text
else
  echo "bỏ qua, đang ở trạng thái $STATE"
fi

echo "== NAT instance: dừng"
NAT=$(aws ec2 describe-instances --filters Name=tag:aws:cloudformation:stack-name,Values=SyncStream-dev-Network \
  Name=instance-state-name,Values=running --query 'Reservations[].Instances[].InstanceId' --output text)
if [ -n "$NAT" ]; then
  aws ec2 stop-instances --instance-ids $NAT --query 'StoppingInstances[].CurrentState.Name' --output text
else
  echo "bỏ qua, không có NAT đang chạy"
fi

echo "Xong. Bật lại: ./scripts/aws-resume.sh"
