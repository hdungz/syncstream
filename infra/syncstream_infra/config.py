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
    # Rule nhận sự kiện giả lập E1 (source syncstream.test, SRS 8.1). Luôn bật ở stage test; stage khác chỉ bật
    # khi đặt SYNCSTREAM_E1_TEST_EVENTS=1 lúc deploy (chạy E1 trên dev), deploy lại không có biến này thì rule bị gỡ.
    e1_test_events: bool = os.environ.get("SYNCSTREAM_E1_TEST_EVENTS") == "1"

    # Cấu hình LLM dùng chung cho Lambda summarize (và ask ở giai đoạn 3).
    # Bedrock Claude Haiku 4.5 qua inference profile global (13/11/2026, form use case Anthropic đã được duyệt).
    # Trước đó dùng Amazon Nova 2 Lite (global.amazon.nova-2-lite-v1:0); đổi lại qua SYNCSTREAM_LLM_MODEL nếu cần.
    # TrollLLM (provider "openai") gọi từ Lambda bị 400/404 dù cùng request chạy được từ máy cá nhân; vẫn giữ để dự phòng.
    llm_provider: str = os.environ.get("SYNCSTREAM_LLM_PROVIDER", "bedrock")
    llm_base_url: str = os.environ.get("SYNCSTREAM_LLM_BASE_URL", "https://chat.trollllm.xyz/v1")
    llm_model: str = os.environ.get("SYNCSTREAM_LLM_MODEL", "global.anthropic.claude-haiku-4-5-20251001-v1:0")
    # Reserved concurrency cho Lambda summarize (Kiến trúc mục 3 & 6: 3).
    # Nếu tài khoản chưa được AWS nâng quota Lambda concurrency >= 103, đặt SYNCSTREAM_SUMMARIZE_CONCURRENCY=0.
    summarize_reserved_concurrency: int = _int_env("SYNCSTREAM_SUMMARIZE_CONCURRENCY", 3)

    # Email nhận cảnh báo SNS (S2.12: execution FAILED, DLQ, reconciler, lỗi ghi hình, API 5xx). Để mặc định trong code
    # để deploy từ máy hay từ CI đều giữ subscription; người nhận phải bấm xác nhận trong thư đầu tiên của AWS.
    alert_email: str = os.environ.get("SYNCSTREAM_ALERT_EMAIL", "nguyenhuudung878@gmail.com")
    # Repo GitHub cho OIDC deploy role (S2.11, Kiến trúc 5.3).
    github_repo: str = os.environ.get("SYNCSTREAM_GITHUB_REPO", "hdungz/syncstream")
    # Repo đang bật "immutable subject" của GitHub OIDC: claim sub dùng tên kèm ID cố định
    # (repo:owner@owner_id/repo@repo_id:...), không đổi khi đổi tên repo. Xem bằng
    # `gh api repos/hdungz/syncstream/actions/oidc/customization/sub` (sub_claim_prefix).
    github_repo_immutable: str = os.environ.get(
        "SYNCSTREAM_GITHUB_REPO_IMMUTABLE", "hdungz@52479099/syncstream@1445492155")

    @property
    def prefix(self) -> str:
        return f"SyncStream-{self.stage}"

    @property
    def name_prefix(self) -> str:
        return f"{self.project}-{self.stage}"


CONFIG = Config()
