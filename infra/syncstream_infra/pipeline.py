"""Xử lý sau buổi học, quan sát và triển khai (Kiến trúc mục 3, 5.3, 7.2, 8; SRS 6.2–6.5)."""

import pathlib
import shutil
import subprocess

import aws_cdk as cdk
from aws_cdk import aws_cloudwatch as cw
from aws_cdk import aws_cloudwatch_actions as cw_actions
from aws_cdk import aws_ec2 as ec2
from aws_cdk import aws_ecs as ecs
from aws_cdk import aws_elasticloadbalancingv2 as elbv2
from aws_cdk import aws_events as events
from aws_cdk import aws_events_targets as targets
from aws_cdk import aws_iam as iam
from aws_cdk import aws_lambda as lambda_
from aws_cdk import aws_logs as logs
from aws_cdk import aws_rds as rds
from aws_cdk import aws_s3 as s3
from aws_cdk import aws_scheduler as scheduler
from aws_cdk import aws_secretsmanager as secretsmanager
from aws_cdk import aws_sns as sns
from aws_cdk import aws_sns_subscriptions as sns_subs
from aws_cdk import aws_sqs as sqs
from aws_cdk import aws_stepfunctions as sfn
from aws_cdk.aws_ecr_assets import Platform
from constructs import Construct
import jsii

from .config import CONFIG

ROOT = pathlib.Path(__file__).resolve().parents[2]


@jsii.implements(cdk.ILocalBundling)
class _DispatcherLocalBundling:
    def __init__(self, source_dir: pathlib.Path) -> None:
        self._source_dir = source_dir

    def try_bundle(self, output_dir: str, *args, **kwargs) -> bool:
        try:
            subprocess.run(
                ["uv", "pip", "install", "--python-platform", "aarch64-unknown-linux-gnu",
                 "--python-version", "3.12", "--target", output_dir,
                 "-r", str(self._source_dir / "requirements.txt"), "--quiet"],
                check=True,
            )
            for py_file in self._source_dir.glob("*.py"):
                shutil.copy2(py_file, pathlib.Path(output_dir) / py_file.name)
            return True
        except Exception:
            return False


class PipelineStack(cdk.Stack):
    def __init__(self, scope: Construct, construct_id: str, *, vpc: ec2.IVpc, app_sg: ec2.ISecurityGroup,
                 db: rds.DatabaseInstance, recordings: s3.IBucket, cluster: ecs.ICluster,
                 alb: elbv2.IApplicationLoadBalancer | None = None,
                 api_service: ecs.FargateService | None = None, **kwargs) -> None:
        super().__init__(scope, construct_id, **kwargs)

        prefix = CONFIG.name_prefix
        app_sg = ec2.SecurityGroup.from_security_group_id(self, "AppSgRef", app_sg.security_group_id, mutable=False)
        vpc_subnets = ec2.SubnetSelection(subnet_type=ec2.SubnetType.PRIVATE_WITH_EGRESS)
        app_subnet_ids = vpc.select_subnets(subnet_type=ec2.SubnetType.PRIVATE_WITH_EGRESS).subnet_ids

        extract_audio_sm_name = f"{prefix}-extract-audio"
        pipeline_sm_name = f"{prefix}-pipeline"
        pipeline_sm_arn = f"arn:aws:states:{self.region}:{self.account}:stateMachine:{pipeline_sm_name}"
        extract_audio_exec_arn = f"arn:aws:states:{self.region}:{self.account}:execution:{extract_audio_sm_name}:*"
        pipeline_exec_arn = f"arn:aws:states:{self.region}:{self.account}:execution:{pipeline_sm_name}:*"

        # --- Gói code dùng chung cho dispatcher, publish, status-sync, reconciler ---
        dispatcher_dir = ROOT / "pipeline" / "lambdas" / "dispatcher"
        dispatcher_code = lambda_.Code.from_asset(
            str(dispatcher_dir), exclude=["tests", "__pycache__", "*.md", ".pytest_cache"],
            bundling=cdk.BundlingOptions(
                image=lambda_.Runtime.PYTHON_3_12.bundling_image,
                platform="linux/arm64",
                command=["bash", "-c",
                         "pip install -r requirements.txt -t /asset-output --no-cache-dir -q"
                         " && cp *.py /asset-output/"],
                local=_DispatcherLocalBundling(dispatcher_dir),
            ),
        )
        db_env = {
            "DB_HOST": db.db_instance_endpoint_address,
            "DB_NAME": "syncstream",
            "DB_SECRET_ARN": db.secret.secret_arn,
        }

        # --- Dispatcher sự kiện IVS ---
        self.dispatcher = lambda_.Function(
            self, "Dispatcher",
            function_name=f"{prefix}-dispatcher",
            description="Su kien IVS -> 3 cot trang thai cua buoi hoc va khoi dong pipeline (SRS 6.2)",
            runtime=lambda_.Runtime.PYTHON_3_12,
            architecture=lambda_.Architecture.ARM_64,
            handler="handler.handler",
            code=dispatcher_code,
            vpc=vpc, vpc_subnets=vpc_subnets, security_groups=[app_sg],
            timeout=cdk.Duration.seconds(30), memory_size=256,
            environment={**db_env, "STATE_MACHINE_ARN": pipeline_sm_arn},
            log_retention=logs.RetentionDays.ONE_MONTH,
        )
        db.secret.grant_read(self.dispatcher)
        self.dispatcher.add_to_role_policy(iam.PolicyStatement(
            actions=["states:StartExecution"], resources=[pipeline_sm_arn]))

        self.dlq = sqs.Queue(
            self, "DispatcherDlq", queue_name=f"{prefix}-dispatcher-dlq",
            retention_period=cdk.Duration.days(14), enforce_ssl=True)
        events.Rule(
            self, "IvsEvents",
            rule_name=f"{prefix}-ivs-events",
            description="Su kien luong va ghi hinh IVS -> dispatcher",
            event_pattern=events.EventPattern(
                source=["aws.ivs"],
                detail_type=["IVS Stream State Change", "IVS Recording State Change"]),
            targets=[targets.LambdaFunction(self.dispatcher, dead_letter_queue=self.dlq, retry_attempts=8,
                                            max_event_age=cdk.Duration.hours(2))],
        )
        if CONFIG.stage == "test":
            events.Rule(
                self, "TestIvsEvents",
                rule_name=f"{prefix}-test-ivs-events",
                description="Su kien gia lap E1 (syncstream.test) -> dispatcher",
                event_pattern=events.EventPattern(
                    source=["syncstream.test"],
                    detail_type=["IVS Stream State Change", "IVS Recording State Change"]),
                targets=[targets.LambdaFunction(self.dispatcher, dead_letter_queue=self.dlq, retry_attempts=8,
                                                max_event_age=cdk.Duration.hours(2))],
            )

        # --- EXTRACT_AUDIO: ffmpeg trên Fargate ARM64, chạy theo việc ---
        self.ffmpeg_task = ecs.FargateTaskDefinition(
            self, "FfmpegTask", family=f"{prefix}-ffmpeg", cpu=1024, memory_limit_mib=2048,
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
        # Chỉ đọc bản ghi gốc ivs/* (và test-recordings/* cho E1), chỉ ghi derived/*/audio.m4a.
        recordings.grant_read(self.ffmpeg_task.task_role, "ivs/*")
        recordings.grant_read(self.ffmpeg_task.task_role, "test-recordings/*")
        self.ffmpeg_task.task_role.add_to_principal_policy(iam.PolicyStatement(
            actions=["s3:PutObject"], resources=[recordings.arn_for_objects("derived/*/audio.m4a")]))

        # --- TRANSCRIBE: Lambda ngoài VPC ---
        transcribe_dir = ROOT / "pipeline" / "lambdas" / "transcribe_step"
        self.transcribe_step = lambda_.Function(
            self, "TranscribeStep",
            function_name=f"{prefix}-transcribe-step",
            description="TRANSCRIBE: tao/kiem tra job Transcribe ss-{session_id} va chia doan 30s (SRS 6.5)",
            runtime=lambda_.Runtime.PYTHON_3_12,
            architecture=lambda_.Architecture.ARM_64,
            handler="handler.handler",
            code=lambda_.Code.from_asset(str(transcribe_dir), exclude=["tests", "__pycache__", "*.md", ".pytest_cache"]),
            timeout=cdk.Duration.seconds(60), memory_size=256,
            environment={"RECORDINGS_BUCKET": recordings.bucket_name},
            log_retention=logs.RetentionDays.ONE_WEEK,
        )
        self.transcribe_step.add_to_role_policy(iam.PolicyStatement(
            actions=["transcribe:StartTranscriptionJob", "transcribe:GetTranscriptionJob", "transcribe:DeleteTranscriptionJob",
                     "transcribe:TagResource"],
            resources=[f"arn:aws:transcribe:{self.region}:{self.account}:transcription-job/ss-*"],
        ))
        self.transcribe_step.add_to_role_policy(iam.PolicyStatement(
            actions=["s3:GetObject"],
            resources=[recordings.arn_for_objects("derived/*/audio.m4a"),
                       recordings.arn_for_objects("derived/*/transcribe.json")],
        ))
        # Transcribe dùng quyền của người gọi: cần ListBucket trên bucket và PutObject nơi ghi kết quả
        # (tài liệu Transcribe, "Permissions required for IAM roles"). Trước khi tạo job, Transcribe ghi thử
        # một file kiểm tra quyền ghi, nên cấp cả derived/* và file kiểm tra ở gốc bucket. ivs/* vẫn được
        # bucket policy chặn ghi.
        self.transcribe_step.add_to_role_policy(iam.PolicyStatement(
            actions=["s3:ListBucket"], resources=[recordings.bucket_arn]))
        self.transcribe_step.add_to_role_policy(iam.PolicyStatement(
            actions=["s3:PutObject"],
            resources=[recordings.arn_for_objects("derived/*"),
                       recordings.arn_for_objects(".write_access_check_file.temp")],
        ))

        # --- SUMMARIZE: Lambda ngoài VPC, giới hạn concurrency = 3 ---
        # CDK tạo secret (giá trị ngẫu nhiên giữ chỗ); Lead đặt key thật bằng put-secret-value, không qua template.
        self.llm_secret = secretsmanager.Secret(
            self, "LlmApiKey", secret_name=f"syncstream/{CONFIG.stage}/llm",
            description="API key LLM cho Lambda summarize (dat gia tri bang put-secret-value)",
            removal_policy=cdk.RemovalPolicy.DESTROY,
        )
        summarize_dir = ROOT / "pipeline" / "lambdas" / "summarize"
        self.summarize = lambda_.Function(
            self, "Summarize",
            function_name=f"{prefix}-summarize",
            description="SUMMARIZE: goi LLM tom tat va chia chuong tu transcript.json (SRS 6.5)",
            runtime=lambda_.Runtime.PYTHON_3_12,
            architecture=lambda_.Architecture.ARM_64,
            handler="handler.handler",
            code=lambda_.Code.from_asset(str(summarize_dir), exclude=["tests", "__pycache__", "*.md", ".pytest_cache"]),
            timeout=cdk.Duration.seconds(300), memory_size=256,
            reserved_concurrent_executions=CONFIG.summarize_reserved_concurrency or None,
            environment={
                "RECORDINGS_BUCKET": recordings.bucket_name,
                "LLM_PROVIDER": CONFIG.llm_provider,
                "LLM_BASE_URL": CONFIG.llm_base_url,
                "LLM_SECRET_ARN": self.llm_secret.secret_arn,
                "LLM_MODEL": CONFIG.llm_model,
            },
            log_retention=logs.RetentionDays.ONE_WEEK,
        )
        self.llm_secret.grant_read(self.summarize)
        if CONFIG.llm_provider == "bedrock":
            # Policy 3 phần cho inference profile global (tài liệu Bedrock "Global cross-Region inference"):
            # profile ở region gọi, foundation model ở region gọi, foundation model global (ARN không có region).
            model_id = CONFIG.llm_model.split(".", 1)[1] if CONFIG.llm_model.startswith("global.") else CONFIG.llm_model
            profile_arn = f"arn:aws:bedrock:{self.region}:{self.account}:inference-profile/{CONFIG.llm_model}"
            self.summarize.add_to_role_policy(iam.PolicyStatement(
                actions=["bedrock:InvokeModel"], resources=[profile_arn],
                conditions={"StringEquals": {"aws:RequestedRegion": self.region}}))
            self.summarize.add_to_role_policy(iam.PolicyStatement(
                actions=["bedrock:InvokeModel"],
                resources=[f"arn:aws:bedrock:{self.region}::foundation-model/{model_id}"],
                conditions={"StringEquals": {"aws:RequestedRegion": self.region,
                                             "bedrock:InferenceProfileArn": profile_arn}}))
            self.summarize.add_to_role_policy(iam.PolicyStatement(
                actions=["bedrock:InvokeModel"],
                resources=[f"arn:aws:bedrock:::foundation-model/{model_id}"],
                conditions={"StringEquals": {"aws:RequestedRegion": "unspecified",
                                             "bedrock:InferenceProfileArn": profile_arn}}))
        self.summarize.add_to_role_policy(iam.PolicyStatement(
            actions=["s3:GetObject"], resources=[recordings.arn_for_objects("derived/*/transcript.json")]))
        self.summarize.add_to_role_policy(iam.PolicyStatement(
            actions=["s3:PutObject"], resources=[recordings.arn_for_objects("derived/*/summary.json")]))

        # --- PUBLISH: Lambda trong VPC ---
        self.publish = lambda_.Function(
            self, "Publish",
            function_name=f"{prefix}-publish",
            description="PUBLISH: ghi transcript_segments, chapters, summary vao RDS va dat READY",
            runtime=lambda_.Runtime.PYTHON_3_12,
            architecture=lambda_.Architecture.ARM_64,
            handler="publish.handler",
            code=dispatcher_code,
            vpc=vpc, vpc_subnets=vpc_subnets, security_groups=[app_sg],
            timeout=cdk.Duration.seconds(30), memory_size=256,
            environment={**db_env, "RECORDINGS_BUCKET": recordings.bucket_name},
            log_retention=logs.RetentionDays.ONE_WEEK,
        )
        db.secret.grant_read(self.publish)
        self.publish.add_to_role_policy(iam.PolicyStatement(
            actions=["s3:GetObject"],
            resources=[recordings.arn_for_objects("derived/*/transcript.json"),
                       recordings.arn_for_objects("derived/*/summary.json")],
        ))

        # --- Child State Machine: extract-audio (ecs:runTask.sync + CheckExitCode) ---
        extract_audio_role = iam.Role(
            self, "ExtractAudioRole", role_name=f"{prefix}-extract-audio-sfn",
            assumed_by=iam.ServicePrincipal("states.amazonaws.com"),
            description="Role cua child state machine extract-audio: chay Fargate task ffmpeg",
        )
        extract_audio_role.add_to_policy(iam.PolicyStatement(
            actions=["ecs:RunTask"],
            resources=[self.ffmpeg_task.task_definition_arn,
                       f"arn:aws:ecs:{self.region}:{self.account}:task-definition/{prefix}-ffmpeg:*"],
        ))
        extract_audio_role.add_to_policy(iam.PolicyStatement(
            actions=["ecs:StopTask", "ecs:DescribeTasks", "ecs:TagResource"], resources=["*"]))
        extract_audio_role.add_to_policy(iam.PolicyStatement(
            actions=["iam:PassRole"],
            resources=[self.ffmpeg_task.task_role.role_arn, self.ffmpeg_task.obtain_execution_role().role_arn],
        ))
        extract_audio_role.add_to_policy(iam.PolicyStatement(
            actions=["events:PutTargets", "events:PutRule", "events:DescribeRule"],
            resources=[f"arn:aws:events:{self.region}:{self.account}:rule/StepFunctionsGetEventsForECSTaskRule"],
        ))

        extract_audio_asl = (ROOT / "pipeline" / "statemachine" / "extract-audio.asl.json").read_text(encoding="utf-8")
        self.extract_audio_sm = sfn.CfnStateMachine(
            self, "ExtractAudioStateMachine",
            state_machine_name=extract_audio_sm_name, state_machine_type="STANDARD",
            role_arn=extract_audio_role.role_arn,
            definition_string=extract_audio_asl,
            definition_substitutions={
                "ClusterArn": cluster.cluster_arn,
                "FfmpegTaskDefinitionArn": self.ffmpeg_task.task_definition_arn,
                "PrivateSubnet1": app_subnet_ids[0],
                "PrivateSubnet2": app_subnet_ids[1],
                "SecurityGroupId": app_sg.security_group_id,
            },
        )
        self.extract_audio_sm.node.add_dependency(extract_audio_role)

        # --- Parent State Machine: pipeline (4 bước) ---
        pipeline_role = iam.Role(
            self, "PipelineRole", role_name=f"{prefix}-pipeline-sfn",
            assumed_by=iam.ServicePrincipal("states.amazonaws.com"),
            description="Role cua state machine cha: dieu phoi extract-audio, transcribe-step, summarize, publish",
        )
        pipeline_role.add_to_policy(iam.PolicyStatement(
            actions=["states:StartExecution"], resources=[self.extract_audio_sm.attr_arn]))
        pipeline_role.add_to_policy(iam.PolicyStatement(
            actions=["states:DescribeExecution", "states:StopExecution"], resources=[extract_audio_exec_arn]))
        pipeline_role.add_to_policy(iam.PolicyStatement(
            actions=["events:PutTargets", "events:PutRule", "events:DescribeRule"],
            resources=[f"arn:aws:events:{self.region}:{self.account}:rule/StepFunctionsGetEventsForStepFunctionsExecutionRule"],
        ))
        pipeline_role.add_to_policy(iam.PolicyStatement(
            actions=["lambda:InvokeFunction"],
            resources=[self.transcribe_step.function_arn, self.summarize.function_arn, self.publish.function_arn,
                       f"{self.transcribe_step.function_arn}:*", f"{self.summarize.function_arn}:*",
                       f"{self.publish.function_arn}:*"],
        ))

        pipeline_asl = (ROOT / "pipeline" / "statemachine" / "pipeline.asl.json").read_text(encoding="utf-8")
        self.state_machine = sfn.CfnStateMachine(
            self, "PipelineStateMachine",
            state_machine_name=pipeline_sm_name, state_machine_type="STANDARD",
            role_arn=pipeline_role.role_arn,
            definition_string=pipeline_asl,
            definition_substitutions={
                "ExtractAudioStateMachineArn": self.extract_audio_sm.attr_arn,
                "TranscribeStepFunctionArn": self.transcribe_step.function_arn,
                "SummarizeFunctionArn": self.summarize.function_arn,
                "PublishFunctionArn": self.publish.function_arn,
            },
        )
        self.state_machine.node.add_dependency(pipeline_role)

        # --- STATUS-SYNC: đồng bộ trạng thái execution về RDS ---
        self.status_sync = lambda_.Function(
            self, "StatusSync",
            function_name=f"{prefix}-status-sync",
            description="STATUS_SYNC: dong bo Step Functions Execution Status Change ve RDS (S2.05)",
            runtime=lambda_.Runtime.PYTHON_3_12,
            architecture=lambda_.Architecture.ARM_64,
            handler="status_sync.handler",
            code=dispatcher_code,
            vpc=vpc, vpc_subnets=vpc_subnets, security_groups=[app_sg],
            timeout=cdk.Duration.seconds(30), memory_size=256,
            environment=db_env,
            log_retention=logs.RetentionDays.ONE_WEEK,
        )
        db.secret.grant_read(self.status_sync)
        self.status_sync.add_to_role_policy(iam.PolicyStatement(
            actions=["states:DescribeExecution", "states:GetExecutionHistory"], resources=[pipeline_exec_arn]))

        events.Rule(
            self, "SfnStatusEvents",
            rule_name=f"{prefix}-sfn-status",
            description="Thay doi trang thai execution Step Functions -> status-sync",
            event_pattern=events.EventPattern(
                source=["aws.states"],
                detail_type=["Step Functions Execution Status Change"],
                detail={
                    "stateMachineArn": [self.state_machine.attr_arn],
                    "status": ["RUNNING", "SUCCEEDED", "FAILED", "TIMED_OUT", "ABORTED"],
                }),
            targets=[targets.LambdaFunction(self.status_sync, dead_letter_queue=self.dlq, retry_attempts=4,
                                            max_event_age=cdk.Duration.hours(1))],
        )

        # --- RECONCILER: chạy định kỳ mỗi 10 phút qua EventBridge Scheduler ---
        self.reconciler = lambda_.Function(
            self, "Reconciler",
            function_name=f"{prefix}-reconciler",
            description="RECONCILER: doi soat 4 truong hop lech trang thai va tu ket thuc buoi sau 30 phut (S2.05)",
            runtime=lambda_.Runtime.PYTHON_3_12,
            architecture=lambda_.Architecture.ARM_64,
            handler="reconciler.handler",
            code=dispatcher_code,
            vpc=vpc, vpc_subnets=vpc_subnets, security_groups=[app_sg],
            timeout=cdk.Duration.seconds(300), memory_size=256,
            environment={
                **db_env,
                "RECORDINGS_BUCKET": recordings.bucket_name,
                "STATE_MACHINE_ARN": self.state_machine.attr_arn,
            },
            log_retention=logs.RetentionDays.ONE_WEEK,
        )
        db.secret.grant_read(self.reconciler)
        self.reconciler.add_to_role_policy(iam.PolicyStatement(
            actions=["s3:GetObject"], resources=[recordings.arn_for_objects("ivs/*")]))
        self.reconciler.add_to_role_policy(iam.PolicyStatement(
            actions=["s3:ListBucket"], resources=[recordings.bucket_arn],
            conditions={"StringLike": {"s3:prefix": ["ivs/*"]}},
        ))
        self.reconciler.add_to_role_policy(iam.PolicyStatement(
            actions=["states:StartExecution"], resources=[self.state_machine.attr_arn]))
        self.reconciler.add_to_role_policy(iam.PolicyStatement(
            actions=["states:DescribeExecution", "states:GetExecutionHistory"], resources=[pipeline_exec_arn]))
        self.reconciler.add_to_role_policy(iam.PolicyStatement(
            actions=["ivs:GetStream", "ivs:StopStream", "ivs:ListChannels", "ivs:DeleteChannel",
                     "ivs:ListStreamKeys", "ivs:DeleteStreamKey", "ivs:ListTagsForResource"],
            resources=[f"arn:aws:ivs:{self.region}:{self.account}:*"],
        ))
        # S2.09: xóa phòng chat của buổi đã RECORDED (kênh xóa bằng ivs:DeleteChannel ở trên).
        self.reconciler.add_to_role_policy(iam.PolicyStatement(
            actions=["ivschat:DeleteRoom"], resources=[f"arn:aws:ivschat:{self.region}:{self.account}:room/*"]))

        scheduler_role = iam.Role(
            self, "ReconcilerSchedulerRole", role_name=f"{prefix}-reconciler-scheduler",
            assumed_by=iam.ServicePrincipal("scheduler.amazonaws.com"),
            description="Role de EventBridge Scheduler goi Lambda reconciler moi 10 phut",
        )
        self.reconciler.grant_invoke(scheduler_role)
        scheduler.CfnSchedule(
            self, "ReconcilerSchedule",
            name=f"{prefix}-reconciler",
            description="Chay reconciler moi 10 phut (Kiến trúc mục 7.2, NFR-10)",
            flexible_time_window=scheduler.CfnSchedule.FlexibleTimeWindowProperty(mode="OFF"),
            schedule_expression="rate(10 minutes)",
            state="ENABLED",
            target=scheduler.CfnSchedule.TargetProperty(
                arn=self.reconciler.function_arn, role_arn=scheduler_role.role_arn,
                retry_policy=scheduler.CfnSchedule.RetryPolicyProperty(maximum_retry_attempts=2)),
        )

        # --- S2.12: Quan sát, Cảnh báo và Bảng điều khiển (Kiến trúc mục 8) ---
        self.ecs_task_logs = logs.LogGroup(
            self, "EcsTaskLogs", log_group_name=f"/syncstream/{CONFIG.stage}/ecs-tasks",
            retention=logs.RetentionDays.ONE_WEEK, removal_policy=cdk.RemovalPolicy.DESTROY,
        )
        events.Rule(
            self, "EcsTaskStateRule",
            rule_name=f"{prefix}-ecs-task-state",
            description="Ghi su kien ECS Task State Change vao CloudWatch Logs de dem task ffmpeg (E1, NFR-06)",
            event_pattern=events.EventPattern(
                source=["aws.ecs"], detail_type=["ECS Task State Change"],
                detail={"clusterArn": [cluster.cluster_arn]}),
            targets=[targets.CloudWatchLogGroup(self.ecs_task_logs)],
        )

        self.alerts_topic = sns.Topic(
            self, "AlertsTopic", topic_name=f"{prefix}-alerts",
            display_name=f"SyncStream ({CONFIG.stage}) Alerts")
        if CONFIG.alert_email:
            self.alerts_topic.add_subscription(sns_subs.EmailSubscription(CONFIG.alert_email))
        alert_action = cw_actions.SnsAction(self.alerts_topic)

        missing_rec_metric = cw.Metric(
            namespace="SyncStream/Pipeline", metric_name="RecordingMissingAfterEnd",
            statistic="Sum", period=cdk.Duration.minutes(5))
        logs.MetricFilter(
            self, "RecordingMissingFilter",
            log_group=self.reconciler.log_group,
            metric_namespace="SyncStream/Pipeline", metric_name="RecordingMissingAfterEnd",
            filter_pattern=logs.FilterPattern.string_value("$.message", "=", "recording_missing_after_end"),
            metric_value="1",
        )
        rec_failure_metric = cw.Metric(
            namespace="SyncStream/Pipeline", metric_name="RecordingFailureEvents",
            statistic="Sum", period=cdk.Duration.minutes(5))
        logs.MetricFilter(
            self, "RecordingFailureFilter",
            log_group=self.dispatcher.log_group,
            metric_namespace="SyncStream/Pipeline", metric_name="RecordingFailureEvents",
            filter_pattern=logs.FilterPattern.any(
                logs.FilterPattern.string_value("$.recording_status", "=", "FAILED"),
                logs.FilterPattern.string_value("$.message", "=", "extra_recording_completed"),
            ),
            metric_value="1",
        )
        reconciler_fix_metric = cw.Metric(
            namespace="SyncStream/Pipeline", metric_name="ReconcilerFixes",
            statistic="Sum", period=cdk.Duration.minutes(10))

        # Alarm 1: Execution Step Functions cha bị FAILED / TIMED_OUT / ABORTED
        sfn_failed_expr = cw.MathExpression(
            expression="failed + timedout + aborted",
            using_metrics={
                "failed": cw.Metric(namespace="AWS/States", metric_name="ExecutionsFailed",
                                    dimensions_map={"StateMachineArn": self.state_machine.attr_arn},
                                    statistic="Sum", period=cdk.Duration.minutes(5)),
                "timedout": cw.Metric(namespace="AWS/States", metric_name="ExecutionsTimedOut",
                                      dimensions_map={"StateMachineArn": self.state_machine.attr_arn},
                                      statistic="Sum", period=cdk.Duration.minutes(5)),
                "aborted": cw.Metric(namespace="AWS/States", metric_name="ExecutionsAborted",
                                     dimensions_map={"StateMachineArn": self.state_machine.attr_arn},
                                     statistic="Sum", period=cdk.Duration.minutes(5)),
            },
            period=cdk.Duration.minutes(5),
        )
        sfn_failed_alarm = cw.Alarm(
            self, "PipelineFailedAlarm", alarm_name=f"{prefix}-pipeline-execution-failed",
            alarm_description="Step Functions execution cua buoi hoc bi FAILED/TIMED_OUT/ABORTED",
            metric=sfn_failed_expr, threshold=1, evaluation_periods=1,
            comparison_operator=cw.ComparisonOperator.GREATER_THAN_OR_EQUAL_TO_THRESHOLD,
            treat_missing_data=cw.TreatMissingData.NOT_BREACHING,
        )
        sfn_failed_alarm.add_alarm_action(alert_action)

        # Alarm 2: Hàng đợi DLQ khác 0
        dlq_alarm = cw.Alarm(
            self, "DlqNotEmptyAlarm", alarm_name=f"{prefix}-dispatcher-dlq-not-empty",
            alarm_description="Su kien IVS hoac Step Functions bi day vao DLQ",
            metric=self.dlq.metric_approximate_number_of_messages_visible(period=cdk.Duration.minutes(1)),
            threshold=1, evaluation_periods=1,
            comparison_operator=cw.ComparisonOperator.GREATER_THAN_OR_EQUAL_TO_THRESHOLD,
            treat_missing_data=cw.TreatMissingData.NOT_BREACHING,
        )
        dlq_alarm.add_alarm_action(alert_action)

        # Alarm 3: Reconciler phải sửa ít nhất một buổi
        reconciler_alarm = cw.Alarm(
            self, "ReconcilerFixesAlarm", alarm_name=f"{prefix}-reconciler-fixes",
            alarm_description="Reconciler phat hien va sua it nhat 1 buoi hoc bi lech trang thai",
            metric=reconciler_fix_metric, threshold=1, evaluation_periods=1,
            comparison_operator=cw.ComparisonOperator.GREATER_THAN_OR_EQUAL_TO_THRESHOLD,
            treat_missing_data=cw.TreatMissingData.NOT_BREACHING,
        )
        reconciler_alarm.add_alarm_action(alert_action)

        # Alarm 4: Lỗi ghi hình IVS hoặc có bản ghi thứ hai
        rec_issue_expr = cw.MathExpression(
            expression="missing + failure",
            using_metrics={"missing": missing_rec_metric, "failure": rec_failure_metric},
            period=cdk.Duration.minutes(5),
        )
        rec_issue_alarm = cw.Alarm(
            self, "RecordingIssueAlarm", alarm_name=f"{prefix}-recording-issue",
            alarm_description="RECORDING_FAILED hoac co ban ghi thu hai cho cung mot buoi hoc",
            metric=rec_issue_expr, threshold=1, evaluation_periods=1,
            comparison_operator=cw.ComparisonOperator.GREATER_THAN_OR_EQUAL_TO_THRESHOLD,
            treat_missing_data=cw.TreatMissingData.NOT_BREACHING,
        )
        rec_issue_alarm.add_alarm_action(alert_action)

        # Alarm 5: Tỉ lệ lỗi 5xx của API trên 1% trong 5 phút
        dashboard_alarms = [sfn_failed_alarm, dlq_alarm, reconciler_alarm, rec_issue_alarm]
        if alb is not None:
            api_5xx_rate = cw.MathExpression(
                expression="IF(FILL(req, 0) > 0, 100 * FILL(m5xx, 0) / FILL(req, 0), 0)",
                using_metrics={
                    "m5xx": alb.metrics.http_code_target(
                        elbv2.HttpCodeTarget.TARGET_5XX_COUNT, period=cdk.Duration.minutes(5)),
                    "req": alb.metrics.request_count(period=cdk.Duration.minutes(5)),
                },
                period=cdk.Duration.minutes(5), label="API 5xx (%)",
            )
            api_5xx_alarm = cw.Alarm(
                self, "Api5xxRateAlarm", alarm_name=f"{prefix}-api-5xx-rate",
                alarm_description="Ti le 5xx cua API tren 1% trong 5 phut (Kiến trúc mục 8)",
                metric=api_5xx_rate, threshold=1, evaluation_periods=1,
                comparison_operator=cw.ComparisonOperator.GREATER_THAN_THRESHOLD,
                treat_missing_data=cw.TreatMissingData.NOT_BREACHING,
            )
            api_5xx_alarm.add_alarm_action(alert_action)
            dashboard_alarms.append(api_5xx_alarm)

        # --- CloudWatch Dashboard kể câu chuyện E1 & E2 (Kiến trúc mục 8.1) ---
        self.dashboard = cw.Dashboard(self, "Dashboard", dashboard_name=prefix)
        self.dashboard.add_widgets(cw.AlarmStatusWidget(
            title="Canh bao van hanh SyncStream", alarms=dashboard_alarms, width=24, height=4))
        self.dashboard.add_widgets(
            cw.GraphWidget(
                title="Pipeline Executions (Started / Succeeded / Failed)", width=12, height=6,
                left=[
                    cw.Metric(namespace="AWS/States", metric_name="ExecutionsStarted",
                              dimensions_map={"StateMachineArn": self.state_machine.attr_arn},
                              statistic="Sum", period=cdk.Duration.minutes(1), label="Started"),
                    cw.Metric(namespace="AWS/States", metric_name="ExecutionsSucceeded",
                              dimensions_map={"StateMachineArn": self.state_machine.attr_arn},
                              statistic="Sum", period=cdk.Duration.minutes(1), label="Succeeded"),
                    cw.Metric(namespace="AWS/States", metric_name="ExecutionsFailed",
                              dimensions_map={"StateMachineArn": self.state_machine.attr_arn},
                              statistic="Sum", period=cdk.Duration.minutes(1), label="Failed"),
                ],
            ),
            cw.GraphWidget(
                title="Thoi gian xu ly Pipeline p50 / p95 (ms)", width=12, height=6,
                left=[
                    cw.Metric(namespace="AWS/States", metric_name="ExecutionTime",
                              dimensions_map={"StateMachineArn": self.state_machine.attr_arn},
                              statistic="p50", period=cdk.Duration.minutes(5), label="p50"),
                    cw.Metric(namespace="AWS/States", metric_name="ExecutionTime",
                              dimensions_map={"StateMachineArn": self.state_machine.attr_arn},
                              statistic="p95", period=cdk.Duration.minutes(5), label="p95"),
                ],
            ),
        )
        self.dashboard.add_widgets(
            cw.GraphWidget(
                title="Lambda Invocations & Errors", width=12, height=6,
                left=[fn.metric_invocations(period=cdk.Duration.minutes(1))
                      for fn in (self.dispatcher, self.transcribe_step, self.summarize,
                                 self.publish, self.status_sync, self.reconciler)],
                right=[fn.metric_errors(period=cdk.Duration.minutes(1))
                       for fn in (self.dispatcher, self.transcribe_step, self.summarize,
                                  self.publish, self.status_sync, self.reconciler)],
            ),
            cw.GraphWidget(
                title="Su kien DLQ, ReconcilerFixes & Summarize Throttles", width=12, height=6,
                left=[
                    self.dlq.metric_approximate_number_of_messages_visible(
                        period=cdk.Duration.minutes(1), label="DLQ Visible"),
                    reconciler_fix_metric,
                    self.summarize.metric_throttles(
                        period=cdk.Duration.minutes(1), label="Summarize Throttles"),
                ],
            ),
        )
        data_widgets: list[cw.IWidget] = [
            cw.GraphWidget(
                title="RDS CPU (%) & Database Connections", width=12, height=6,
                left=[db.metric_cpu_utilization(period=cdk.Duration.minutes(1))],
                right=[db.metric_database_connections(period=cdk.Duration.minutes(1))],
            ),
        ]
        if alb is not None and api_service is not None:
            data_widgets.append(cw.GraphWidget(
                title="API p95 Latency (s), 5xx & ECS Running Tasks", width=12, height=6,
                left=[alb.metrics.target_response_time(statistic="p95", period=cdk.Duration.minutes(1))],
                right=[
                    alb.metrics.http_code_target(elbv2.HttpCodeTarget.TARGET_5XX_COUNT, period=cdk.Duration.minutes(1)),
                    api_service.metric_cpu_utilization(period=cdk.Duration.minutes(1)),
                ],
            ))
        self.dashboard.add_widgets(*data_widgets)

        # --- S2.11: GitHub Actions OIDC role (Kiến trúc mục 5.3) ---
        github_oidc = iam.OpenIdConnectProvider(
            self, "GithubOidcProvider",
            url="https://token.actions.githubusercontent.com", client_ids=["sts.amazonaws.com"],
        )
        self.github_deploy_role = iam.Role(
            self, "GithubDeployRole",
            role_name=f"{prefix}-github-deploy",
            description="Role CI/CD GitHub Actions (OIDC) chi cho nhanh main, cam sua IAM va xoa du lieu",
            max_session_duration=cdk.Duration.hours(1),
            assumed_by=iam.FederatedPrincipal(
                github_oidc.open_id_connect_provider_arn,
                conditions={
                    "StringEquals": {"token.actions.githubusercontent.com:aud": "sts.amazonaws.com"},
                    # Nhận cả dạng sub cũ và dạng immutable (repo đang bật), vẫn chỉ nhánh main.
                    "StringLike": {"token.actions.githubusercontent.com:sub": [
                        f"repo:{CONFIG.github_repo_immutable}:ref:refs/heads/main",
                        f"repo:{CONFIG.github_repo}:ref:refs/heads/main",
                    ]},
                },
                assume_role_action="sts:AssumeRoleWithWebIdentity",
            ),
        )
        self.github_deploy_role.add_to_policy(iam.PolicyStatement(
            sid="AllowAssumeCdkBootstrapRoles",
            actions=["sts:AssumeRole"],
            resources=[f"arn:aws:iam::{self.account}:role/cdk-hnb659fds-*-{self.account}-{self.region}"],
        ))
        # Workflow đọc public key IVS từ template của stack Data (file .pem không commit).
        self.github_deploy_role.add_to_policy(iam.PolicyStatement(
            sid="AllowReadDataStackTemplate",
            actions=["cloudformation:GetTemplate"],
            resources=[f"arn:aws:cloudformation:{self.region}:{self.account}:stack/{CONFIG.prefix}-Data/*"],
        ))
        self.github_deploy_role.add_to_policy(iam.PolicyStatement(
            sid="AllowUpdateApplicationArtifacts",
            actions=[
                "ecr:GetAuthorizationToken", "ecr:BatchCheckLayerAvailability", "ecr:GetDownloadUrlForLayer",
                "ecr:BatchGetImage", "ecr:InitiateLayerUpload", "ecr:UploadLayerPart",
                "ecr:CompleteLayerUpload", "ecr:PutImage", "ecs:RegisterTaskDefinition",
                "ecs:UpdateService", "ecs:DescribeServices", "ecs:DescribeTaskDefinition",
                "lambda:UpdateFunctionCode", "lambda:GetFunction", "lambda:GetFunctionConfiguration",
            ],
            resources=["*"],
        ))
        self.github_deploy_role.add_to_policy(iam.PolicyStatement(
            sid="DenyModifyIamAndDeleteData",
            effect=iam.Effect.DENY,
            actions=[
                "iam:Create*", "iam:Delete*", "iam:Put*", "iam:Update*", "iam:Attach*", "iam:Detach*",
                "s3:DeleteBucket", "rds:DeleteDBInstance", "rds:DeleteDBCluster",
            ],
            resources=["*"],
        ))

        cdk.CfnOutput(self, "DispatcherName", value=self.dispatcher.function_name)
        cdk.CfnOutput(self, "DispatcherDlqUrl", value=self.dlq.queue_url)
        cdk.CfnOutput(self, "FfmpegTaskDefinition", value=self.ffmpeg_task.task_definition_arn)
        cdk.CfnOutput(self, "FfmpegSubnets", value=",".join(app_subnet_ids))
        cdk.CfnOutput(self, "AppSgId", value=app_sg.security_group_id)
        cdk.CfnOutput(self, "ClusterName", value=cluster.cluster_name)
        cdk.CfnOutput(self, "ExtractAudioStateMachineArn", value=self.extract_audio_sm.attr_arn)
        cdk.CfnOutput(self, "PipelineStateMachineArn", value=self.state_machine.attr_arn)
        cdk.CfnOutput(self, "TranscribeStepName", value=self.transcribe_step.function_name)
        cdk.CfnOutput(self, "SummarizeName", value=self.summarize.function_name)
        cdk.CfnOutput(self, "LlmSecretName", value=self.llm_secret.secret_name)
        cdk.CfnOutput(self, "PublishName", value=self.publish.function_name)
        cdk.CfnOutput(self, "StatusSyncName", value=self.status_sync.function_name)
        cdk.CfnOutput(self, "ReconcilerName", value=self.reconciler.function_name)
        cdk.CfnOutput(self, "AlertsTopicArn", value=self.alerts_topic.topic_arn)
        cdk.CfnOutput(self, "DashboardName", value=self.dashboard.dashboard_name)
        cdk.CfnOutput(self, "GithubDeployRoleArn", value=self.github_deploy_role.role_arn)
