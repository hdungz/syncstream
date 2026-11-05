"""Spike S0.08 (SRS mục 9, điểm 7 và 9): child workflow FFmpeg, Retry, Redrive và sự kiện trạng thái.

Chạy:   AWS_PROFILE=hdungz uv run --with "boto3[crt]" python spikes/s0.08/spike.py run
Dọn:    AWS_PROFILE=hdungz uv run --with "boto3[crt]" python spikes/s0.08/spike.py cleanup

Tài nguyên tạo ra đều có tên `ss-spike-*` và tag project=syncstream.
"""

import json
import sys
import time

import boto3

R = "ap-south-1"
TAGS = [{"Key": "project", "Value": "syncstream"}, {"Key": "purpose", "Value": "spike-S0.08"}]
LOG_GROUP = "/aws/events/ss-spike-sfn-status"

sess = boto3.Session(region_name=R)
acc = sess.client("sts").get_caller_identity()["Account"]
iam, ecs, ec2, sfn, ev, logs = (sess.client(s) for s in ("iam", "ecs", "ec2", "stepfunctions", "events", "logs"))
SM = lambda name: f"arn:aws:states:{R}:{acc}:stateMachine:{name}"


def trust(svc):
    return json.dumps({"Version": "2012-10-17", "Statement": [
        {"Effect": "Allow", "Principal": {"Service": svc}, "Action": "sts:AssumeRole"}]})


def ignore_exists(fn, **kw):
    try:
        return fn(**kw)
    except Exception as e:  # noqa: BLE001 - spike: bỏ qua lỗi "đã tồn tại"
        if "Exist" not in str(e) and "already" not in str(e).lower() and "Duplicate" not in str(e):
            raise


def setup():
    vpc = ec2.describe_vpcs(Filters=[{"Name": "isDefault", "Values": ["true"]}])["Vpcs"][0]["VpcId"]
    subnets = [s["SubnetId"] for s in ec2.describe_subnets(
        Filters=[{"Name": "vpc-id", "Values": [vpc]}, {"Name": "default-for-az", "Values": ["true"]}])["Subnets"]][:2]
    ignore_exists(ec2.create_security_group, GroupName="ss-spike-task", Description="spike S0.08 egress only",
                  VpcId=vpc, TagSpecifications=[{"ResourceType": "security-group", "Tags": TAGS}])
    sg = ec2.describe_security_groups(Filters=[{"Name": "group-name", "Values": ["ss-spike-task"]},
                                               {"Name": "vpc-id", "Values": [vpc]}])["SecurityGroups"][0]["GroupId"]

    ignore_exists(iam.create_role, RoleName="ss-spike-ecs-exec", AssumeRolePolicyDocument=trust("ecs-tasks.amazonaws.com"), Tags=TAGS)
    iam.attach_role_policy(RoleName="ss-spike-ecs-exec",
                           PolicyArn="arn:aws:iam::aws:policy/service-role/AmazonECSTaskExecutionRolePolicy")
    ignore_exists(iam.create_role, RoleName="ss-spike-sfn", AssumeRolePolicyDocument=trust("states.amazonaws.com"), Tags=TAGS)
    iam.put_role_policy(RoleName="ss-spike-sfn", PolicyName="spike", PolicyDocument=json.dumps({"Version": "2012-10-17", "Statement": [
        {"Effect": "Allow", "Action": "ecs:RunTask", "Resource": f"arn:aws:ecs:{R}:{acc}:task-definition/ss-spike-ffmpeg:*"},
        {"Effect": "Allow", "Action": ["ecs:StopTask", "ecs:DescribeTasks"], "Resource": "*"},
        {"Effect": "Allow", "Action": "iam:PassRole", "Resource": f"arn:aws:iam::{acc}:role/ss-spike-ecs-exec"},
        {"Effect": "Allow", "Action": "states:StartExecution", "Resource": f"arn:aws:states:{R}:{acc}:stateMachine:ss-spike-*"},
        {"Effect": "Allow", "Action": ["states:DescribeExecution", "states:StopExecution"],
         "Resource": f"arn:aws:states:{R}:{acc}:execution:ss-spike-*"},
        {"Effect": "Allow", "Action": ["events:PutTargets", "events:PutRule", "events:DescribeRule"], "Resource": [
            f"arn:aws:events:{R}:{acc}:rule/StepFunctionsGetEventsForECSTaskRule",
            f"arn:aws:events:{R}:{acc}:rule/StepFunctionsGetEventsForStepFunctionsExecutionRule"]}]}))

    ignore_exists(logs.create_log_group, logGroupName="/ss-spike/ffmpeg")
    logs.put_retention_policy(logGroupName="/ss-spike/ffmpeg", retentionInDays=7)
    ecs.create_cluster(clusterName="ss-spike", tags=[{"key": "project", "value": "syncstream"}])
    ecs.register_task_definition(
        family="ss-spike-ffmpeg", requiresCompatibilities=["FARGATE"], networkMode="awsvpc", cpu="256", memory="512",
        runtimePlatform={"cpuArchitecture": "ARM64", "operatingSystemFamily": "LINUX"},
        executionRoleArn=f"arn:aws:iam::{acc}:role/ss-spike-ecs-exec",
        containerDefinitions=[{"name": "ffmpeg", "image": "public.ecr.aws/docker/library/alpine:3.20", "essential": True,
                               "command": ["sh", "-c", "exit 0"],
                               "logConfiguration": {"logDriver": "awslogs", "options": {
                                   "awslogs-group": "/ss-spike/ffmpeg", "awslogs-region": R, "awslogs-stream-prefix": "t"}}}])

    # Điểm 9: bắt mọi sự kiện trạng thái của ss-spike-pipeline vào CloudWatch Logs.
    ignore_exists(logs.create_log_group, logGroupName=LOG_GROUP)
    logs.put_retention_policy(logGroupName=LOG_GROUP, retentionInDays=7)
    logs.put_resource_policy(policyName="ss-spike-events-to-logs", policyDocument=json.dumps({"Version": "2012-10-17", "Statement": [{
        "Effect": "Allow", "Principal": {"Service": ["events.amazonaws.com", "delivery.logs.amazonaws.com"]},
        "Action": ["logs:CreateLogStream", "logs:PutLogEvents"],
        "Resource": f"arn:aws:logs:{R}:{acc}:log-group:{LOG_GROUP}:*"}]}))
    ev.put_rule(Name="ss-spike-sfn-status", State="ENABLED", EventPattern=json.dumps({
        "source": ["aws.states"], "detail-type": ["Step Functions Execution Status Change"],
        "detail": {"stateMachineArn": [SM("ss-spike-pipeline")]}}))
    ev.put_targets(Rule="ss-spike-sfn-status", Targets=[{"Id": "logs", "Arn": f"arn:aws:logs:{R}:{acc}:log-group:{LOG_GROUP}"}])

    time.sleep(10)  # chờ IAM role lan truyền
    child_def = {
        "StartAt": "RunFfmpeg",
        "States": {
            "RunFfmpeg": {"Type": "Task", "Resource": "arn:aws:states:::ecs:runTask.sync",
                          "Parameters": {"Cluster": "ss-spike", "TaskDefinition": "ss-spike-ffmpeg", "LaunchType": "FARGATE",
                                         "NetworkConfiguration": {"AwsvpcConfiguration": {
                                             "Subnets": subnets, "SecurityGroups": [sg], "AssignPublicIp": "ENABLED"}},
                                         "Overrides": {"ContainerOverrides": [{"Name": "ffmpeg", "Command.$": "$.cmd"}]}},
                          "ResultSelector": {"exit.$": "$.Containers[0].ExitCode"}, "Next": "CheckExit"},
            "CheckExit": {"Type": "Choice", "Choices": [{"Variable": "$.exit", "NumericEquals": 0, "Next": "Ok"}],
                          "Default": "FfmpegFailed"},
            "FfmpegFailed": {"Type": "Fail", "Error": "FfmpegNonZeroExit"},
            "Ok": {"Type": "Succeed"}}}
    parent_def = {
        "StartAt": "EXTRACT_AUDIO",
        "States": {
            "EXTRACT_AUDIO": {"Type": "Task", "Resource": "arn:aws:states:::states:startExecution.sync:2",
                              "Parameters": {"StateMachineArn": SM("ss-spike-extract-audio"), "Input": {"cmd.$": "$.cmd"}},
                              "Retry": [{"ErrorEquals": ["States.TaskFailed"], "MaxAttempts": 1, "IntervalSeconds": 5}],
                              "Next": "TRANSCRIBE"},
            "TRANSCRIBE": {"Type": "Pass", "End": True}}}
    role = f"arn:aws:iam::{acc}:role/ss-spike-sfn"
    for name, d in (("ss-spike-extract-audio", child_def), ("ss-spike-pipeline", parent_def)):
        try:
            sfn.create_state_machine(name=name, definition=json.dumps(d), roleArn=role, type="STANDARD",
                                     tags=[{"key": "project", "value": "syncstream"}])
        except sfn.exceptions.StateMachineAlreadyExists:
            sfn.update_state_machine(stateMachineArn=SM(name), definition=json.dumps(d), roleArn=role)
    return child_def


def wait(arn):
    while (d := sfn.describe_execution(executionArn=arn))["status"] == "RUNNING":
        time.sleep(10)
    return d


def children():
    return sfn.list_executions(stateMachineArn=SM("ss-spike-extract-audio"))["executions"]


def stopped_tasks():
    arns = ecs.list_tasks(cluster="ss-spike", desiredStatus="STOPPED")["taskArns"]
    return [t["containers"][0].get("exitCode") for t in ecs.describe_tasks(cluster="ss-spike", tasks=arns)["tasks"]] if arns else []


def run():
    child_def = setup()
    name = f"run-{int(time.time())}"
    ex = sfn.start_execution(stateMachineArn=SM("ss-spike-pipeline"), name=name,
                             input=json.dumps({"cmd": ["sh", "-c", "echo ffmpeg gia lap loi; exit 1"]}))["executionArn"]
    d = wait(ex)
    print("1) exit 1:", d["status"], d.get("error"), "| child:", [c["status"] for c in children()], "| task exit:", stopped_tasks())

    child_def["States"]["RunFfmpeg"]["Parameters"]["Overrides"]["ContainerOverrides"][0] = {
        "Name": "ffmpeg", "Command": ["sh", "-c", "echo ffmpeg da sua; exit 0"]}
    sfn.update_state_machine(stateMachineArn=SM("ss-spike-extract-audio"), definition=json.dumps(child_def))
    time.sleep(3)
    sfn.redrive_execution(executionArn=ex)
    d = wait(ex)
    hist = [e["type"] for e in sfn.get_execution_history(executionArn=ex, maxResults=100)["events"]]
    print("2) redrive:", d["status"], "redriveCount =", d.get("redriveCount"),
          "| tới TRANSCRIBE:", "PassStateEntered" in hist,
          "| child:", [c["status"] for c in children()], "| task exit:", stopped_tasks())

    time.sleep(30)  # sự kiện EventBridge tới CloudWatch Logs có độ trễ
    msgs = [json.loads(e["message"]) for e in logs.filter_log_events(logGroupName=LOG_GROUP)["events"]]
    mine = [(m["detail"]["status"], m["detail"].get("redriveCount"), m["time"]) for m in msgs
            if m["detail"]["executionArn"] == ex]
    print("3) sự kiện trạng thái:", sorted(mine, key=lambda x: x[2]))


def cleanup():
    for name in ("ss-spike-pipeline", "ss-spike-extract-audio"):
        ignore_exists(sfn.delete_state_machine, stateMachineArn=SM(name))
    ev.remove_targets(Rule="ss-spike-sfn-status", Ids=["logs"])
    ev.delete_rule(Name="ss-spike-sfn-status")
    logs.delete_resource_policy(policyName="ss-spike-events-to-logs")
    for g in ("/ss-spike/ffmpeg", LOG_GROUP):
        logs.delete_log_group(logGroupName=g)
    for td in ecs.list_task_definitions(familyPrefix="ss-spike-ffmpeg")["taskDefinitionArns"]:
        ecs.deregister_task_definition(taskDefinition=td)
        ecs.delete_task_definitions(taskDefinitions=[td])
    ecs.delete_cluster(cluster="ss-spike")
    for sg in ec2.describe_security_groups(Filters=[{"Name": "group-name", "Values": ["ss-spike-task"]}])["SecurityGroups"]:
        ec2.delete_security_group(GroupId=sg["GroupId"])
    iam.delete_role_policy(RoleName="ss-spike-sfn", PolicyName="spike")
    iam.delete_role(RoleName="ss-spike-sfn")
    iam.detach_role_policy(RoleName="ss-spike-ecs-exec",
                           PolicyArn="arn:aws:iam::aws:policy/service-role/AmazonECSTaskExecutionRolePolicy")
    iam.delete_role(RoleName="ss-spike-ecs-exec")
    print("đã dọn")


if __name__ == "__main__":
    {"run": run, "cleanup": cleanup}[sys.argv[1]]()
