"""Quyền gọi model Bedrock qua inference profile global, dùng chung cho Lambda summarize và task API."""

from aws_cdk import aws_iam as iam


def invoke_statements(region: str, account: str, model: str) -> list[iam.PolicyStatement]:
    """Policy 3 phần cho inference profile global (tài liệu Bedrock "Global cross-Region inference"):
    profile ở region gọi, foundation model ở region gọi, foundation model global (ARN không có region)."""
    model_id = model.split(".", 1)[1] if model.startswith("global.") else model
    profile_arn = f"arn:aws:bedrock:{region}:{account}:inference-profile/{model}"
    return [
        iam.PolicyStatement(
            actions=["bedrock:InvokeModel"], resources=[profile_arn],
            conditions={"StringEquals": {"aws:RequestedRegion": region}}),
        iam.PolicyStatement(
            actions=["bedrock:InvokeModel"],
            resources=[f"arn:aws:bedrock:{region}::foundation-model/{model_id}"],
            conditions={"StringEquals": {"aws:RequestedRegion": region,
                                         "bedrock:InferenceProfileArn": profile_arn}}),
        iam.PolicyStatement(
            actions=["bedrock:InvokeModel"],
            resources=[f"arn:aws:bedrock:::foundation-model/{model_id}"],
            conditions={"StringEquals": {"aws:RequestedRegion": "unspecified",
                                         "bedrock:InferenceProfileArn": profile_arn}}),
    ]
