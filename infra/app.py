#!/usr/bin/env python3
"""Điểm vào CDK của SyncStream. Mỗi stack thêm vào đây theo thứ tự phụ thuộc:
mạng → dữ liệu → auth → app → pipeline.
"""

import aws_cdk as cdk

from syncstream_infra.config import CONFIG
from syncstream_infra.app_stack import AppStack
from syncstream_infra.auth import AuthStack
from syncstream_infra.data import DataStack
from syncstream_infra.network import NetworkStack
from syncstream_infra.pipeline import PipelineStack

app = cdk.App()
env = cdk.Environment(account=CONFIG.account, region=CONFIG.region)

# Mọi tài nguyên của dự án mang tag này: lọc trong Console, tách chi phí, dọn khi xong môn.
cdk.Tags.of(app).add("project", CONFIG.project)
cdk.Tags.of(app).add("stage", CONFIG.stage)

network = NetworkStack(app, f"{CONFIG.prefix}-Network", env=env,
                       description="SyncStream - VPC 2 AZ, NAT instance, S3 gateway endpoint")
data = DataStack(app, f"{CONFIG.prefix}-Data", env=env, vpc=network.vpc, app_sg=network.app_sg,
                 description="SyncStream - RDS PostgreSQL, bucket ghi hinh, IVS recording configuration")
auth = AuthStack(app, f"{CONFIG.prefix}-Auth", env=env, description="SyncStream - Cognito user pool, nhom teacher/student")
api = AppStack(app, f"{CONFIG.prefix}-App", env=env, vpc=network.vpc, app_sg=network.app_sg, db=data.db,
               recordings=data.recordings, user_pool=auth.user_pool, web_client=auth.web_client,
               recording_config_arn=data.recording_config.attr_arn, chat_logging_arn=data.chat_logging.attr_arn,
               playback_private_key=data.playback_private_key,
               description="SyncStream - ECS Fargate API, ALB noi bo, CloudFront, web")
PipelineStack(app, f"{CONFIG.prefix}-Pipeline", env=env, vpc=network.vpc, app_sg=network.app_sg, db=data.db,
              recordings=data.recordings, cluster=api.cluster,
              description="SyncStream - dispatcher su kien IVS, task ffmpeg (giai doan 2: state machine)")

app.synth()
