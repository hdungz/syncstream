"""Lớp gọi model dùng chung cho `summarize` và `ask` (S2.03, Kiến trúc quyết định 5).

Đổi nhà cung cấp bằng cấu hình, không sửa code:
  LLM_PROVIDER    "openai" (API kiểu OpenAI: TrollLLM, DeepSeek…) hoặc "bedrock" (khi AWS gỡ quota)
  LLM_MODEL       tên model, hoặc model ID / inference profile của Bedrock
  LLM_BASE_URL    với "openai": ví dụ https://chat.trollllm.xyz/v1
  LLM_SECRET_ARN  với "openai": secret chứa API key, dạng {"api_key": "..."} hoặc chuỗi trơn

Lỗi được đổi thành các loại mà state machine retry theo tên (Kiến trúc mục 3):
  LlmRateLimited   bị giới hạn tốc độ (HTTP 429, Bedrock ThrottlingException)
  LlmUnavailable   lỗi mạng, hết giờ, 5xx
  LlmAuthError     key sai hoặc hết quyền: không retry, execution FAILED ngay để người vận hành sửa key
  LlmBadRequest    4xx khác (model, tham số hay nội dung bị từ chối): không retry, giữ nội dung lỗi để sửa
"""

import json
import os
import time
import urllib.error
import urllib.request
from functools import cache

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

HTTP_TIMEOUT_S = 240


class LlmRateLimited(Exception):
    pass


class LlmUnavailable(Exception):
    pass


class LlmAuthError(Exception):
    pass


class LlmBadRequest(Exception):
    pass


@cache
def _api_key():
    raw = boto3.client("secretsmanager").get_secret_value(SecretId=os.environ["LLM_SECRET_ARN"])["SecretString"]
    try:
        value = json.loads(raw)
    except ValueError:
        return raw.strip()
    return value["api_key"] if isinstance(value, dict) else str(value)


def _openai(system, user, model):
    body = {"model": model, "temperature": 0.2, "response_format": {"type": "json_object"},
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
    request = urllib.request.Request(
        os.environ["LLM_BASE_URL"].rstrip("/") + "/chat/completions", json.dumps(body).encode(),
        {"Authorization": "Bearer " + _api_key(), "Content-Type": "application/json",
         "User-Agent": "syncstream-pipeline"})
    try:
        with urllib.request.urlopen(request, timeout=HTTP_TIMEOUT_S) as response:
            data = json.load(response)
    except urllib.error.HTTPError as e:
        detail = e.read()[:300].decode(errors="replace")
        if e.code == 429:
            raise LlmRateLimited(detail) from e
        if e.code in (401, 403):
            raise LlmAuthError(f"HTTP {e.code}: {detail}") from e
        if e.code >= 500 or e.code == 408:
            raise LlmUnavailable(f"HTTP {e.code}: {detail}") from e
        raise LlmBadRequest(f"HTTP {e.code}: {detail}") from e
    except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
        raise LlmUnavailable(str(e)) from e
    try:
        text = data["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as e:
        raise LlmUnavailable(f"Phản hồi thiếu choices: {str(data)[:300]}") from e
    return text, data.get("usage") or {}


@cache
def _bedrock():
    return boto3.client("bedrock-runtime", config=Config(read_timeout=HTTP_TIMEOUT_S,
                                                         retries={"mode": "standard", "total_max_attempts": 2}))


def _bedrock_converse(system, user, model):
    try:
        data = _bedrock().converse(
            modelId=model, system=[{"text": system}],
            messages=[{"role": "user", "content": [{"text": user}]}],
            inferenceConfig={"temperature": 0.2, "maxTokens": 4096})
    except ClientError as e:
        code = e.response["Error"]["Code"]
        if code in ("ThrottlingException", "ServiceQuotaExceededException"):
            raise LlmRateLimited(code) from e
        if code in ("AccessDeniedException", "UnrecognizedClientException"):
            raise LlmAuthError(code) from e
        if code in ("ServiceUnavailableException", "ModelNotReadyException", "InternalServerException",
                    "ModelTimeoutException"):
            raise LlmUnavailable(code) from e
        raise
    except BotoCoreError as e:
        raise LlmUnavailable(str(e)) from e
    text = "".join(part.get("text", "") for part in data["output"]["message"]["content"])
    return text, data.get("usage") or {}


def complete_json(system, user):
    """Gọi model một lần, trả (chuỗi trả lời, thông tin đo đạc). Không tự retry: việc đó của Step Functions."""
    provider = os.environ.get("LLM_PROVIDER", "openai")
    model = os.environ["LLM_MODEL"]
    started = time.monotonic()
    if provider == "openai":
        text, usage = _openai(system, user, model)
    elif provider == "bedrock":
        text, usage = _bedrock_converse(system, user, model)
    else:
        raise ValueError(f"LLM_PROVIDER không hỗ trợ: {provider}")
    return text, {"provider": provider, "model": model, "latency_s": round(time.monotonic() - started, 2),
                  "usage": usage}


def parse_json_object(text):
    """Lấy object JSON từ câu trả lời; model đôi khi bọc trong ```json … ```."""
    text = text.strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[1] if "\n" in text else ""
        text = text.rsplit("```", 1)[0]
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end < start:
        raise ValueError("không có object JSON")
    return json.loads(text[start:end + 1])
