"""Dữ liệu của SyncStream (SRS 6.1, 6.4; tài liệu kiến trúc mục 5).

- RDS PostgreSQL db.t4g.micro Single-AZ trong subnet db, chỉ nhận kết nối từ AppSg. Mật khẩu do RDS sinh, nằm trong Secrets Manager.
- Bucket ghi hình: riêng tư, SSE-S3, bắt buộc HTTPS, gửi sự kiện sang EventBridge.
  Bucket policy Deny trên ivs/* chưa thêm: làm sau khi ghi hình thử thành công (SRS mục 9, điểm 13).
- Recording configuration của IVS trỏ vào bucket; kênh theo buổi (do backend tạo) dùng chung cấu hình này.
"""

import pathlib

import aws_cdk as cdk
from aws_cdk import aws_ec2 as ec2
from aws_cdk import aws_ivs as ivs
from aws_cdk import aws_ivschat as ivschat
from aws_cdk import aws_logs as logs
from aws_cdk import aws_secretsmanager as secretsmanager
from aws_cdk import aws_rds as rds
from aws_cdk import aws_s3 as s3
from constructs import Construct


class DataStack(cdk.Stack):
    def __init__(self, scope: Construct, construct_id: str, *, vpc: ec2.IVpc, app_sg: ec2.ISecurityGroup, **kwargs) -> None:
        super().__init__(scope, construct_id, **kwargs)

        db_sg = ec2.SecurityGroup(self, "DbSg", vpc=vpc, description="SyncStream RDS: chi nhan tu AppSg", allow_all_outbound=False)
        db_sg.add_ingress_rule(app_sg, ec2.Port.tcp(5432), "PostgreSQL tu app")

        self.db = rds.DatabaseInstance(
            self, "Db",
            engine=rds.DatabaseInstanceEngine.postgres(version=rds.PostgresEngineVersion.VER_17),
            instance_type=ec2.InstanceType("t4g.micro"),
            vpc=vpc,
            vpc_subnets=ec2.SubnetSelection(subnet_type=ec2.SubnetType.PRIVATE_ISOLATED),
            security_groups=[db_sg],
            database_name="syncstream",
            credentials=rds.Credentials.from_generated_secret("syncstream_admin", secret_name="syncstream/dev/db"),
            allocated_storage=20,
            max_allocated_storage=30,
            storage_type=rds.StorageType.GP3,
            storage_encrypted=True,
            multi_az=False,
            publicly_accessible=False,
            backup_retention=cdk.Duration.days(1),
            deletion_protection=False,
            # Xóa stack thì giữ lại một snapshot, không mất dữ liệu.
            removal_policy=cdk.RemovalPolicy.SNAPSHOT,
            cloudwatch_logs_exports=["postgresql"],
            cloudwatch_logs_retention=cdk.aws_logs.RetentionDays.ONE_WEEK,
        )

        self.recordings = s3.Bucket(
            self, "Recordings",
            bucket_name=f"syncstream-recordings-{self.account}",
            block_public_access=s3.BlockPublicAccess.BLOCK_ALL,
            encryption=s3.BucketEncryption.S3_MANAGED,
            enforce_ssl=True,
            object_ownership=s3.ObjectOwnership.BUCKET_OWNER_ENFORCED,
            event_bridge_enabled=True,
            lifecycle_rules=[s3.LifecycleRule(abort_incomplete_multipart_upload_after=cdk.Duration.days(1))],
            # Bản ghi gốc không được mất khi xóa stack.
            removal_policy=cdk.RemovalPolicy.RETAIN,
        )

        self.recording_config = ivs.CfnRecordingConfiguration(
            self, "IvsRecording",
            name="syncstream-dev",
            destination_configuration=ivs.CfnRecordingConfiguration.DestinationConfigurationProperty(
                s3=ivs.CfnRecordingConfiguration.S3DestinationConfigurationProperty(bucket_name=self.recordings.bucket_name)),
            # Mất kết nối ngắn (rớt mạng) thì nối tiếp vào cùng một bản ghi; giá trị chốt sau S0.04.
            recording_reconnect_window_seconds=60,
            thumbnail_configuration=ivs.CfnRecordingConfiguration.ThumbnailConfigurationProperty(recording_mode="DISABLED"),
        )

        # --- Xem trực tiếp có xác thực (FR-06): cặp khóa ES384 ---
        # Public key nằm trong repo; private key chỉ ở secret này (đặt giá trị bằng put-secret-value, không qua template).
        public_key = (pathlib.Path(__file__).parent.parent / "keys" / "ivs-playback-public.pem").read_text()
        self.playback_key_pair = ivs.CfnPlaybackKeyPair(self, "IvsPlaybackKey", name="syncstream-dev",
                                                        public_key_material=public_key)
        self.playback_private_key = secretsmanager.Secret(
            self, "IvsPlaybackPrivateKey", secret_name="syncstream/dev/ivs-playback",
            description="Private key ES384 ky token xem IVS (cap voi IvsPlaybackKey)",
            removal_policy=cdk.RemovalPolicy.DESTROY,
        )

        # --- Log chat (FR-07): CloudWatch Logs thay cho S3 ---
        # Ghi log chat vào S3 làm IVS Chat tự sửa bucket policy, xung đột với bucket policy do CDK quản lý.
        chat_logs = logs.LogGroup(self, "ChatLogs", log_group_name="/syncstream/dev/ivs-chat",
                                  retention=logs.RetentionDays.ONE_MONTH, removal_policy=cdk.RemovalPolicy.DESTROY)
        self.chat_logging = ivschat.CfnLoggingConfiguration(
            self, "ChatLogging", name="syncstream-dev",
            destination_configuration=ivschat.CfnLoggingConfiguration.DestinationConfigurationProperty(
                cloud_watch_logs=ivschat.CfnLoggingConfiguration.CloudWatchLogsDestinationConfigurationProperty(
                    log_group_name=chat_logs.log_group_name)),
        )

        cdk.CfnOutput(self, "IvsPlaybackKeyArn", value=self.playback_key_pair.attr_arn)
        cdk.CfnOutput(self, "IvsPlaybackSecretName", value="syncstream/dev/ivs-playback")
        cdk.CfnOutput(self, "ChatLoggingConfigArn", value=self.chat_logging.attr_arn)
        cdk.CfnOutput(self, "DbEndpoint", value=self.db.db_instance_endpoint_address)
        cdk.CfnOutput(self, "DbSecretName", value="syncstream/dev/db")
        cdk.CfnOutput(self, "RecordingsBucket", value=self.recordings.bucket_name)
        cdk.CfnOutput(self, "IvsRecordingConfigArn", value=self.recording_config.attr_arn)
