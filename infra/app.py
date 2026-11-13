#!/usr/bin/env python3
"""Điểm vào CDK của SyncStream. Mỗi stack thêm vào đây theo thứ tự phụ thuộc:
mạng → dữ liệu → auth → app → pipeline.
"""

import os

import aws_cdk as cdk

from syncstream_infra.config import CONFIG
from syncstream_infra.app_stack import AppStack
from syncstream_infra.auth import AuthStack
from syncstream_infra.data import DataStack
from syncstream_infra.network import NetworkStack
from syncstream_infra.pipeline import PipelineStack

app = cdk.App()
if os.environ.get("CDK_SKIP_BUNDLING") == "1":
    app.node.set_context("aws:cdk:bundling-stacks", [])
    app.node.set_context(
        f"availability-zones:account={CONFIG.account}:region={CONFIG.region}",
        [f"{CONFIG.region}a", f"{CONFIG.region}b"],
    )
    app.node.set_context(
        f"cc-api-provider:account={CONFIG.account}:expectedMatchCount=exactly-one:"
        "propertiesToReturn.0=PrefixListId:"
        "propertyMatch.PrefixListName=com.amazonaws.global.cloudfront.origin-facing:"
        f"region={CONFIG.region}:typeName=AWS$:$:EC2$:$:PrefixList",
        [{"Identifier": "pl-9aa247f3", "PrefixListId": "pl-9aa247f3"}],
    )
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
              recordings=data.recordings, cluster=api.cluster, alb=api.alb, api_service=api.api,
              description="SyncStream - pipeline hau ky, Step Functions, Lambda, Scheduler, Dashboard, Alarms")

app.synth()
