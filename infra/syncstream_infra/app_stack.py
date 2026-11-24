"""API của SyncStream (tài liệu kiến trúc mục 4, quyết định 11; mục 5.3; mục 6).

Người dùng → CloudFront (HTTPS) → VPC origin → ALB nội bộ (subnet app) → ECS Fargate (FastAPI, ARM64).
ALB không có IP công khai; chỉ CloudFront vào được, qua prefix list origin-facing của CloudFront.
"""

import pathlib

import aws_cdk as cdk
from aws_cdk import aws_cloudfront as cf
from aws_cdk import aws_cloudfront_origins as origins
from aws_cdk import aws_cognito as cognito
from aws_cdk import aws_ec2 as ec2
from aws_cdk import aws_ecs as ecs
from aws_cdk import aws_elasticloadbalancingv2 as elbv2
from aws_cdk import aws_iam as iam
from aws_cdk import aws_logs as logs
from aws_cdk import aws_rds as rds
from aws_cdk import aws_s3 as s3
from aws_cdk import aws_s3_deployment as s3deploy
from aws_cdk import aws_secretsmanager as secretsmanager
from aws_cdk.aws_ecr_assets import Platform
from constructs import Construct

from . import bedrock
from .config import CONFIG

BACKEND_DIR = "../backend"


class AppStack(cdk.Stack):
    def __init__(self, scope: Construct, construct_id: str, *, vpc: ec2.IVpc, app_sg: ec2.ISecurityGroup,
                 db: rds.DatabaseInstance, recordings: s3.IBucket, user_pool: cognito.IUserPool,
                 web_client: cognito.IUserPoolClient, recording_config_arn: str, chat_logging_arn: str,
                 playback_private_key: secretsmanager.ISecret, **kwargs) -> None:
        super().__init__(scope, construct_id, **kwargs)

        is_dev = CONFIG.stage == "dev"
        self.cluster = ecs.Cluster(self, "Cluster", vpc=vpc, cluster_name=CONFIG.name_prefix)

        # AppSg thuộc stack mạng. Nạp lại ở dạng immutable để CDK không tự thêm rule vào stack mạng
        # (gây vòng phụ thuộc Network <-> App); rule cần thiết khai báo tường minh trong stack này.
        app_sg = ec2.SecurityGroup.from_security_group_id(self, "AppSgRef", app_sg.security_group_id, mutable=False)

        # --- ALB nội bộ, chỉ nhận từ CloudFront ---
        alb_sg = ec2.SecurityGroup(self, "AlbSg", vpc=vpc, description="SyncStream ALB: chi nhan tu CloudFront", allow_all_outbound=False)
        cf_prefix = ec2.PrefixList.from_lookup(self, "CfOriginFacing", prefix_list_name="com.amazonaws.global.cloudfront.origin-facing")
        alb_sg.add_ingress_rule(ec2.Peer.prefix_list(cf_prefix.prefix_list_id), ec2.Port.tcp(80), "CloudFront VPC origin")
        alb_sg.add_egress_rule(app_sg, ec2.Port.tcp(8000), "Toi API task")
        ec2.CfnSecurityGroupIngress(self, "AppFromAlb", group_id=app_sg.security_group_id, ip_protocol="tcp",
                                    from_port=8000, to_port=8000, source_security_group_id=alb_sg.security_group_id,
                                    description="API task nhan tu ALB")

        alb = elbv2.ApplicationLoadBalancer(
            self, "Alb", vpc=vpc, internet_facing=False, security_group=alb_sg,
            vpc_subnets=ec2.SubnetSelection(subnet_type=ec2.SubnetType.PRIVATE_WITH_EGRESS),
            idle_timeout=cdk.Duration.seconds(60),
        )
        self.alb = alb

        # ARN cố định của state machine cha để không tạo vòng phụ thuộc AppStack <-> PipelineStack.
        pipeline_sm_arn = f"arn:aws:states:{self.region}:{self.account}:stateMachine:{CONFIG.name_prefix}-pipeline"

        # --- API trên Fargate ---
        task = ecs.FargateTaskDefinition(
            self, "ApiTask", cpu=256, memory_limit_mib=512,
            runtime_platform=ecs.RuntimePlatform(cpu_architecture=ecs.CpuArchitecture.ARM64,
                                                 operating_system_family=ecs.OperatingSystemFamily.LINUX),
        )
        self.api_task = task
        api_container = task.add_container(
            "api",
            image=ecs.ContainerImage.from_asset(BACKEND_DIR, platform=Platform.LINUX_ARM64),
            port_mappings=[ecs.PortMapping(container_port=8000)],
            logging=ecs.LogDrivers.aws_logs(stream_prefix="api", log_retention=logs.RetentionDays.ONE_WEEK),
            environment={
                "AWS_REGION_NAME": self.region,
                "DB_HOST": db.db_instance_endpoint_address,
                "DB_NAME": "syncstream",
                # 6 task × 8 kết nối = 48, cộng Lambda vẫn dưới max_connections 79 của db.t4g.micro (đo 20/11).
                # Cũng là số request mỗi task xử lý cùng lúc (backend/app/concurrency.py).
                "DB_POOL_SIZE": "5", "DB_MAX_OVERFLOW": "3", "DB_POOL_TIMEOUT": "10",
                "RECORDINGS_BUCKET": recordings.bucket_name,
                "COGNITO_USER_POOL_ID": user_pool.user_pool_id,
                "COGNITO_CLIENT_ID": web_client.user_pool_client_id,
                "DEBUG_AUTH": "0",
                "IVS_RECORDING_CONFIG_ARN": recording_config_arn,
                "IVS_CHAT_LOGGING_CONFIG_ARN": chat_logging_arn,
                "IVS_PLAYBACK_KEY_SECRET_ID": playback_private_key.secret_arn,
                "STATE_MACHINE_ARN": pipeline_sm_arn,
            },
            secrets={
                "DB_USER": ecs.Secret.from_secrets_manager(db.secret, "username"),
                "DB_PASSWORD": ecs.Secret.from_secrets_manager(db.secret, "password"),
            },
            health_check=ecs.HealthCheck(
                command=["CMD-SHELL", "python -c \"import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz')\""],
                interval=cdk.Duration.seconds(30), timeout=cdk.Duration.seconds(5), retries=3,
                start_period=cdk.Duration.seconds(20)),
        )
        # Kiến trúc 5.3: api-task KHÔNG được phép đọc hoặc xóa object trong bucket ghi hình (dùng cho E3 AccessDenied).
        playback_private_key.grant_read(task.task_role)

        # --- Xem lại bằng signed cookie (S2.07, FR-09, NFR-12; Kiến trúc mục 5.3) ---
        # Cặp khóa RSA 2048 riêng cho CloudFront: public key ở repo (infra/keys/*.pub), private key chỉ ở secret này
        # (đặt giá trị bằng put-secret-value từ file, không qua template, không vào log).
        replay_key_path = pathlib.Path(__file__).parent.parent / "keys" / "cloudfront-replay-public.pub"
        replay_public_key = cf.PublicKey(
            self, "ReplayPublicKey",
            encoded_key=replay_key_path.read_text(),
            comment="SyncStream: ky cookie xem lai ban ghi ivs/*",
        )
        replay_key_group = cf.KeyGroup(self, "ReplayKeyGroup", items=[replay_public_key],
                                       comment="SyncStream: nguoi xem ban ghi phai co signed cookie")
        replay_signing_key = secretsmanager.Secret(
            self, "ReplaySigningKey", secret_name=f"syncstream/{CONFIG.stage}/cloudfront-replay",
            description="Private key RSA ky signed cookie CloudFront (cap voi ReplayPublicKey)",
            removal_policy=cdk.RemovalPolicy.DESTROY,
        )
        replay_signing_key.grant_read(task.task_role)
        api_container.add_environment("CLOUDFRONT_KEY_PAIR_ID", replay_public_key.public_key_id)
        api_container.add_environment("CLOUDFRONT_SIGNING_KEY_SECRET_ID", replay_signing_key.secret_arn)
        # Tạo và quản lý kênh IVS, phòng chat theo buổi học (S1.07, S1.08); chỉ trong tài khoản và region này.
        task.task_role.add_to_principal_policy(iam.PolicyStatement(
            # StopStream, DeleteStreamKey: giáo viên kết thúc buổi thì ngắt luồng và khóa không cho phát lại.
            actions=["ivs:CreateChannel", "ivs:DeleteChannel", "ivs:GetChannel", "ivs:ListStreamKeys",
                     "ivs:GetStreamKey", "ivs:TagResource", "ivs:StopStream", "ivs:DeleteStreamKey"],
            resources=[f"arn:aws:ivs:{self.region}:{self.account}:*"]))
        task.task_role.add_to_principal_policy(iam.PolicyStatement(
            actions=["ivschat:CreateRoom", "ivschat:DeleteRoom", "ivschat:CreateChatToken", "ivschat:TagResource"],
            resources=[f"arn:aws:ivschat:{self.region}:{self.account}:*"]))
        task.task_role.add_to_principal_policy(iam.PolicyStatement(
            actions=["cognito-idp:AdminGetUser"], resources=[user_pool.user_pool_arn]))
        # SRS 6.2 & pipeline/README.md: khi giáo viên bấm kết thúc sau lúc mảnh cuối đã đóng, API tự chốt RECORDED
        # và khởi động execution của state machine cha (chỉ đúng quyền StartExecution trên state machine đó).
        task.task_role.add_to_principal_policy(iam.PolicyStatement(
            actions=["states:StartExecution"], resources=[pipeline_sm_arn]))
        # FR-13: tìm kiếm gọi LLM chọn khoảng thời gian liên quan trong các đoạn full-text tìm được.
        if CONFIG.llm_provider == "bedrock":
            api_container.add_environment("LLM_MODEL", CONFIG.llm_model)
            for statement in bedrock.invoke_statements(self.region, self.account, CONFIG.llm_model):
                task.task_role.add_to_principal_policy(statement)

        self.api = ecs.FargateService(
            self, "Api", cluster=self.cluster, task_definition=task,
            service_name="syncstream-api" if is_dev else f"{CONFIG.name_prefix}-api",
            desired_count=1, security_groups=[app_sg], assign_public_ip=False,
            vpc_subnets=ec2.SubnetSelection(subnet_type=ec2.SubnetType.PRIVATE_WITH_EGRESS),
            circuit_breaker=ecs.DeploymentCircuitBreaker(rollback=True),
            min_healthy_percent=100, max_healthy_percent=200,
            health_check_grace_period=cdk.Duration.seconds(30),
        )
        # Target tracking CPU 60% và số request, 1–6 task (NFR-07; 800 người xem giờ cao điểm cần khoảng 270 request/giây,
        # 1 task 0,25 vCPU chịu khoảng 50, docs/luu-luong-va-chi-phi.md). Dữ liệu nằm ở RDS nên task không cần chung bộ nhớ.
        scaling = self.api.auto_scale_task_count(min_capacity=1, max_capacity=6)
        scaling.scale_on_cpu_utilization("Cpu60", target_utilization_percent=60,
                                         scale_in_cooldown=cdk.Duration.seconds(120), scale_out_cooldown=cdk.Duration.seconds(60))

        listener = alb.add_listener("Http", port=80, open=False)
        self.target_group = listener.add_targets(
            "Api", port=8000, protocol=elbv2.ApplicationProtocol.HTTP, targets=[self.api],
            health_check=elbv2.HealthCheck(path="/healthz", healthy_http_codes="200",
                                           interval=cdk.Duration.seconds(15), healthy_threshold_count=2),
            deregistration_delay=cdk.Duration.seconds(15),
        )
        # NFR-07: thêm co giãn theo số request mỗi task. k6 19/11: 400 người dùng ảo làm API nghẽn ở pool kết nối DB
        # trong khi CPU chỉ 3–46%, nên chính sách CPU không bao giờ kích hoạt. 1 task (0,25 vCPU) chịu khoảng 50 request/giây
        # với p95 < 500 ms; đặt mục tiêu 2000 request/phút mỗi task để thêm task trước khi chạm mức đó.
        scaling.scale_on_request_count("Requests2000", requests_per_target=2000, target_group=self.target_group,
                                       scale_in_cooldown=cdk.Duration.seconds(120),
                                       scale_out_cooldown=cdk.Duration.seconds(60))

        # --- Web tĩnh (React build) trong bucket riêng tư, CloudFront đọc qua OAC ---
        web_bucket = s3.Bucket(
            self, "Web",
            bucket_name=f"syncstream-web-{self.account}" if is_dev else f"syncstream-web-{CONFIG.stage}-{self.account}",
            block_public_access=s3.BlockPublicAccess.BLOCK_ALL,
            encryption=s3.BucketEncryption.S3_MANAGED,
            enforce_ssl=True,
            object_ownership=s3.ObjectOwnership.BUCKET_OWNER_ENFORCED,
            removal_policy=cdk.RemovalPolicy.DESTROY,
            auto_delete_objects=True,
        )
        # SPA: đường dẫn không có phần mở rộng (vd. /sessions/abc) trả index.html để React Router xử lý.
        spa_rewrite = cf.Function(
            self, "SpaRewrite",
            runtime=cf.FunctionRuntime.JS_2_0,
            comment="SyncStream: rewrite SPA routes to /index.html",
            code=cf.FunctionCode.from_inline(
                "function handler(event) {\n"
                "  var r = event.request;\n"
                "  if (r.uri.indexOf('.') === -1) { r.uri = '/index.html'; }\n"
                "  return r;\n"
                "}\n"),
        )
        # VPC origin khai báo riêng để ID cố định: sửa cấu hình distribution không làm thay VPC origin (mất ~15 phút).
        api_vpc_origin = cf.VpcOrigin(
            self, "ApiVpcOrigin", vpc_origin_name=f"{CONFIG.name_prefix}-api",
            endpoint=cf.VpcOriginEndpoint.application_load_balancer(alb),
            http_port=80, protocol_policy=cf.OriginProtocolPolicy.HTTP_ONLY,
        )
        api_origin = origins.VpcOrigin.with_vpc_origin(
            api_vpc_origin, domain_name=alb.load_balancer_dns_name, read_timeout=cdk.Duration.seconds(30))
        api_behavior = cf.BehaviorOptions(
            origin=api_origin,
            viewer_protocol_policy=cf.ViewerProtocolPolicy.REDIRECT_TO_HTTPS,
            allowed_methods=cf.AllowedMethods.ALLOW_ALL,
            cache_policy=cf.CachePolicy.CACHING_DISABLED,
            origin_request_policy=cf.OriginRequestPolicy.ALL_VIEWER_EXCEPT_HOST_HEADER,
        )

        # --- CloudFront: điểm vào HTTPS duy nhất. /api/* → ALB, còn lại → web ---
        self.distribution = cf.Distribution(
            self, "Cdn",
            comment=f"SyncStream {CONFIG.stage}",
            price_class=cf.PriceClass.PRICE_CLASS_200,
            default_root_object="index.html",
            default_behavior=cf.BehaviorOptions(
                origin=origins.S3BucketOrigin.with_origin_access_control(web_bucket),
                viewer_protocol_policy=cf.ViewerProtocolPolicy.REDIRECT_TO_HTTPS,
                cache_policy=cf.CachePolicy.CACHING_OPTIMIZED,
                function_associations=[cf.FunctionAssociation(
                    function=spa_rewrite, event_type=cf.FunctionEventType.VIEWER_REQUEST)],
            ),
            additional_behaviors={
                "/api/*": api_behavior,
                "/healthz": api_behavior,
                # Bản ghi HLS: chỉ người có signed cookie hợp lệ cho đúng thư mục kênh (API đặt cookie, Path theo kênh).
                # Cùng domain với web nên trình phát tự gửi cookie, không cần CORS. Bucket nạp ở dạng tham chiếu để CDK
                # không sửa bucket policy của stack Data (policy cho CloudFront khai báo ở data.py).
                "/ivs/*": cf.BehaviorOptions(
                    origin=origins.S3BucketOrigin.with_origin_access_control(
                        s3.Bucket.from_bucket_attributes(self, "RecordingsRef", bucket_name=recordings.bucket_name,
                                                         bucket_arn=recordings.bucket_arn)),
                    viewer_protocol_policy=cf.ViewerProtocolPolicy.REDIRECT_TO_HTTPS,
                    allowed_methods=cf.AllowedMethods.ALLOW_GET_HEAD,
                    cache_policy=cf.CachePolicy.CACHING_OPTIMIZED,
                    trusted_key_groups=[replay_key_group],
                ),
            },
        )
        api_container.add_environment("CLOUDFRONT_DOMAIN", self.distribution.distribution_domain_name)

        # --- Bucket tài liệu (S3: Modules, bài nộp) ---
        # Riêng với bucket ghi hình (Kiến trúc 5.3: API không đọc bucket ghi hình). Trình duyệt PUT/GET thẳng bằng URL
        # ký sẵn 15 phút do API cấp, nên cần CORS cho domain CloudFront; đặt ở stack App vì CloudFront nằm ở đây.
        # RETAIN: tài liệu và bài nộp là dữ liệu người dùng, không mất theo stack.
        self.materials = s3.Bucket(
            self, "Materials",
            bucket_name=f"syncstream-materials-{self.account}" if is_dev
            else f"syncstream-materials-{CONFIG.stage}-{self.account}",
            block_public_access=s3.BlockPublicAccess.BLOCK_ALL,
            encryption=s3.BucketEncryption.S3_MANAGED,
            enforce_ssl=True,
            object_ownership=s3.ObjectOwnership.BUCKET_OWNER_ENFORCED,
            removal_policy=cdk.RemovalPolicy.RETAIN,
            cors=[s3.CorsRule(
                allowed_methods=[s3.HttpMethods.PUT],
                allowed_origins=[f"https://{self.distribution.distribution_domain_name}"],
                allowed_headers=["Content-Type"],
                max_age=3000,
            )],
        )
        api_container.add_environment("MATERIALS_BUCKET", self.materials.bucket_name)
        # Ký URL PUT/GET (quyền của URL là quyền của task) và xóa file khi xóa nội dung; HeadObject dùng s3:GetObject.
        task.task_role.add_to_principal_policy(iam.PolicyStatement(
            actions=["s3:PutObject", "s3:GetObject", "s3:DeleteObject"],
            resources=[self.materials.arn_for_objects("materials/*"), self.materials.arn_for_objects("submissions/*")]))

        # Chỉ deploy web khi đã build (`npm run build` trong frontend/); chưa build thì bỏ qua.
        web_dist = pathlib.Path(__file__).resolve().parents[2] / "frontend" / "dist"
        if (web_dist / "index.html").exists():
            # Hai lượt tải: assets/ (tên có mã hash) cache lâu; index.html và player/ (file wasm của IVS Player, tên không
            # đổi theo phiên bản) luôn hỏi lại (no-cache), nếu không trình duyệt giữ index.html cũ trỏ tới bundle cũ.
            # Web không được dùng đường /ivs/: đường đó trên CloudFront là bản ghi (behavior /ivs/* bên dưới).
            # prune=False ở cả hai để lượt này không xóa file của lượt kia.
            s3deploy.BucketDeployment(
                self, "WebDeploy",
                destination_bucket=web_bucket,
                sources=[s3deploy.Source.asset(str(web_dist), exclude=["index.html", "player", "player/*"])],
                cache_control=[s3deploy.CacheControl.max_age(cdk.Duration.days(365)), s3deploy.CacheControl.immutable()],
                prune=False,
                memory_limit=512,
            )
            index_deploy = s3deploy.BucketDeployment(
                self, "WebIndexDeploy",
                destination_bucket=web_bucket,
                sources=[s3deploy.Source.asset(str(web_dist), exclude=["assets", "assets/*"])],
                cache_control=[s3deploy.CacheControl.no_cache()],
                prune=False,
                distribution=self.distribution,
                distribution_paths=["/*"],
                memory_limit=512,
            )
            index_deploy.node.add_dependency(self.node.find_child("WebDeploy"))

        cdk.CfnOutput(self, "WebUrl", value=f"https://{self.distribution.distribution_domain_name}/")
        cdk.CfnOutput(self, "ApiUrl", value=f"https://{self.distribution.distribution_domain_name}/api/docs")
        cdk.CfnOutput(self, "DistributionId", value=self.distribution.distribution_id)
