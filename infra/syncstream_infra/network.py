"""Mạng của SyncStream (tài liệu kiến trúc mục 5.1).

- VPC 10.20.0.0/16 trên 2 AZ, mỗi AZ 3 subnet: public (ALB, NAT), app (ECS task, Lambda trong VPC), db (RDS, không ra internet).
- Một NAT instance t3.small (t4g.micro hết capacity ở ap-south-1a ngày 06/11/2026, t4g.small hết ngày 13/11/2026) thay cho NAT Gateway để tiết kiệm; đây là điểm lỗi đơn đã biết, có EC2 auto recovery.
- S3 gateway endpoint: task ffmpeg và API đọc/ghi S3 không đi qua NAT.
"""

import aws_cdk as cdk
from aws_cdk import aws_cloudwatch as cw
from aws_cdk import aws_cloudwatch_actions as cw_actions
from aws_cdk import aws_ec2 as ec2
from constructs import Construct


class NetworkStack(cdk.Stack):
    def __init__(self, scope: Construct, construct_id: str, **kwargs) -> None:
        super().__init__(scope, construct_id, **kwargs)

        nat = ec2.NatProvider.instance_v2(
            instance_type=ec2.InstanceType("t3.small"),
            # Ghim AMI (AL2023 x86_64, al2023-ami-2023.12.20261112.0, owner Amazon). Dùng "latest" thì mỗi khi AWS ra AMI
            # mới, deploy sẽ thay máy NAT và cắt mạng ra ngoài của API, Lambda. Muốn nâng AMI thì đổi ở đây, có chủ đích.
            # Đổi loại máy thì AMI phải cùng kiến trúc (t3 là x86_64, t4g là arm64).
            machine_image=ec2.MachineImage.generic_linux({"ap-south-1": "ami-04b0b8ee9ce90920a"}),
            default_allowed_traffic=ec2.NatTrafficDirection.OUTBOUND_ONLY,
        )

        self.vpc = ec2.Vpc(
            self, "Vpc",
            ip_addresses=ec2.IpAddresses.cidr("10.20.0.0/16"),
            max_azs=2,
            nat_gateways=1,
            nat_gateway_provider=nat,
            subnet_configuration=[
                ec2.SubnetConfiguration(name="public", subnet_type=ec2.SubnetType.PUBLIC, cidr_mask=24),
                ec2.SubnetConfiguration(name="app", subnet_type=ec2.SubnetType.PRIVATE_WITH_EGRESS, cidr_mask=22),
                ec2.SubnetConfiguration(name="db", subnet_type=ec2.SubnetType.PRIVATE_ISOLATED, cidr_mask=24),
            ],
            gateway_endpoints={"S3": ec2.GatewayVpcEndpointOptions(service=ec2.GatewayVpcEndpointAwsService.S3)},
        )

        # NAT instance chỉ nhận traffic từ trong VPC để chuyển ra internet.
        nat.security_group.add_ingress_rule(ec2.Peer.ipv4(self.vpc.vpc_cidr_block), ec2.Port.all_traffic(),
                                            "Traffic tu VPC ra internet qua NAT")

        # EC2 auto recovery: lỗi phần cứng phía AWS thì instance được dựng lại, giữ nguyên ENI và route.
        for i, gw in enumerate(nat.configured_gateways):
            cw.Alarm(
                self, f"NatRecover{i}",
                alarm_description="NAT instance hong phan cung: tu recover",
                metric=cw.Metric(namespace="AWS/EC2", metric_name="StatusCheckFailed_System",
                                 dimensions_map={"InstanceId": gw.gateway_id},
                                 statistic="Maximum", period=cdk.Duration.minutes(1)),
                evaluation_periods=2, threshold=1,
                comparison_operator=cw.ComparisonOperator.GREATER_THAN_OR_EQUAL_TO_THRESHOLD,
            ).add_alarm_action(cw_actions.Ec2Action(cw_actions.Ec2InstanceAction.RECOVER))

        # SG dùng chung cho mọi thứ chạy trong subnet app (API task, task ffmpeg, Lambda trong VPC).
        # Đặt ở stack mạng để stack dữ liệu tham chiếu được mà không tạo vòng phụ thuộc.
        self.app_sg = ec2.SecurityGroup(self, "AppSg", vpc=self.vpc, description="SyncStream app: API, ffmpeg, Lambda trong VPC",
                                        allow_all_outbound=True)

        cdk.CfnOutput(self, "VpcId", value=self.vpc.vpc_id)
