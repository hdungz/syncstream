import json
"""Kiểm thử hạ tầng CDK (S1.05, S2.06, S2.07, S2.11, S2.12, S3.07, S3.09)."""

import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ["CDK_SYNTH_PLACEHOLDER_KEY"] = "1"

import aws_cdk as cdk
from aws_cdk.assertions import Match, Template
import pytest

from syncstream_infra.app_stack import AppStack
from syncstream_infra.auth import AuthStack
from syncstream_infra.config import CONFIG
from syncstream_infra.data import DataStack
from syncstream_infra.network import NetworkStack
from syncstream_infra.pipeline import PipelineStack


@pytest.fixture(scope="module")
def synthesized_stacks():
    app = cdk.App(context={"aws:cdk:bundling-stacks": []})
    env = cdk.Environment(account=CONFIG.account, region=CONFIG.region)
    network = NetworkStack(app, f"{CONFIG.prefix}-Network", env=env)
    data = DataStack(app, f"{CONFIG.prefix}-Data", env=env, vpc=network.vpc, app_sg=network.app_sg)
    auth = AuthStack(app, f"{CONFIG.prefix}-Auth", env=env)
    api = AppStack(
        app, f"{CONFIG.prefix}-App", env=env, vpc=network.vpc, app_sg=network.app_sg, db=data.db,
        recordings=data.recordings, user_pool=auth.user_pool, web_client=auth.web_client,
        recording_config_arn=data.recording_config.attr_arn, chat_logging_arn=data.chat_logging.attr_arn,
        playback_private_key=data.playback_private_key,
    )
    pipeline = PipelineStack(
        app, f"{CONFIG.prefix}-Pipeline", env=env, vpc=network.vpc, app_sg=network.app_sg, db=data.db,
        recordings=data.recordings, cluster=api.cluster, alb=api.alb, api_service=api.api,
    )
    return {
        "network": Template.from_stack(network),
        "data": Template.from_stack(data),
        "auth": Template.from_stack(auth),
        "app": Template.from_stack(api),
        "pipeline": Template.from_stack(pipeline),
    }


def test_s105_recordings_bucket_policy_denies_modify_on_ivs_prefix(synthesized_stacks):
    data_tpl = synthesized_stacks["data"]
    slr_arn = f"arn:aws:iam::{CONFIG.account}:role/aws-service-role/ivs.amazonaws.com/AWSServiceRoleForIVSRecordToS3*"
    data_tpl.has_resource_properties(
        "AWS::S3::BucketPolicy",
        {
            "PolicyDocument": {
                "Statement": Match.array_with([
                    Match.object_like({
                        "Sid": "DenyModifyOriginalIvsRecordings",
                        "Effect": "Deny",
                        "Action": ["s3:PutObject", "s3:DeleteObject"],
                        "Condition": {"ArnNotLike": {"aws:PrincipalArn": slr_arn}},
                    })
                ])
            }
        },
    )


def test_s206_app_stack_has_state_machine_arn_and_no_s3_recordings_read(synthesized_stacks):
    app_tpl = synthesized_stacks["app"]
    expected_sm_arn = f"arn:aws:states:{CONFIG.region}:{CONFIG.account}:stateMachine:syncstream-dev-pipeline"

    app_tpl.has_resource_properties(
        "AWS::ECS::TaskDefinition",
        {
            "ContainerDefinitions": Match.array_with([
                Match.object_like({
                    "Name": "api",
                    "Environment": Match.array_with([{"Name": "STATE_MACHINE_ARN", "Value": expected_sm_arn}]),
                })
            ]),
        },
    )

    policies = app_tpl.find_resources("AWS::IAM::Policy")
    api_statements = [
        stmt for lid, res in policies.items() if lid.startswith("ApiTaskTaskRoleDefaultPolicy")
        for stmt in res["Properties"]["PolicyDocument"]["Statement"]
    ]
    assert any(
        stmt.get("Action") == "states:StartExecution" and stmt.get("Resource") == expected_sm_arn
        for stmt in api_statements
    )
    # Kiến trúc 5.3: API không đọc bucket ghi hình. Quyền đọc duy nhất là bucket tài liệu của chính stack App (S3).
    [materials_id] = app_tpl.find_resources("AWS::S3::Bucket", {"Properties": {"BucketName": Match.string_like_regexp(
        "syncstream-materials-")}}).keys()
    s3_read_stmts = [
        stmt for stmt in api_statements
        if any(a.startswith("s3:GetObject") for a in (stmt.get("Action") if isinstance(stmt.get("Action"), list) else [stmt.get("Action", "")]))
        and materials_id not in json.dumps(stmt.get("Resource"))
    ]
    assert s3_read_stmts == []


def test_s206_pipeline_lambdas_network_and_handlers(synthesized_stacks):
    tpl = synthesized_stacks["pipeline"]
    functions = {
        res["Properties"]["FunctionName"]: res["Properties"]
        for res in tpl.find_resources("AWS::Lambda::Function").values()
        if "FunctionName" in res["Properties"]
    }
    expected_names = {
        "syncstream-dev-dispatcher",
        "syncstream-dev-transcribe-step",
        "syncstream-dev-summarize",
        "syncstream-dev-publish",
        "syncstream-dev-status-sync",
        "syncstream-dev-reconciler",
    }
    assert expected_names.issubset(functions.keys())

    assert "VpcConfig" not in functions["syncstream-dev-transcribe-step"]
    assert "VpcConfig" not in functions["syncstream-dev-summarize"]
    assert functions["syncstream-dev-summarize"]["ReservedConcurrentExecutions"] == 3
    assert functions["syncstream-dev-summarize"]["Timeout"] == 300

    for name, expected_handler in (
        ("syncstream-dev-dispatcher", "handler.handler"),
        ("syncstream-dev-publish", "publish.handler"),
        ("syncstream-dev-status-sync", "status_sync.handler"),
        ("syncstream-dev-reconciler", "reconciler.handler"),
    ):
        assert "VpcConfig" in functions[name]
        assert functions[name]["Handler"] == expected_handler

    assert functions["syncstream-dev-reconciler"]["Timeout"] == 300


def test_s206_state_machines_and_scheduler(synthesized_stacks):
    tpl = synthesized_stacks["pipeline"]
    sms = {
        res["Properties"]["StateMachineName"]: res["Properties"]
        for res in tpl.find_resources("AWS::StepFunctions::StateMachine").values()
    }
    assert sms["syncstream-dev-extract-audio"]["StateMachineType"] == "STANDARD"
    assert sms["syncstream-dev-pipeline"]["StateMachineType"] == "STANDARD"

    parent_subs = sms["syncstream-dev-pipeline"]["DefinitionSubstitutions"]
    assert set(parent_subs.keys()) == {
        "ExtractAudioStateMachineArn", "TranscribeStepFunctionArn",
        "SummarizeFunctionArn", "PublishFunctionArn",
    }
    child_subs = sms["syncstream-dev-extract-audio"]["DefinitionSubstitutions"]
    assert set(child_subs.keys()) == {
        "ClusterArn", "FfmpegTaskDefinitionArn",
        "PrivateSubnet1", "PrivateSubnet2", "SecurityGroupId",
    }

    tpl.has_resource_properties(
        "AWS::Scheduler::Schedule",
        {"Name": "syncstream-dev-reconciler", "ScheduleExpression": "rate(10 minutes)", "State": "ENABLED"},
    )


def test_s212_observability_dashboard_alarms_and_ecs_logs(synthesized_stacks):
    tpl = synthesized_stacks["pipeline"]
    tpl.has_resource_properties("AWS::Logs::LogGroup", {"LogGroupName": "/syncstream/dev/ecs-tasks", "RetentionInDays": 7})
    tpl.has_resource_properties("AWS::SNS::Topic", {"TopicName": "syncstream-dev-alerts"})
    tpl.has_resource_properties("AWS::CloudWatch::Dashboard", {"DashboardName": "syncstream-dev"})

    alarms = {res["Properties"]["AlarmName"] for res in tpl.find_resources("AWS::CloudWatch::Alarm").values()}
    assert {
        "syncstream-dev-pipeline-execution-failed",
        "syncstream-dev-dispatcher-dlq-not-empty",
        "syncstream-dev-reconciler-fixes",
        "syncstream-dev-recording-issue",
        "syncstream-dev-api-5xx-rate",
    }.issubset(alarms)


def test_s211_github_oidc_deploy_role_least_privilege(synthesized_stacks):
    tpl = synthesized_stacks["pipeline"]
    tpl.has_resource_properties(
        "AWS::IAM::Role",
        {
            "RoleName": "syncstream-dev-github-deploy",
            "AssumeRolePolicyDocument": {
                "Statement": Match.array_with([
                    Match.object_like({
                        "Action": "sts:AssumeRoleWithWebIdentity",
                        "Condition": {
                            "StringEquals": {"token.actions.githubusercontent.com:aud": "sts.amazonaws.com"},
                            "StringLike": {"token.actions.githubusercontent.com:sub": [
                                "repo:hdungz@52479099/syncstream@1445492155:ref:refs/heads/main",
                                "repo:hdungz/syncstream:ref:refs/heads/main",
                            ]},
                        },
                    })
                ])
            },
        },
    )

    policies = tpl.find_resources("AWS::IAM::Policy")
    deny_stmts = [
        stmt for res in policies.values()
        for stmt in res["Properties"]["PolicyDocument"]["Statement"]
        if stmt.get("Sid") == "DenyModifyIamAndDeleteData"
    ]
    assert len(deny_stmts) == 1
    assert deny_stmts[0]["Effect"] == "Deny"
    assert "s3:DeleteBucket" in deny_stmts[0]["Action"]
    assert "rds:DeleteDBInstance" in deny_stmts[0]["Action"]
    assert "iam:Create*" in deny_stmts[0]["Action"]


def test_s206_eventbridge_rules_and_dlq(synthesized_stacks):
    tpl = synthesized_stacks["pipeline"]
    tpl.has_resource_properties(
        "AWS::SQS::Queue",
        {"QueueName": "syncstream-dev-dispatcher-dlq", "MessageRetentionPeriod": 1209600},
    )
    rules = {
        res["Properties"]["Name"]: res["Properties"]
        for res in tpl.find_resources("AWS::Events::Rule").values()
        if "Name" in res["Properties"]
    }
    assert {"syncstream-dev-ivs-events", "syncstream-dev-sfn-status", "syncstream-dev-ecs-task-state"}.issubset(rules.keys())
    assert "syncstream-dev-test-ivs-events" not in rules


def test_s307_e3_security_iam_matrix_and_rds_network_isolation(synthesized_stacks):
    data_tpl = synthesized_stacks["data"]
    pipeline_tpl = synthesized_stacks["pipeline"]

    data_tpl.has_resource_properties("AWS::RDS::DBInstance", {"PubliclyAccessible": False, "StorageEncrypted": True})
    ingress_rules = data_tpl.find_resources("AWS::EC2::SecurityGroupIngress")
    assert len(ingress_rules) == 1
    db_ingress = next(iter(ingress_rules.values()))["Properties"]
    assert db_ingress["FromPort"] == 5432 and db_ingress["ToPort"] == 5432
    assert "CidrIp" not in db_ingress and "SourceSecurityGroupId" in db_ingress

    policies = pipeline_tpl.find_resources("AWS::IAM::Policy")

    def _actions_for_policy(logical_prefix: str) -> set[str]:
        matched = [
            stmt for lid, res in policies.items() if lid.startswith(logical_prefix)
            for stmt in res["Properties"]["PolicyDocument"]["Statement"]
        ]
        actions: set[str] = set()
        for stmt in matched:
            act = stmt.get("Action", [])
            actions.update([act] if isinstance(act, str) else act)
        return actions

    dispatcher_actions = _actions_for_policy("DispatcherServiceRoleDefaultPolicy")
    assert "states:StartExecution" in dispatcher_actions
    assert not any(a.startswith(("s3:", "ivs:")) for a in dispatcher_actions)

    ffmpeg_actions = _actions_for_policy("FfmpegTaskTaskRoleDefaultPolicy")
    assert "s3:PutObject" in ffmpeg_actions
    assert not any(a.startswith(("s3:Delete", "secretsmanager:")) for a in ffmpeg_actions)

    transcribe_actions = _actions_for_policy("TranscribeStepServiceRoleDefaultPolicy")
    assert "transcribe:StartTranscriptionJob" in transcribe_actions
    assert not any(a.startswith("secretsmanager:") for a in transcribe_actions)

    publish_actions = _actions_for_policy("PublishServiceRoleDefaultPolicy")
    assert "s3:GetObject" in publish_actions and "s3:PutObject" not in publish_actions
    assert not any(a.startswith("s3:Delete") for a in publish_actions)

    status_sync_actions = _actions_for_policy("StatusSyncServiceRoleDefaultPolicy")
    assert "states:DescribeExecution" in status_sync_actions and "states:StartExecution" not in status_sync_actions
    assert not any(a.startswith("s3:") for a in status_sync_actions)


def test_s207_replay_behavior_requires_signed_cookie(synthesized_stacks):
    """S2.07: /ivs/* chỉ đọc qua OAC, bắt buộc trusted key group; API có đủ 3 biến CLOUDFRONT_* và vẫn không đọc S3."""
    app_tpl = synthesized_stacks["app"]
    data_tpl = synthesized_stacks["data"]

    dists = app_tpl.find_resources("AWS::CloudFront::Distribution")
    (dist,) = dists.values()
    behaviors = {b["PathPattern"]: b for b in dist["Properties"]["DistributionConfig"]["CacheBehaviors"]}
    ivs = behaviors["/ivs/*"]
    assert ivs["TrustedKeyGroups"], "behavior ivs/* phải yêu cầu trusted key group"
    assert ivs["AllowedMethods"] == ["GET", "HEAD"]
    assert ivs["ViewerProtocolPolicy"] == "redirect-to-https"
    app_tpl.resource_count_is("AWS::CloudFront::KeyGroup", 1)
    app_tpl.resource_count_is("AWS::CloudFront::PublicKey", 1)

    (task_def,) = app_tpl.find_resources("AWS::ECS::TaskDefinition").values()
    (api,) = [c for c in task_def["Properties"]["ContainerDefinitions"] if c["Name"] == "api"]
    env_names = {e["Name"] for e in api["Environment"]}
    assert {"CLOUDFRONT_DOMAIN", "CLOUDFRONT_KEY_PAIR_ID", "CLOUDFRONT_SIGNING_KEY_SECRET_ID"} <= env_names

    # CloudFront chỉ được đọc ivs/*, trong distribution của chính tài khoản; Deny của S1.05 vẫn còn.
    data_tpl.has_resource_properties(
        "AWS::S3::BucketPolicy",
        {
            "PolicyDocument": {
                "Statement": Match.array_with([
                    Match.object_like({"Sid": "DenyModifyOriginalIvsRecordings", "Effect": "Deny"}),
                    Match.object_like({
                        "Sid": "AllowCloudFrontReadRecordings",
                        "Effect": "Allow",
                        "Principal": {"Service": "cloudfront.amazonaws.com"},
                        "Action": "s3:GetObject",
                        "Condition": {"ArnLike": {
                            "aws:SourceArn": f"arn:aws:cloudfront::{CONFIG.account}:distribution/*"}},
                    }),
                ])
            }
        },
    )


def test_s208_api_task_can_invoke_only_the_configured_llm(synthesized_stacks):
    """FR-13: task API gọi đúng model đã cấu hình qua inference profile, không có bedrock:* hay model khác."""
    app_tpl = synthesized_stacks["app"]
    app_tpl.has_resource_properties(
        "AWS::ECS::TaskDefinition",
        {"ContainerDefinitions": Match.array_with([Match.object_like({
            "Name": "api",
            "Environment": Match.array_with([{"Name": "LLM_MODEL", "Value": CONFIG.llm_model}]),
        })])},
    )
    policies = app_tpl.find_resources("AWS::IAM::Policy")
    bedrock_statements = [
        stmt for lid, res in policies.items() if lid.startswith("ApiTaskTaskRoleDefaultPolicy")
        for stmt in res["Properties"]["PolicyDocument"]["Statement"]
        if "bedrock" in json.dumps(stmt.get("Action"))
    ]
    assert len(bedrock_statements) == 3
    model_id = CONFIG.llm_model.split(".", 1)[1]
    for stmt in bedrock_statements:
        assert stmt["Action"] == "bedrock:InvokeModel"
        assert stmt["Resource"].endswith(CONFIG.llm_model) or stmt["Resource"].endswith(model_id)


def test_s3_materials_bucket_private_cors_and_api_scope(synthesized_stacks):
    """Bucket tài liệu: private, HTTPS, CORS chỉ PUT từ CloudFront; task API chỉ đụng materials/ và submissions/."""
    app_tpl = synthesized_stacks["app"]
    buckets = app_tpl.find_resources("AWS::S3::Bucket", {"Properties": {"BucketName": Match.string_like_regexp(
        "syncstream-materials-")}})
    [(logical_id, bucket)] = buckets.items()
    assert bucket["DeletionPolicy"] == "Retain"
    props = bucket["Properties"]
    assert props["PublicAccessBlockConfiguration"]["BlockPublicPolicy"] is True
    [rule] = props["CorsConfiguration"]["CorsRules"]
    assert rule["AllowedMethods"] == ["PUT"] and rule["AllowedHeaders"] == ["Content-Type"]
    policies = app_tpl.find_resources("AWS::IAM::Policy")
    statements = [
        stmt for lid, res in policies.items() if lid.startswith("ApiTaskTaskRoleDefaultPolicy")
        for stmt in res["Properties"]["PolicyDocument"]["Statement"]
        if logical_id in json.dumps(stmt.get("Resource"))
    ]
    assert len(statements) == 1
    resources = json.dumps(statements[0]["Resource"])
    assert "/materials/*" in resources and "/submissions/*" in resources


_TEST_STAGE_SYNTH = """
import json, os, sys
sys.path.insert(0, os.getcwd())
import aws_cdk as cdk
from aws_cdk.assertions import Template
from syncstream_infra.config import CONFIG
from syncstream_infra.network import NetworkStack
from syncstream_infra.data import DataStack
from syncstream_infra.auth import AuthStack
from syncstream_infra.app_stack import AppStack
from syncstream_infra.pipeline import PipelineStack
app = cdk.App(context={"aws:cdk:bundling-stacks": []})
env = cdk.Environment(account=CONFIG.account, region=CONFIG.region)
n = NetworkStack(app, f"{CONFIG.prefix}-Network", env=env)
d = DataStack(app, f"{CONFIG.prefix}-Data", env=env, vpc=n.vpc, app_sg=n.app_sg)
a = AuthStack(app, f"{CONFIG.prefix}-Auth", env=env)
api = AppStack(app, f"{CONFIG.prefix}-App", env=env, vpc=n.vpc, app_sg=n.app_sg, db=d.db, recordings=d.recordings,
               user_pool=a.user_pool, web_client=a.web_client, recording_config_arn=d.recording_config.attr_arn,
               chat_logging_arn=d.chat_logging.attr_arn, playback_private_key=d.playback_private_key)
p = PipelineStack(app, f"{CONFIG.prefix}-Pipeline", env=env, vpc=n.vpc, app_sg=n.app_sg, db=d.db,
                  recordings=d.recordings, cluster=api.cluster, alb=api.alb, api_service=api.api)
tpl = Template.from_stack(p)
print(json.dumps({
    "oidc": len(tpl.find_resources("Custom::AWSCDKOpenIdConnectProvider"))
            + len(tpl.find_resources("AWS::IAM::OIDCProvider")),
    "rules": sorted(r["Properties"].get("Name", "") for r in tpl.find_resources("AWS::Events::Rule").values()),
}))
"""


def _synth_stage(**env):
    import subprocess
    out = subprocess.run(
        [sys.executable, "-c", _TEST_STAGE_SYNTH], cwd=Path(__file__).resolve().parents[1], check=True,
        capture_output=True, text=True, env={**os.environ, "CDK_SYNTH_PLACEHOLDER_KEY": "1", **env},
    ).stdout
    return json.loads(out.strip().splitlines()[-1])


def test_s303_test_stage_skips_github_oidc_and_has_e1_rule():
    """Stage test (E1) và disposable (NFR-17) dựng cùng tài khoản với dev: không tạo OIDC provider thứ hai."""
    result = _synth_stage(SYNCSTREAM_STAGE="test")
    assert result["oidc"] == 0
    assert "syncstream-test-test-ivs-events" in result["rules"]


def test_s303_dev_e1_rule_only_with_flag(synthesized_stacks):
    result = _synth_stage(SYNCSTREAM_STAGE="dev", SYNCSTREAM_E1_TEST_EVENTS="1")
    assert result["oidc"] == 1
    assert "syncstream-dev-test-ivs-events" in result["rules"]


def test_nfr07_api_scales_on_cpu_and_request_count(synthesized_stacks):
    tpl = synthesized_stacks["app"]
    policies = [r["Properties"]["TargetTrackingScalingPolicyConfiguration"]
                for r in tpl.find_resources("AWS::ApplicationAutoScaling::ScalingPolicy").values()]
    kinds = {p["PredefinedMetricSpecification"]["PredefinedMetricType"]: p["TargetValue"] for p in policies}
    assert kinds["ECSServiceAverageCPUUtilization"] == 60
    assert kinds["ALBRequestCountPerTarget"] == 2000
    tpl.has_resource_properties("AWS::ApplicationAutoScaling::ScalableTarget", {"MinCapacity": 1, "MaxCapacity": 6})
