"""Xử lý sau buổi học (tài liệu kiến trúc mục 3; SRS 6.2–6.4).

Giai đoạn 1:
- Lambda `dispatcher`: nhận sự kiện IVS từ EventBridge, cập nhật 3 cột trạng thái trong RDS (S1.09).
  Lỗi giao sự kiện vào SQS DLQ sau khi EventBridge retry.
- Task definition `ffmpeg` (EXTRACT_AUDIO, S1.11): tải HLS của bản ghi, ghi derived/{session_id}/audio.m4a.
Giai đoạn 2 thêm state machine, Lambda các bước, reconciler.
"""

import pathlib

import aws_cdk as cdk
from aws_cdk import aws_ec2 as ec2
from aws_cdk import aws_ecs as ecs
from aws_cdk import aws_events as events
from aws_cdk import aws_events_targets as targets
from aws_cdk import aws_lambda as lambda_
from aws_cdk import aws_logs as logs
from aws_cdk import aws_rds as rds
from aws_cdk import aws_s3 as s3
from aws_cdk import aws_sqs as sqs
from aws_cdk.aws_ecr_assets import Platform
from constructs import Construct

ROOT = pathlib.Path(__file__).resolve().parents[2]


class PipelineStack(cdk.Stack):
    def __init__(self, scope: Construct, construct_id: str, *, vpc: ec2.IVpc, app_sg: ec2.ISecurityGroup,
                 db: rds.DatabaseInstance, recordings: s3.IBucket, cluster: ecs.ICluster, **kwargs) -> None:
        super().__init__(scope, construct_id, **kwargs)

        app_sg = ec2.SecurityGroup.from_security_group_id(self, "AppSgRef", app_sg.security_group_id, mutable=False)

        # --- Dispatcher sự kiện IVS ---
        dispatcher_dir = ROOT / "pipeline" / "lambdas" / "dispatcher"
        self.dispatcher = lambda_.Function(
            self, "Dispatcher",
            function_name="syncstream-dev-dispatcher",
            description="Su kien IVS -> 3 cot trang thai cua buoi hoc (SRS 6.2)",
            runtime=lambda_.Runtime.PYTHON_3_12,
            architecture=lambda_.Architecture.ARM_64,
            handler="handler.handler",
            code=lambda_.Code.from_asset(str(dispatcher_dir), exclude=["tests", "__pycache__", "*.md", ".pytest_cache"],
                                         bundling=cdk.BundlingOptions(
                image=lambda_.Runtime.PYTHON_3_12.bundling_image,
                platform="linux/arm64",
                command=["bash", "-c",
                         "pip install -r requirements.txt -t /asset-output --no-cache-dir -q"
                         " && cp handler.py /asset-output/"],
            )),
            vpc=vpc,
            vpc_subnets=ec2.SubnetSelection(subnet_type=ec2.SubnetType.PRIVATE_WITH_EGRESS),
            security_groups=[app_sg],
            timeout=cdk.Duration.seconds(30),
            memory_size=256,
            environment={
                "DB_HOST": db.db_instance_endpoint_address,
                "DB_NAME": "syncstream",
                "DB_SECRET_ARN": db.secret.secret_arn,
            },
            log_retention=logs.RetentionDays.ONE_MONTH,
        )
        db.secret.grant_read(self.dispatcher)

        dlq = sqs.Queue(self, "DispatcherDlq", queue_name="syncstream-dev-dispatcher-dlq",
                        retention_period=cdk.Duration.days(14), enforce_ssl=True)
        events.Rule(
            self, "IvsEvents",
            rule_name="syncstream-dev-ivs-events",
            description="Su kien luong va ghi hinh IVS -> dispatcher",
            event_pattern=events.EventPattern(
                source=["aws.ivs"],
                detail_type=["IVS Stream State Change", "IVS Recording State Change"]),
            targets=[targets.LambdaFunction(self.dispatcher, dead_letter_queue=dlq, retry_attempts=8,
                                            max_event_age=cdk.Duration.hours(2))],
        )

        # --- EXTRACT_AUDIO: ffmpeg trên Fargate ARM64, chạy theo việc ---
        self.ffmpeg_task = ecs.FargateTaskDefinition(
            self, "FfmpegTask", family="syncstream-dev-ffmpeg", cpu=1024, memory_limit_mib=2048,
            ephemeral_storage_gib=30,
            runtime_platform=ecs.RuntimePlatform(cpu_architecture=ecs.CpuArchitecture.ARM64,
                                                 operating_system_family=ecs.OperatingSystemFamily.LINUX),
        )
        self.ffmpeg_task.add_container(
            "ffmpeg",
            image=ecs.ContainerImage.from_asset(str(ROOT / "pipeline" / "ffmpeg"), platform=Platform.LINUX_ARM64),
            logging=ecs.LogDrivers.aws_logs(stream_prefix="ffmpeg", log_retention=logs.RetentionDays.ONE_MONTH),
            environment={"RECORDINGS_BUCKET": recordings.bucket_name},
        )
        # Chỉ đọc bản ghi gốc, chỉ ghi vào derived/ (bản ghi gốc không bị sửa, FR-08).
        recordings.grant_read(self.ffmpeg_task.task_role, "ivs/*")
        recordings.grant_read(self.ffmpeg_task.task_role, "test-recordings/*")
        recordings.grant_put(self.ffmpeg_task.task_role, "derived/*")

        cdk.CfnOutput(self, "DispatcherName", value=self.dispatcher.function_name)
        cdk.CfnOutput(self, "DispatcherDlqUrl", value=dlq.queue_url)
        cdk.CfnOutput(self, "FfmpegTaskDefinition", value=self.ffmpeg_task.task_definition_arn)
        cdk.CfnOutput(self, "FfmpegSubnets", value=",".join(
            s.subnet_id for s in vpc.select_subnets(subnet_type=ec2.SubnetType.PRIVATE_WITH_EGRESS).subnets))
        cdk.CfnOutput(self, "AppSgId", value=app_sg.security_group_id)
        cdk.CfnOutput(self, "ClusterName", value=cluster.cluster_name)
