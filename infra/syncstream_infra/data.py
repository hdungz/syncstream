"""Dữ liệu của SyncStream (SRS 6.1, 6.4; tài liệu kiến trúc mục 5).

- RDS PostgreSQL db.t4g.micro Single-AZ trong subnet db, chỉ nhận kết nối từ AppSg. Mật khẩu do RDS sinh, nằm trong Secrets Manager.
- Bucket ghi hình: riêng tư, SSE-S3, bắt buộc HTTPS, gửi sự kiện sang EventBridge.
  Bucket policy Deny s3:PutObject và s3:DeleteObject trên ivs/* cho mọi principal trừ service-linked role
  AWSServiceRoleForIVSRecordToS3 (S1.05; SRS mục 9, điểm 13; Kiến trúc mục 5.3).
- Recording configuration của IVS trỏ vào bucket; kênh theo buổi (do backend tạo) dùng chung cấu hình này.
"""

import os
import pathlib

import aws_cdk as cdk
from aws_cdk import aws_ec2 as ec2
from aws_cdk import aws_iam as iam
from aws_cdk import aws_ivs as ivs
from aws_cdk import aws_ivschat as ivschat
from aws_cdk import aws_logs as logs
from aws_cdk import aws_rds as rds
from aws_cdk import aws_s3 as s3
from aws_cdk import aws_secretsmanager as secretsmanager
from constructs import Construct

from .config import CONFIG

PLACEHOLDER_PUBLIC_KEY = (
    "-----BEGIN PUBLIC KEY-----\n"
    "MHYwEAYHKoZIzj0CAQYFK4EEACIDYgAE2a7W4fR6c7yR1A9k0V5Z8e1N2pQ4xL7m\n"
    "vB3nC8dF0gH2jK5lM9pR1sT4uV7wX0yZ3aB6cD9eF2gH5jK8lM1nP4qR7sT0uV3w\n"
    "-----END PUBLIC KEY-----\n"
)


class DataStack(cdk.Stack):
    def __init__(self, scope: Construct, construct_id: str, *, vpc: ec2.IVpc, app_sg: ec2.ISecurityGroup, **kwargs) -> None:
        super().__init__(scope, construct_id, **kwargs)

        is_dev = CONFIG.stage == "dev"
        db_secret_name = f"syncstream/{CONFIG.stage}/db"
        playback_secret_name = f"syncstream/{CONFIG.stage}/ivs-playback"
        chat_log_group_name = f"/syncstream/{CONFIG.stage}/ivs-chat"
        bucket_name = (
            f"syncstream-recordings-{self.account}"
            if is_dev
            else f"syncstream-recordings-{CONFIG.stage}-{self.account}"
        )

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
            credentials=rds.Credentials.from_generated_secret("syncstream_admin", secret_name=db_secret_name),
            allocated_storage=20,
            max_allocated_storage=30,
            storage_type=rds.StorageType.GP3,
            storage_encrypted=True,
            multi_az=False,
            publicly_accessible=False,
            backup_retention=cdk.Duration.days(1 if is_dev else 0),
            deletion_protection=False,
            # Môi trường dev giữ snapshot khi xóa stack; môi trường disposable (S3.09) xóa sạch.
            removal_policy=cdk.RemovalPolicy.SNAPSHOT if is_dev else cdk.RemovalPolicy.DESTROY,
            cloudwatch_logs_exports=["postgresql"],
            cloudwatch_logs_retention=cdk.aws_logs.RetentionDays.ONE_WEEK,
        )

        self.recordings = s3.Bucket(
            self, "Recordings",
            bucket_name=bucket_name,
            block_public_access=s3.BlockPublicAccess.BLOCK_ALL,
            encryption=s3.BucketEncryption.S3_MANAGED,
            enforce_ssl=True,
            object_ownership=s3.ObjectOwnership.BUCKET_OWNER_ENFORCED,
            event_bridge_enabled=True,
            lifecycle_rules=[s3.LifecycleRule(abort_incomplete_multipart_upload_after=cdk.Duration.days(1))],
            # Bản ghi gốc trên môi trường chính không được mất khi xóa stack; disposable thì xóa sạch.
            removal_policy=cdk.RemovalPolicy.RETAIN if is_dev else cdk.RemovalPolicy.DESTROY,
            auto_delete_objects=not is_dev,
        )

        # --- Bảo vệ bản ghi gốc ivs/* (S1.05; SRS mục 9, điểm 13; Kiến trúc mục 5.3) ---
        # Chặn mọi principal ghi đè hoặc xóa object dưới ivs/*, trừ đúng service-linked role mà IVS dùng để ghi hình.
        # Tên thật của service-linked role có hậu tố vùng (vd. AWSServiceRoleForIVSRecordToS3_ApSouth1, kiểm 13/11/2026),
        # nên dùng ArnNotLike với dấu *; so khớp tuyệt đối làm chính IVS bị chặn (Recording Start Failure, AccessDenied).
        ivs_slr_arn = f"arn:aws:iam::{self.account}:role/aws-service-role/ivs.amazonaws.com/AWSServiceRoleForIVSRecordToS3*"
        self.recordings.add_to_resource_policy(
            iam.PolicyStatement(
                sid="DenyModifyOriginalIvsRecordings",
                effect=iam.Effect.DENY,
                principals=[iam.AnyPrincipal()],
                actions=["s3:PutObject", "s3:DeleteObject"],
                resources=[self.recordings.arn_for_objects("ivs/*")],
                conditions={"ArnNotLike": {"aws:PrincipalArn": ivs_slr_arn}},
            )
        )
        # --- Xem lại (S2.07, FR-09; Kiến trúc mục 5.3): CloudFront đọc ivs/* qua Origin Access Control ---
        # Distribution nằm ở stack App (phụ thuộc stack này), nên không trỏ được ARN chính xác mà không tạo vòng
        # phụ thuộc; giới hạn theo distribution của chính tài khoản. Chỉ đọc, chỉ ivs/*; Deny ở trên vẫn giữ nguyên.
        self.recordings.add_to_resource_policy(
            iam.PolicyStatement(
                sid="AllowCloudFrontReadRecordings",
                principals=[iam.ServicePrincipal("cloudfront.amazonaws.com")],
                actions=["s3:GetObject"],
                resources=[self.recordings.arn_for_objects("ivs/*")],
                conditions={"ArnLike": {"aws:SourceArn": f"arn:aws:cloudfront::{self.account}:distribution/*"}},
            )
        )

        self.recording_config = ivs.CfnRecordingConfiguration(
            self, "IvsRecording",
            name=CONFIG.name_prefix,
            destination_configuration=ivs.CfnRecordingConfiguration.DestinationConfigurationProperty(
                s3=ivs.CfnRecordingConfiguration.S3DestinationConfigurationProperty(bucket_name=self.recordings.bucket_name)),
            # Mất kết nối ngắn (rớt mạng) thì nối tiếp vào cùng một bản ghi; giá trị chốt sau S0.04.
            recording_reconnect_window_seconds=60,
            thumbnail_configuration=ivs.CfnRecordingConfiguration.ThumbnailConfigurationProperty(recording_mode="DISABLED"),
        )

        # --- Xem trực tiếp có xác thực (FR-06): cặp khóa ES384 ---
        # Public key nằm trong repo; private key chỉ ở secret này (đặt giá trị bằng put-secret-value, không qua template).
        key_path = pathlib.Path(__file__).parent.parent / "keys" / "ivs-playback-public.pem"
        if key_path.exists():
            public_key = key_path.read_text()
        elif os.environ.get("CDK_SYNTH_PLACEHOLDER_KEY") == "1" or not is_dev:
            public_key = PLACEHOLDER_PUBLIC_KEY
        else:
            raise FileNotFoundError(
                f"Không tìm thấy {key_path} (do *.pem trong .gitignore chặn khi commit). "
                "Hãy tải PublicKeyMaterial từ stack SyncStream-dev-Data trên CloudFormation hoặc đặt "
                "CDK_SYNTH_PLACEHOLDER_KEY=1 khi chạy synth/pytest cục bộ."
            )
        self.playback_key_pair = ivs.CfnPlaybackKeyPair(self, "IvsPlaybackKey", name=CONFIG.name_prefix,
                                                        public_key_material=public_key)
        self.playback_private_key = secretsmanager.Secret(
            self, "IvsPlaybackPrivateKey", secret_name=playback_secret_name,
            description="Private key ES384 ky token xem IVS (cap voi IvsPlaybackKey)",
            removal_policy=cdk.RemovalPolicy.DESTROY,
        )

        # --- Log chat (FR-07): CloudWatch Logs thay cho S3 ---
        # Ghi log chat vào S3 làm IVS Chat tự sửa bucket policy, xung đột với bucket policy do CDK quản lý.
        chat_logs = logs.LogGroup(self, "ChatLogs", log_group_name=chat_log_group_name,
                                  retention=logs.RetentionDays.ONE_MONTH, removal_policy=cdk.RemovalPolicy.DESTROY)
        self.chat_logging = ivschat.CfnLoggingConfiguration(
            self, "ChatLogging", name=CONFIG.name_prefix,
            destination_configuration=ivschat.CfnLoggingConfiguration.DestinationConfigurationProperty(
                cloud_watch_logs=ivschat.CfnLoggingConfiguration.CloudWatchLogsDestinationConfigurationProperty(
                    log_group_name=chat_logs.log_group_name)),
        )

        cdk.CfnOutput(self, "IvsPlaybackKeyArn", value=self.playback_key_pair.attr_arn)
        cdk.CfnOutput(self, "IvsPlaybackSecretName", value=playback_secret_name)
        cdk.CfnOutput(self, "ChatLoggingConfigArn", value=self.chat_logging.attr_arn)
        cdk.CfnOutput(self, "DbEndpoint", value=self.db.db_instance_endpoint_address)
        cdk.CfnOutput(self, "DbSecretName", value=db_secret_name)
        cdk.CfnOutput(self, "RecordingsBucket", value=self.recordings.bucket_name)
        cdk.CfnOutput(self, "IvsRecordingConfigArn", value=self.recording_config.attr_arn)
