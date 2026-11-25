from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy import (BigInteger, Boolean, CheckConstraint, Computed, DateTime, ForeignKey, Index, Text,
                        UniqueConstraint, text)
from sqlalchemy.dialects.postgresql import TSVECTOR
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def utcnow() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    pass


class ClassRow(Base):
    __tablename__ = "classes"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    name: Mapped[str] = mapped_column(Text)
    join_code: Mapped[str] = mapped_column(Text, unique=True)
    created_by_sub: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Enrollment(Base):
    __tablename__ = "enrollments"
    __table_args__ = (CheckConstraint("role IN ('teacher', 'student')", name="ck_enrollments_role"),)

    class_id: Mapped[UUID] = mapped_column(ForeignKey("classes.id", ondelete="CASCADE"), primary_key=True)
    user_sub: Mapped[str] = mapped_column(Text, primary_key=True)
    role: Mapped[str] = mapped_column(Text)
    joined_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class SessionRow(Base):
    __tablename__ = "sessions"
    __table_args__ = (
        CheckConstraint("session_status IN ('SCHEDULED', 'LIVE', 'ENDED')", name="ck_sessions_session_status"),
        CheckConstraint("recording_status IN ('NONE', 'RECORDING', 'RECORDED', 'RECORDING_FAILED')",
                        name="ck_sessions_recording_status"),
        CheckConstraint("processing_status IN ('NOT_STARTED', 'PROCESSING', 'READY', 'FAILED')",
                        name="ck_sessions_processing_status"),
        Index("ix_sessions_class_id_scheduled_at", "class_id", "scheduled_at"),
        Index("ix_sessions_channel_arn", "channel_arn", unique=True),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    class_id: Mapped[UUID] = mapped_column(ForeignKey("classes.id"))
    title: Mapped[str] = mapped_column(Text)
    scheduled_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    session_status: Mapped[str] = mapped_column(Text, default="SCHEDULED", server_default="SCHEDULED")
    recording_status: Mapped[str] = mapped_column(Text, default="NONE", server_default="NONE")
    processing_status: Mapped[str] = mapped_column(Text, default="NOT_STARTED", server_default="NOT_STARTED")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
    channel_arn: Mapped[str | None] = mapped_column(Text)
    chat_room_arn: Mapped[str | None] = mapped_column(Text)
    recording_prefix: Mapped[str | None] = mapped_column(Text)
    execution_arn: Mapped[str | None] = mapped_column(Text)
    failed_step: Mapped[str | None] = mapped_column(Text)
    failure_reason: Mapped[str | None] = mapped_column(Text)
    stream_online: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    stream_state_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    live_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    recording_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    recorded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    processing_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ready_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    failed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # S2.09: reconciler đã xóa kênh IVS và phòng chat của buổi (sau RECORDED); channel_arn vẫn giữ cho xem lại.
    ivs_cleaned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # S3.07: giáo viên xóa buổi đã có bản ghi thì chỉ ẩn (bản ghi gốc giữ nguyên, FR-08); mọi truy vấn cho người dùng
    # bỏ qua buổi có deleted_at.
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    summary: Mapped[str | None] = mapped_column(Text)
    duration_s: Mapped[float | None]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    chapters: Mapped[list[ChapterRow]] = relationship(
        order_by="ChapterRow.ord", cascade="all, delete-orphan", passive_deletes=True,
    )
    chunks: Mapped[list[TranscriptChunkRow]] = relationship(
        order_by="TranscriptChunkRow.no", cascade="all, delete-orphan", passive_deletes=True,
    )


class RecordingRow(Base):
    """Một mảnh ghi hình IVS (một thư mục ivs/v1/...); một buổi có thể có nhiều mảnh."""

    __tablename__ = "session_recordings"
    __table_args__ = (CheckConstraint("status IN ('RECORDING', 'ENDED', 'FAILED')",
                                      name="ck_session_recordings_status"),)

    session_id: Mapped[UUID] = mapped_column(ForeignKey("sessions.id", ondelete="CASCADE"), primary_key=True)
    prefix: Mapped[str] = mapped_column(Text, primary_key=True)
    status: Mapped[str] = mapped_column(Text)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ChapterRow(Base):
    __tablename__ = "chapters"

    session_id: Mapped[UUID] = mapped_column(ForeignKey("sessions.id", ondelete="CASCADE"), primary_key=True)
    ord: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(Text)
    start_s: Mapped[float]


class TranscriptChunkRow(Base):
    __tablename__ = "transcript_chunks"
    __table_args__ = (Index("ix_transcript_chunks_tsv", "tsv", postgresql_using="gin"),)

    session_id: Mapped[UUID] = mapped_column(ForeignKey("sessions.id", ondelete="CASCADE"), primary_key=True)
    no: Mapped[int] = mapped_column(primary_key=True)
    start_s: Mapped[float]
    end_s: Mapped[float]
    text: Mapped[str] = mapped_column(Text)
    tsv: Mapped[str] = mapped_column(
        TSVECTOR, Computed("to_tsvector('simple', public.f_unaccent(text))", persisted=True),
    )


class ModuleRow(Base):
    """Mục học phần kiểu Canvas (S3): giáo viên đặt tên và sắp thứ tự."""
    __tablename__ = "modules"
    __table_args__ = (Index("ix_modules_class_id_position", "class_id", "position"),)

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    class_id: Mapped[UUID] = mapped_column(ForeignKey("classes.id", ondelete="CASCADE"))
    title: Mapped[str] = mapped_column(Text)
    position: Mapped[int]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    items: Mapped[list[ModuleItemRow]] = relationship(
        order_by="ModuleItemRow.position", cascade="all, delete-orphan", passive_deletes=True)


class ModuleItemRow(Base):
    __tablename__ = "module_items"
    __table_args__ = (CheckConstraint("kind IN ('text', 'file', 'link', 'session', 'assignment')",
                                      name="ck_module_items_kind"),
                      Index("ix_module_items_module_id_position", "module_id", "position"))

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    module_id: Mapped[UUID] = mapped_column(ForeignKey("modules.id", ondelete="CASCADE"))
    position: Mapped[int]
    kind: Mapped[str] = mapped_column(Text)
    title: Mapped[str] = mapped_column(Text)
    body: Mapped[str | None] = mapped_column(Text)
    url: Mapped[str | None] = mapped_column(Text)
    file_key: Mapped[str | None] = mapped_column(Text)
    file_name: Mapped[str | None] = mapped_column(Text)
    file_size: Mapped[int | None] = mapped_column(BigInteger)
    session_id: Mapped[UUID | None] = mapped_column(ForeignKey("sessions.id", ondelete="SET NULL"))
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    points: Mapped[float | None]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    session: Mapped[SessionRow | None] = relationship()


class SubmissionRow(Base):
    """Bài nộp của học sinh cho một dòng bài tập; nộp lại thì ghi đè (mỗi học sinh một bài)."""
    __tablename__ = "submissions"
    __table_args__ = (UniqueConstraint("item_id", "student_sub", name="uq_submissions_item_student"),)

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    item_id: Mapped[UUID] = mapped_column(ForeignKey("module_items.id", ondelete="CASCADE"))
    student_sub: Mapped[str] = mapped_column(Text)
    student_name: Mapped[str] = mapped_column(Text)
    text: Mapped[str | None] = mapped_column(Text)
    file_key: Mapped[str | None] = mapped_column(Text)
    file_name: Mapped[str | None] = mapped_column(Text)
    file_size: Mapped[int | None] = mapped_column(BigInteger)
    submitted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    grade: Mapped[float | None]
    feedback: Mapped[str | None] = mapped_column(Text)
    graded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
