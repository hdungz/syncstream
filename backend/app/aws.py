"""AWS boundary; clients and signing material stay private to this process."""

import base64
import json
import logging
import os
import time
from collections import OrderedDict
from dataclasses import dataclass
from datetime import UTC, datetime
from threading import RLock
from time import monotonic
from typing import Annotated, Any
from urllib.parse import quote
from uuid import UUID

import boto3
import jwt
from botocore.config import Config
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, padding, rsa
from fastapi import Depends

logger = logging.getLogger(__name__)

CHANNEL_CACHE_SIZE = 1000
# NFR-19: kênh chuyển mã ra nhiều mức (720p, 480p, 360p, 160p, chỉ âm thanh) để người xem mạng yếu tự hạ chất lượng;
# mỗi người xem bị tính theo mức mình nhận. Preset tiết kiệm băng thông hợp với bài giảng (slide, người nói).
# BASIC (một mức, rẻ phí nhận luồng hơn) vẫn đặt lại được bằng biến môi trường, không cần sửa code.
CHANNEL_TYPE = "ADVANCED_HD"
CHANNEL_PRESET = "CONSTRAINED_BANDWIDTH_DELIVERY"
LLM_TOOL = "gui_ket_qua"
LLM_MAX_TOKENS = 2000
# Lần đầu quá 9 giây thì không hỏi lại: mỗi lần tối đa 20 giây, CloudFront cắt request sau 30 giây.
LLM_RETRY_BUDGET_S = 9


class LlmOutputError(ValueError):
    """LLM trả về nhưng không dùng được (bị cắt, không gọi tool, không có JSON hợp lệ); hỏi lại có thể được."""


def parse_llm_json(text: str, key: str) -> dict:
    """Object JSON đầu tiên trong `text` có khóa `key`.

    Dự phòng cho câu trả lời dạng văn bản: bỏ qua chữ thừa hay dấu ngoặc nhọn trước JSON và chấp nhận xuống dòng
    thật trong chuỗi (strict=False), thay vì cắt từ dấu `{` đầu tới dấu `}` cuối.
    """
    decoder = json.JSONDecoder(strict=False)
    start = text.find("{")
    while start != -1:
        try:
            value, _ = decoder.raw_decode(text, start)
        except ValueError:
            pass
        else:
            if isinstance(value, dict) and key in value:
                return value
        start = text.find("{", start + 1)
    raise LlmOutputError("LLM không trả JSON hợp lệ")


def llm_object(aws: "AwsGateway", system: str, user: str, schema: dict, key: str,
               images: list[bytes] | None = None, log_name: str = "llm") -> dict:
    """Gọi LLM có schema, đọc object kết quả; kết quả hỏng thì hỏi lại một lần nếu còn thời gian.

    Chỉ hỏi lại khi LLM trả về mà không dùng được (`LlmOutputError`); hết giờ, bị giới hạn tần suất hay lỗi quyền
    thì ném ngay để người gọi xử lý như cũ. Log chỉ ghi lý do, không ghi nội dung bài giảng hay câu trả lời.
    """
    started = monotonic()
    for attempt in (1, 2):
        try:
            return parse_llm_json(aws.llm_json(system, user, images=images, schema=schema), key)
        except LlmOutputError as exc:
            logger.warning(json.dumps({"message": f"{log_name}_bad_output", "attempt": attempt,
                                       "elapsed_s": round(monotonic() - started, 2), "detail": str(exc)[:200]},
                                      ensure_ascii=False))
            if attempt == 2 or monotonic() - started > LLM_RETRY_BUDGET_S:
                raise
    raise AssertionError("không tới được")


@dataclass(frozen=True)
class ChannelInfo:
    arn: str
    playback_url: str
    ingest_endpoint: str

    @classmethod
    def from_response(cls, channel: dict) -> "ChannelInfo":
        return cls(channel["arn"], channel["playbackUrl"], channel["ingestEndpoint"])


class AwsGateway:
    def __init__(self) -> None:
        self._clients: dict[str, Any] = {}
        self._lock = RLock()
        self._playback_key: ec.EllipticCurvePrivateKey | None = None
        self._cloudfront_key: rsa.RSAPrivateKey | None = None
        self._names: OrderedDict[str, tuple[float, str]] = OrderedDict()
        # playbackUrl và ingestEndpoint của một kênh IVS không đổi suốt đời kênh: nhớ trong task để /playback và
        # /broadcast không gọi GetChannel mỗi lần học sinh vào (đo 20/11: 400 người xem làm IVS trả
        # TooManyRequestsException, 0,72% request lỗi 502).
        self._channels: OrderedDict[str, ChannelInfo] = OrderedDict()

    def _client(self, service: str) -> Any:
        # FastAPI sync routes run in threads; serialize lazy client creation.
        with self._lock:
            if service not in self._clients:
                self._clients[service] = boto3.client(
                    service, region_name=os.getenv("AWS_REGION_NAME", "ap-south-1"),
                    config=Config(connect_timeout=5, read_timeout=10, max_pool_connections=50,
                                  retries={"mode": "standard", "total_max_attempts": 3}),
                )
            return self._clients[service]

    @staticmethod
    def _tags(session_id: UUID, class_id: UUID) -> dict[str, str]:
        return {
            "project": "syncstream",
            "session_id": str(session_id),
            "class_id": str(class_id),
            "created_at": str(int(time.time())),
        }

    @staticmethod
    def _channel_type() -> dict[str, str]:
        kind = os.getenv("IVS_CHANNEL_TYPE", CHANNEL_TYPE)
        # preset chỉ hợp lệ với ADVANCED_*; gửi kèm BASIC hay STANDARD thì IVS báo lỗi.
        return {"type": kind, "preset": CHANNEL_PRESET} if kind.startswith("ADVANCED") else {"type": kind}

    def create_channel(self, session_id: UUID, class_id: UUID) -> ChannelInfo:
        result = self._client("ivs").create_channel(
            name=f"ss-{session_id}", latencyMode="LOW", authorized=True,
            recordingConfigurationArn=os.environ["IVS_RECORDING_CONFIG_ARN"],
            tags=self._tags(session_id, class_id), **self._channel_type(),
        )
        return self._remember(ChannelInfo.from_response(result["channel"]))

    def _remember(self, channel: ChannelInfo) -> ChannelInfo:
        with self._lock:
            self._channels[channel.arn] = channel
            self._channels.move_to_end(channel.arn)
            while len(self._channels) > CHANNEL_CACHE_SIZE:
                self._channels.popitem(last=False)
        return channel

    def get_channel(self, arn: str) -> ChannelInfo:
        with self._lock:
            cached = self._channels.get(arn)
        if cached:
            return cached
        return self._remember(ChannelInfo.from_response(self._client("ivs").get_channel(arn=arn)["channel"]))

    def delete_channel(self, arn: str) -> None:
        with self._lock:
            self._channels.pop(arn, None)
        client = self._client("ivs")
        try:
            client.delete_channel(arn=arn)
        except client.exceptions.ResourceNotFoundException:
            pass

    def get_stream_key(self, channel_arn: str) -> str:
        client = self._client("ivs")
        for page in client.get_paginator("list_stream_keys").paginate(channelArn=channel_arn):
            for key in page["streamKeys"]:
                return client.get_stream_key(arn=key["arn"])["streamKey"]["value"]
        raise RuntimeError("Kênh IVS chưa có stream key")

    def end_broadcast(self, channel_arn: str) -> None:
        """Ngắt luồng đang phát và xóa stream key, để OBS không phát lại vào buổi đã kết thúc."""
        client = self._client("ivs")
        try:
            client.stop_stream(channelArn=channel_arn)
        except client.exceptions.ChannelNotBroadcasting:
            pass
        for page in client.get_paginator("list_stream_keys").paginate(channelArn=channel_arn):
            for key in page["streamKeys"]:
                client.delete_stream_key(arn=key["arn"])

    def start_pipeline(self, session_id: UUID, execution_input: str) -> str | None:
        """Khởi động execution ss-{session_id} (SRS 6.3). Trả ARN; None nếu chưa cấu hình state machine.

        Cùng tên, cùng input khi đang chạy trả lại execution cũ; ExecutionAlreadyExists coi là đã khởi động.
        """
        state_machine_arn = os.getenv("STATE_MACHINE_ARN")
        if not state_machine_arn:
            return None
        name = f"ss-{session_id}"
        client = self._client("stepfunctions")
        try:
            return client.start_execution(stateMachineArn=state_machine_arn, name=name,
                                          input=execution_input)["executionArn"]
        except client.exceptions.ExecutionAlreadyExists:
            return state_machine_arn.replace(":stateMachine:", ":execution:", 1) + ":" + name

    def create_room(self, session_id: UUID, class_id: UUID) -> str:
        result = self._client("ivschat").create_room(
            name=f"ss-{session_id}",
            loggingConfigurationIdentifiers=[os.environ["IVS_CHAT_LOGGING_CONFIG_ARN"]],
            tags=self._tags(session_id, class_id),
        )
        return result["arn"]

    def delete_room(self, arn: str) -> None:
        client = self._client("ivschat")
        try:
            client.delete_room(identifier=arn)
        except client.exceptions.ResourceNotFoundException:
            pass

    def create_chat_token(self, room_arn: str, user_id: str, display_name: str,
                          capabilities: list[str]) -> tuple[str, datetime]:
        result = self._client("ivschat").create_chat_token(
            roomIdentifier=room_arn, userId=user_id, capabilities=capabilities,
            sessionDurationInMinutes=180,
            attributes={"displayName": display_name,
                        "role": "teacher" if "DELETE_MESSAGE" in capabilities else "student"},
        )
        return result["token"], result["sessionExpirationTime"]

    def sign_playback_token(self, channel_arn: str, ttl: int) -> tuple[str, datetime]:
        with self._lock:
            if self._playback_key is None:
                pem = self._client("secretsmanager").get_secret_value(
                    SecretId=os.environ["IVS_PLAYBACK_KEY_SECRET_ID"],
                )["SecretString"]
                key = serialization.load_pem_private_key(pem.encode(), password=None)
                if not isinstance(key, ec.EllipticCurvePrivateKey) or not isinstance(key.curve, ec.SECP384R1):
                    raise ValueError("Khóa playback phải là EC P-384")
                self._playback_key = key
            key = self._playback_key
        expires_at = datetime.fromtimestamp(int(datetime.now(UTC).timestamp()) + ttl, UTC)
        token = jwt.encode({"aws:channel-arn": channel_arn, "aws:access-control-allow-origin": "*",
                            "exp": expires_at}, key, algorithm="ES384")
        return token, expires_at

    @staticmethod
    def _cloudfront_b64(value: bytes) -> str:
        return (base64.b64encode(value).replace(b"+", b"-").replace(b"=", b"_")
                .replace(b"/", b"~").decode("ascii"))

    def sign_cloudfront_cookies(self, resource_url: str, ttl: int) -> tuple[dict[str, str], datetime]:
        """Sign a custom CloudFront policy for one channel folder using a separate RSA key."""
        with self._lock:
            if self._cloudfront_key is None:
                pem = self._client("secretsmanager").get_secret_value(
                    SecretId=os.environ["CLOUDFRONT_SIGNING_KEY_SECRET_ID"],
                )["SecretString"]
                key = serialization.load_pem_private_key(pem.encode(), password=None)
                if not isinstance(key, rsa.RSAPrivateKey) or key.key_size < 2048:
                    raise ValueError("Khóa ký CloudFront phải là RSA tối thiểu 2048 bit")
                self._cloudfront_key = key
            key = self._cloudfront_key

        expires_at = datetime.fromtimestamp(int(datetime.now(UTC).timestamp()) + ttl, UTC)
        policy = json.dumps(
            {"Statement": [{"Resource": resource_url,
                            "Condition": {"DateLessThan": {"AWS:EpochTime": int(expires_at.timestamp())}}}]},
            separators=(",", ":"),
        ).encode("utf-8")
        signature = key.sign(policy, padding.PKCS1v15(), hashes.SHA1())
        cookies = {
            "CloudFront-Policy": self._cloudfront_b64(policy),
            "CloudFront-Signature": self._cloudfront_b64(signature),
            "CloudFront-Key-Pair-Id": os.environ["CLOUDFRONT_KEY_PAIR_ID"],
        }
        return cookies, expires_at

    def display_name(self, username: str) -> str:
        with self._lock:
            cached = self._names.get(username)
            if cached and cached[0] > monotonic():
                self._names.move_to_end(username)
                return cached[1]
        result = self._client("cognito-idp").admin_get_user(
            UserPoolId=os.environ["COGNITO_USER_POOL_ID"], Username=username,
        )
        attributes = {item["Name"]: item["Value"] for item in result["UserAttributes"]}
        name = (attributes.get("name", "").strip()
                or attributes.get("email", "").split("@", 1)[0].strip() or "Người dùng")
        with self._lock:
            self._names[username] = (monotonic() + 300, name)
            self._names.move_to_end(username)
            while len(self._names) > 256:
                self._names.popitem(last=False)
        return name

    def llm_json(self, system: str, user: str, images: list[bytes] | None = None,
                 schema: dict | None = None) -> str:
        """Gọi LLM trên Bedrock (Converse) một lần, trả chuỗi JSON. Model lấy từ `LLM_MODEL` (inference profile);
        không đặt thì coi như tắt (chạy ở máy, kiểm thử). Lỗi để người gọi xử lý: tìm kiếm vẫn trả kết quả full-text.

        Có `schema` thì bắt model trả qua một tool có đúng schema đó (tool use, `toolChoice` chỉ định tool): Bedrock
        giao object đã tách sẵn, không phải tự đọc JSON trong văn bản (ngày 25/11, 3/11 câu hỏi trợ giảng hỏng vì đọc
        JSON từ văn bản). Câu trả lời bị cắt vì hết `maxTokens` thì báo `LlmOutputError` để người gọi hỏi lại.
        """
        model = os.environ.get("LLM_MODEL")
        if not model:
            raise RuntimeError("LLM_MODEL chưa đặt")
        with self._lock:
            if "bedrock-runtime" not in self._clients:
                self._clients["bedrock-runtime"] = boto3.client(
                    "bedrock-runtime", region_name=os.getenv("AWS_REGION_NAME", "ap-south-1"),
                    # CloudFront cắt request sau 30 giây: một lần gọi, tối đa 20 giây, lỗi thì trả hits như cũ.
                    config=Config(connect_timeout=5, read_timeout=20, max_pool_connections=50,
                                  retries={"mode": "standard", "total_max_attempts": 1}),
                )
            client = self._clients["bedrock-runtime"]
        extra: dict[str, Any] = {}
        if schema:
            extra["toolConfig"] = {
                "tools": [{"toolSpec": {"name": LLM_TOOL, "description": "Gửi kết quả theo đúng cấu trúc yêu cầu.",
                                        "inputSchema": {"json": schema}}}],
                "toolChoice": {"tool": {"name": LLM_TOOL}},
            }
        result = client.converse(
            modelId=model, system=[{"text": system}],
            messages=[{"role": "user", "content": [
                *({"image": {"format": "jpeg", "source": {"bytes": image}}} for image in images or []),
                {"text": user},
            ]}],
            inferenceConfig={"temperature": 0.1, "maxTokens": LLM_MAX_TOKENS},
            **extra,
        )
        stop = result.get("stopReason")
        if stop == "max_tokens":
            raise LlmOutputError("câu trả lời bị cắt vì hết maxTokens")
        content = result["output"]["message"]["content"]
        if schema:
            for part in content:
                tool = part.get("toolUse")
                if tool and tool.get("name") == LLM_TOOL and isinstance(tool.get("input"), dict):
                    return json.dumps(tool["input"], ensure_ascii=False)
            raise LlmOutputError(f"model không gọi tool (stopReason={stop})")
        return "".join(part.get("text", "") for part in content)


    # --- Bucket tài liệu (S3: Modules, bài nộp). Không phải bucket ghi hình (Kiến trúc 5.3). ---

    def _materials(self) -> tuple[Any, str]:
        with self._lock:
            if "s3-materials" not in self._clients:
                region = os.getenv("AWS_REGION_NAME", "ap-south-1")
                # Endpoint theo region và SigV4 để URL ký sẵn dùng được ngay với bucket mới (không bị 307).
                self._clients["s3-materials"] = boto3.client(
                    "s3", region_name=region, endpoint_url=f"https://s3.{region}.amazonaws.com",
                    config=Config(signature_version="s3v4", s3={"addressing_style": "virtual"},
                                  connect_timeout=5, read_timeout=10),
                )
            return self._clients["s3-materials"], os.environ["MATERIALS_BUCKET"]

    def presign_upload(self, key: str, content_type: str, size: int, ttl: int = 900) -> str:
        """URL PUT có ký cả Content-Type và Content-Length: S3 từ chối file khác kích thước đã khai."""
        client, bucket = self._materials()
        return client.generate_presigned_url(
            "put_object", ExpiresIn=ttl,
            Params={"Bucket": bucket, "Key": key, "ContentType": content_type, "ContentLength": size},
        )

    def presign_download(self, key: str, file_name: str, inline: bool, ttl: int = 900) -> str:
        client, bucket = self._materials()
        quoted = file_name.replace("\\", "_").replace('"', "_")
        disposition = f"{'inline' if inline else 'attachment'}; filename*=UTF-8''{quote(quoted)}"
        return client.generate_presigned_url(
            "get_object", ExpiresIn=ttl,
            Params={"Bucket": bucket, "Key": key, "ResponseContentDisposition": disposition},
        )

    def material_size(self, key: str) -> int | None:
        """Kích thước object, None nếu chưa có (chưa tải lên xong hoặc key sai)."""
        client, bucket = self._materials()
        try:
            return client.head_object(Bucket=bucket, Key=key)["ContentLength"]
        except client.exceptions.ClientError as exc:
            if exc.response["Error"]["Code"] in ("404", "NoSuchKey", "NotFound"):
                return None
            raise

    def delete_material(self, key: str) -> None:
        client, bucket = self._materials()
        client.delete_object(Bucket=bucket, Key=key)


_gateway = AwsGateway()


def get_aws() -> AwsGateway:
    return _gateway


Aws = Annotated[AwsGateway, Depends(get_aws)]
