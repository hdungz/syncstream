"""Cấu hình chung cho mọi stack. Đổi ở đây hoặc qua biến môi trường (vd. stage disposable cho NFR-17),
không rải hằng số trong từng stack.
"""

from dataclasses import dataclass
import os


def _int_env(name: str, default: int) -> int:
    raw = os.environ.get(name)
    return int(raw) if raw is not None and raw.strip() != "" else default


@dataclass(frozen=True)
class Config:
    account: str = os.environ.get("SYNCSTREAM_ACCOUNT", "505464394550")
    region: str = os.environ.get("SYNCSTREAM_REGION", "ap-south-1")
    project: str = "syncstream"
    # Tiền tố tên stack và tài nguyên. Môi trường khác (vd. test cho E1, disposable cho S3.09) thì đổi stage.
    stage: str = os.environ.get("SYNCSTREAM_STAGE", "dev")

    # Cấu hình LLM dùng chung cho Lambda summarize (và ask ở giai đoạn 3).
    # Gọi qua TrollLLM (API kiểu OpenAI), model gemini-3-8-flash (đổi từ gpt-6-luna ngày 13/11/2026).
    llm_provider: str = os.environ.get("SYNCSTREAM_LLM_PROVIDER", "openai")
    llm_base_url: str = os.environ.get("SYNCSTREAM_LLM_BASE_URL", "https://chat.trollllm.xyz/v1")
    llm_model: str = os.environ.get("SYNCSTREAM_LLM_MODEL", "gemini-3-8-flash")
    # Reserved concurrency cho Lambda summarize (Kiến trúc mục 3 & 6: 3).
    # Nếu tài khoản chưa được AWS nâng quota Lambda concurrency >= 103, đặt SYNCSTREAM_SUMMARIZE_CONCURRENCY=0.
    summarize_reserved_concurrency: int = _int_env("SYNCSTREAM_SUMMARIZE_CONCURRENCY", 3)

    # Email nhận cảnh báo SNS (tùy chọn).
    alert_email: str = os.environ.get("SYNCSTREAM_ALERT_EMAIL", "")
    # Repo GitHub cho OIDC deploy role (S2.11, Kiến trúc 5.3).
    github_repo: str = os.environ.get("SYNCSTREAM_GITHUB_REPO", "hdungz/syncstream")

    @property
    def prefix(self) -> str:
        return f"SyncStream-{self.stage}"

    @property
    def name_prefix(self) -> str:
        return f"{self.project}-{self.stage}"


CONFIG = Config()
