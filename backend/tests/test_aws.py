import base64
import json
from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import uuid4

import time
import boto3
import jwt
import pytest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, padding, rsa

from app import aws
from app.aws import AwsGateway, ChannelInfo


class FakeClient:
    def __init__(self):
        self.calls = []
        self.responses = {}

    def __getattr__(self, operation):
        def call(**kwargs):
            self.calls.append((operation, kwargs))
            return self.responses[operation]
        return call

    def get_paginator(self, operation):
        assert operation == "list_stream_keys"
        return SimpleNamespace(paginate=lambda **kwargs: iter([self.list_stream_keys(**kwargs)]))


@pytest.fixture
def gateway(monkeypatch):
    clients = {name: FakeClient() for name in ("ivs", "ivschat", "secretsmanager", "cognito-idp")}
    created = []

    def client(name, **kwargs):
        created.append((name, kwargs))
        return clients[name]

    monkeypatch.setattr(boto3, "client", client)
    monkeypatch.setenv("AWS_REGION_NAME", "ap-south-1")
    monkeypatch.setenv("IVS_RECORDING_CONFIG_ARN", "arn:local:recording")
    monkeypatch.setenv("IVS_CHAT_LOGGING_CONFIG_ARN", "arn:local:logging")
    monkeypatch.setenv("IVS_PLAYBACK_KEY_SECRET_ID", "local-playback-key")
    monkeypatch.setenv("CLOUDFRONT_SIGNING_KEY_SECRET_ID", "local-cloudfront-key")
    monkeypatch.setenv("CLOUDFRONT_KEY_PAIR_ID", "local-key-pair-id")
    monkeypatch.setenv("COGNITO_USER_POOL_ID", "local-pool")
    return AwsGateway(), clients, created


def test_provisioning_names_tags_and_client_reuse(gateway):
    gateway, clients, created = gateway
    assert created == []
    sid, cid = uuid4(), uuid4()
    channel = {"arn": "arn:local:channel", "playbackUrl": "https://playback.example/live.m3u8",
               "ingestEndpoint": "ingest.example"}
    clients["ivs"].responses.update(create_channel={"channel": channel}, get_channel={"channel": channel},
                                    delete_channel={})
    clients["ivschat"].responses.update(create_room={"arn": "arn:local:room"}, delete_room={})
    assert gateway.create_channel(sid, cid) == ChannelInfo.from_response(channel)
    assert gateway.get_channel(channel["arn"]) == ChannelInfo.from_response(channel)
    assert gateway.create_room(sid, cid) == "arn:local:room"
    gateway.delete_room("arn:local:room")
    gateway.delete_channel(channel["arn"])
    tags = {"project": "syncstream", "session_id": str(sid), "class_id": str(cid), "created_at": None,}
    created_at = clients["ivs"].calls[0][1]["tags"]["created_at"]
    assert created_at.isdigit()
    assert abs(int(created_at) - int(time.time())) <= 5
    tags["created_at"] = created_at

    assert clients["ivschat"].calls[0][1]["tags"]["created_at"] == created_at
    assert clients["ivs"].calls == [
        ("create_channel", {"name": f"ss-{sid}", "latencyMode": "LOW", "authorized": True,
                            "recordingConfigurationArn": "arn:local:recording", "tags": tags,
                            "type": "ADVANCED_HD", "preset": "CONSTRAINED_BANDWIDTH_DELIVERY"}),
        ("delete_channel", {"arn": channel["arn"]}),  # get_channel lấy từ cache của create_channel
    ]
    assert clients["ivschat"].calls == [
        ("create_room", {"name": f"ss-{sid}", "loggingConfigurationIdentifiers": ["arn:local:logging"],
                         "tags": tags}), ("delete_room", {"identifier": "arn:local:room"}),
    ]
    assert [name for name, _ in created] == ["ivs", "ivschat"]
    assert all(kwargs["region_name"] == "ap-south-1" for _, kwargs in created)


def test_get_channel_cached_until_delete(gateway):
    gateway, clients, _ = gateway
    channel = {"arn": "arn:local:channel", "playbackUrl": "https://playback.example/live.m3u8",
               "ingestEndpoint": "ingest.example"}
    clients["ivs"].responses.update(get_channel={"channel": channel}, delete_channel={})
    for _ in range(3):
        assert gateway.get_channel(channel["arn"]) == ChannelInfo.from_response(channel)
    gateway.delete_channel(channel["arn"])
    gateway.get_channel(channel["arn"])
    assert [name for name, _ in clients["ivs"].calls] == ["get_channel", "delete_channel", "get_channel"]


def test_stream_key_list_then_get(gateway):
    gateway, clients, _ = gateway
    clients["ivs"].responses.update(list_stream_keys={"streamKeys": [{"arn": "arn:key"}]},
                                    get_stream_key={"streamKey": {"value": "secret-stream-key"}})
    assert gateway.get_stream_key("arn:channel") == "secret-stream-key"
    assert clients["ivs"].calls == [("list_stream_keys", {"channelArn": "arn:channel"}),
                                    ("get_stream_key", {"arn": "arn:key"})]


@pytest.mark.parametrize("teacher", [True, False])
def test_chat_token_request(gateway, teacher):
    gateway, clients, _ = gateway
    expires = datetime(2030, 1, 1, tzinfo=UTC)
    clients["ivschat"].responses["create_chat_token"] = {"token": "chat-token", "sessionExpirationTime": expires}
    caps = ["SEND_MESSAGE"] + (["DELETE_MESSAGE", "DISCONNECT_USER"] if teacher else [])
    assert gateway.create_chat_token("arn:room", "sub", "Tên", caps) == ("chat-token", expires)
    assert clients["ivschat"].calls == [("create_chat_token", {
        "roomIdentifier": "arn:room", "userId": "sub", "capabilities": caps, "sessionDurationInMinutes": 180,
        "attributes": {"displayName": "Tên", "role": "teacher" if teacher else "student"},
    })]


def test_signing_key_cached_and_token_verifies(gateway):
    gateway, clients, _ = gateway
    key = ec.generate_private_key(ec.SECP384R1())
    clients["secretsmanager"].responses["get_secret_value"] = {"SecretString": key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption(),
    ).decode()}
    before = datetime.now(UTC).timestamp()
    for _ in range(2):
        token, expires = gateway.sign_playback_token("arn:channel", 600)
        claims = jwt.decode(token, key.public_key(), algorithms=["ES384"])
        assert claims == {"aws:channel-arn": "arn:channel", "aws:access-control-allow-origin": "*",
                          "exp": int(expires.timestamp())}
        assert before + 599 <= claims["exp"] <= datetime.now(UTC).timestamp() + 600
    assert clients["secretsmanager"].calls == [("get_secret_value", {"SecretId": "local-playback-key"})]


def test_wrong_signing_curve_rejected(gateway):
    gateway, clients, _ = gateway
    key = ec.generate_private_key(ec.SECP256R1())
    clients["secretsmanager"].responses["get_secret_value"] = {"SecretString": key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption(),
    ).decode()}
    with pytest.raises(ValueError, match="P-384"):
        gateway.sign_playback_token("arn:channel", 600)


def test_cloudfront_signed_cookie_policy_and_key_cached(gateway):
    gateway, clients, _ = gateway
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    clients["secretsmanager"].responses["get_secret_value"] = {"SecretString": key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption(),
    ).decode()}
    resource = "https://cdn.example.test/ivs/v1/123456789012/channel-1/*"
    before = datetime.now(UTC).timestamp()
    for _ in range(2):
        cookies, expires = gateway.sign_cloudfront_cookies(resource, 7200)
        policy_bytes = (cookies["CloudFront-Policy"].replace("-", "+").replace("_", "=")
                        .replace("~", "/").encode("ascii"))
        policy_raw = base64.b64decode(policy_bytes)
        policy = json.loads(policy_raw)
        signature_text = cookies["CloudFront-Signature"]
        signature = base64.b64decode(signature_text.replace("-", "+").replace("_", "=")
                                     .replace("~", "/"))
        key.public_key().verify(signature, policy_raw, padding.PKCS1v15(), hashes.SHA1())
        statement = policy["Statement"][0]
        assert statement["Resource"] == resource
        expires_epoch = statement["Condition"]["DateLessThan"]["AWS:EpochTime"]
        assert before + 7199 <= expires_epoch <= datetime.now(UTC).timestamp() + 7200
        assert cookies["CloudFront-Key-Pair-Id"] == "local-key-pair-id"
        assert int(expires.timestamp()) == statement["Condition"]["DateLessThan"]["AWS:EpochTime"]
    assert clients["secretsmanager"].calls == [("get_secret_value", {"SecretId": "local-cloudfront-key"})]


def test_cloudfront_rejects_non_rsa_key(gateway):
    gateway, clients, _ = gateway
    key = ec.generate_private_key(ec.SECP384R1())
    clients["secretsmanager"].responses["get_secret_value"] = {"SecretString": key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption(),
    ).decode()}
    with pytest.raises(ValueError, match="RSA"):
        gateway.sign_cloudfront_cookies("https://cdn.example.test/ivs/*", 7200)


@pytest.mark.parametrize(("attributes", "expected"), [
    ({"name": "Tên người dùng", "email": "mail@example.com"}, "Tên người dùng"),
    ({"email": "mail@example.com"}, "mail"), ({"name": "  ", "email": "mail@example.com"}, "mail"),
    ({}, "Người dùng"),
])
def test_display_name_fallbacks_and_ttl(gateway, monkeypatch, attributes, expected):
    gateway, clients, _ = gateway
    now = [1000.0]
    monkeypatch.setattr(aws, "monotonic", lambda: now[0])
    clients["cognito-idp"].responses["admin_get_user"] = {
        "UserAttributes": [{"Name": k, "Value": v} for k, v in attributes.items()],
    }
    assert gateway.display_name("username-claim") == expected
    assert gateway.display_name("username-claim") == expected
    assert clients["cognito-idp"].calls == [("admin_get_user", {"UserPoolId": "local-pool", "Username": "username-claim"})]
    now[0] += 301
    assert gateway.display_name("username-claim") == expected
    assert len(clients["cognito-idp"].calls) == 2


def test_display_name_cache_bounded(gateway):
    gateway, clients, _ = gateway
    clients["cognito-idp"].responses["admin_get_user"] = {"UserAttributes": []}
    for i in range(257):
        gateway.display_name(f"username-{i}")
    assert len(gateway._names) == 256
    assert "username-0" not in gateway._names


# --- LLM trên Bedrock: bắt trả qua tool có schema (25/11: trợ giảng hỏng 3/11 câu vì đọc JSON từ văn bản) ---

SCHEMA = {"type": "object", "properties": {"answer": {"type": ["string", "null"]}}, "required": ["answer"]}


@pytest.fixture
def bedrock(monkeypatch):
    fake = FakeClient()
    monkeypatch.setattr(boto3, "client", lambda name, **kwargs: fake)
    monkeypatch.setenv("LLM_MODEL", "global.anthropic.claude-haiku-4-5-20251001-v1:0")
    return AwsGateway(), fake


def tool_reply(payload, stop="tool_use", name=aws.LLM_TOOL):
    return {"stopReason": stop, "output": {"message": {"role": "assistant", "content": [
        {"text": "Mình gửi kết quả:"}, {"toolUse": {"toolUseId": "t1", "name": name, "input": payload}}]}}}


def test_llm_json_forces_the_schema_tool_and_returns_its_input(bedrock):
    gateway, client = bedrock
    client.responses["converse"] = tool_reply({"answer": 'Có "dấu ngoặc kép"\nvà xuống dòng {x}'})
    text = gateway.llm_json("hệ thống", "câu hỏi", schema=SCHEMA)
    assert json.loads(text) == {"answer": 'Có "dấu ngoặc kép"\nvà xuống dòng {x}'}
    request = client.calls[0][1]
    assert request["toolConfig"]["toolChoice"] == {"tool": {"name": aws.LLM_TOOL}}
    assert request["toolConfig"]["tools"][0]["toolSpec"]["inputSchema"] == {"json": SCHEMA}
    assert request["inferenceConfig"]["maxTokens"] == aws.LLM_MAX_TOKENS


@pytest.mark.parametrize("reply", [
    tool_reply({"answer": "bị cắt"}, stop="max_tokens"),
    {"stopReason": "end_turn", "output": {"message": {"content": [{"text": '{"answer": "không gọi tool"}'}]}}},
    tool_reply({"answer": "tool khác"}, name="khac"),
])
def test_llm_json_reports_unusable_output(bedrock, reply):
    gateway, client = bedrock
    client.responses["converse"] = reply
    with pytest.raises(aws.LlmOutputError):
        gateway.llm_json("hệ thống", "câu hỏi", schema=SCHEMA)


def test_llm_json_without_schema_returns_text(bedrock):
    gateway, client = bedrock
    client.responses["converse"] = {"stopReason": "end_turn",
                                    "output": {"message": {"content": [{"text": "xin chào"}]}}}
    assert gateway.llm_json("hệ thống", "câu hỏi") == "xin chào"
    assert "toolConfig" not in client.calls[0][1]


@pytest.mark.parametrize(("text", "expected"), [
    ('{"answer": "a", "cited_chunks": [1]}', {"answer": "a", "cited_chunks": [1]}),
    # Chữ thừa có ngoặc nhọn trước JSON: cách cũ cắt từ "{" đầu tiên nên hỏng.
    ('Công thức {E = kq/r²}. Kết quả: {"answer": "b", "cited_chunks": []} xong.', {"answer": "b", "cited_chunks": []}),
    # Xuống dòng thật trong chuỗi: json.loads mặc định (strict) từ chối.
    ('```json\n{"answer": "dòng 1\ndòng 2", "cited_chunks": [2]}\n```', {"answer": "dòng 1\ndòng 2", "cited_chunks": [2]}),
])
def test_parse_llm_json_tolerates_text_around_and_raw_newlines(text, expected):
    assert aws.parse_llm_json(text, "cited_chunks") == expected


@pytest.mark.parametrize("text", ["", "không có JSON", '{"answer": "bị cắt', '{"khac": 1}'])
def test_parse_llm_json_rejects_unusable_text(text):
    with pytest.raises(aws.LlmOutputError):
        aws.parse_llm_json(text, "cited_chunks")


@pytest.mark.parametrize(("env", "expected"), [
    (None, {"type": "ADVANCED_HD", "preset": "CONSTRAINED_BANDWIDTH_DELIVERY"}),
    ("BASIC", {"type": "BASIC"}),  # quay về một mức không cần sửa code; BASIC không nhận preset
    ("ADVANCED_SD", {"type": "ADVANCED_SD", "preset": "CONSTRAINED_BANDWIDTH_DELIVERY"}),
])
def test_channel_type_is_transcoded_by_default(gateway, monkeypatch, env, expected):
    gateway, clients, _ = gateway
    if env:
        monkeypatch.setenv("IVS_CHANNEL_TYPE", env)
    channel = {"arn": "arn:local:channel", "playbackUrl": "https://p.example/live.m3u8", "ingestEndpoint": "i.example"}
    clients["ivs"].responses["create_channel"] = {"channel": channel}
    gateway.create_channel(uuid4(), uuid4())
    request = clients["ivs"].calls[0][1]
    assert {k: request[k] for k in ("type", "preset") if k in request} == expected
