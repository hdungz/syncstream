"""Kho dữ liệu trong bộ nhớ cho giai đoạn khung, có sẵn dữ liệu mẫu để Frontend dựng giao diện.

TODO(S1.06): thay bằng RDS PostgreSQL (schema theo SRS 6.1, tsvector cho bản ghi lời).
"""

import secrets
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from .auth import DEMO_STUDENT, DEMO_TEACHER
from .models import (
    Chapter,
    ProcessingStatus,
    RecordingStatus,
    Role,
    SessionStatus,
    TranscriptChunk,
)


@dataclass
class ClassRow:
    id: UUID
    name: str
    join_code: str
    created_at: datetime
    members: dict[UUID, Role] = field(default_factory=dict)


@dataclass
class SessionRow:
    id: UUID
    class_id: UUID
    title: str
    scheduled_at: datetime
    session_status: SessionStatus = SessionStatus.SCHEDULED
    recording_status: RecordingStatus = RecordingStatus.NONE
    processing_status: ProcessingStatus = ProcessingStatus.NOT_STARTED
    updated_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    summary: str | None = None
    chapters: list[Chapter] = field(default_factory=list)
    chunks: list[TranscriptChunk] = field(default_factory=list)
    failed_step: str | None = None

    @property
    def duration_s(self) -> float | None:
        return self.chunks[-1].end_s if self.chunks else None


classes: dict[UUID, ClassRow] = {}
sessions: dict[UUID, SessionRow] = {}


def new_join_code() -> str:
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    return "".join(secrets.choice(alphabet) for _ in range(6))


def seed() -> None:
    classes.clear()
    sessions.clear()
    now = datetime.now(UTC)
    c = ClassRow(uuid4(), "Điện toán đám mây - Nhóm 1", "K7Q2XM", now - timedelta(days=30),
                 {DEMO_TEACHER: Role.TEACHER, DEMO_STUDENT: Role.STUDENT})
    classes[c.id] = c

    lines = [
        "Hôm nay chúng ta học về Auto Scaling, tự động tăng giảm số máy theo tải.",
        "Thành phần thứ nhất là launch template, mô tả máy sẽ được tạo ra.",
        "Auto Scaling group quy định số máy tối thiểu, mong muốn và tối đa.",
        "Scaling policy quyết định khi nào tăng hoặc giảm số máy.",
        "Target tracking giữ một chỉ số như CPU ở mức mục tiêu, ví dụ 60 phần trăm.",
        "Step scaling tăng theo từng bậc tùy mức vượt ngưỡng của alarm.",
        "CloudWatch alarm là tín hiệu để Auto Scaling biết khi nào cần thay đổi.",
        "Bài tập về nhà: tạo một ASG với target tracking CPU 50 phần trăm.",
    ]
    ready = SessionRow(
        uuid4(), c.id, "Tuần 9: Auto Scaling", now - timedelta(days=2),
        SessionStatus.ENDED, RecordingStatus.RECORDED, ProcessingStatus.READY, now - timedelta(days=2),
        summary="Buổi học giới thiệu Auto Scaling gồm launch template, Auto Scaling group và scaling policy; "
                "so sánh target tracking với step scaling và vai trò của CloudWatch alarm.",
        chapters=[Chapter(title="Thành phần của Auto Scaling", start_s=0.0),
                  Chapter(title="Các loại scaling policy", start_s=90.0),
                  Chapter(title="CloudWatch và bài tập", start_s=180.0)],
        chunks=[TranscriptChunk(no=i, start_s=i * 30.0, end_s=i * 30.0 + 29.5, text=t) for i, t in enumerate(lines)],
    )
    processing = SessionRow(
        uuid4(), c.id, "Tuần 10: Giám sát với CloudWatch", now - timedelta(hours=1),
        SessionStatus.ENDED, RecordingStatus.RECORDED, ProcessingStatus.PROCESSING, now - timedelta(minutes=2),
    )
    upcoming = SessionRow(uuid4(), c.id, "Tuần 11: Kiến trúc serverless", now + timedelta(days=5))
    for s in (ready, processing, upcoming):
        sessions[s.id] = s


seed()
