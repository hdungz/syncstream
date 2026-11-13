"""Dữ liệu mẫu tùy chọn cho phát triển; chạy lại không ghi đè dữ liệu đã có."""

from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from ..auth import DEMO_STUDENT, DEMO_TEACHER
from ..models import ProcessingStatus, RecordingStatus, Role, SessionStatus
from .models import ChapterRow, ClassRow, Enrollment, SessionRow, TranscriptChunkRow
from .session import get_engine

DEMO_CLASS = UUID("10000000-0000-0000-0000-000000000001")
DEMO_READY = UUID("20000000-0000-0000-0000-000000000001")
DEMO_PROCESSING = UUID("20000000-0000-0000-0000-000000000002")
DEMO_SCHEDULED = UUID("20000000-0000-0000-0000-000000000003")


def seed(db: Session) -> None:
    now = datetime.now(UTC)
    class_id = db.scalar(insert(ClassRow).values(
        id=DEMO_CLASS, name="Điện toán đám mây - Nhóm 1", join_code="K7Q2XM",
        created_by_sub=DEMO_TEACHER, created_at=now - timedelta(days=30),
    ).on_conflict_do_nothing().returning(ClassRow.id))
    if class_id is None:
        return
    db.add_all([
        Enrollment(class_id=class_id, user_sub=DEMO_TEACHER, role=Role.TEACHER),
        Enrollment(class_id=class_id, user_sub=DEMO_STUDENT, role=Role.STUDENT),
    ])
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
        id=DEMO_READY, class_id=class_id, title="Tuần 9: Auto Scaling",
        scheduled_at=now - timedelta(days=2), session_status=SessionStatus.ENDED,
        recording_status=RecordingStatus.RECORDED, processing_status=ProcessingStatus.READY,
        updated_at=now - timedelta(days=2), duration_s=239.5,
        # Kênh và bản ghi giả, đúng định dạng IVS, để /playback ký được cookie xem lại (S2.07).
        channel_arn="arn:aws:ivs:ap-south-1:000000000000:channel/demoReady0001",
        recording_prefix="ivs/v1/000000000000/demoReady0001/2026/11/9/10/0/demoRec0001/",
        summary="Buổi học giới thiệu Auto Scaling gồm launch template, Auto Scaling group và scaling policy; "
                "so sánh target tracking với step scaling và vai trò của CloudWatch alarm.",
        chapters=[
            ChapterRow(ord=0, title="Thành phần của Auto Scaling", start_s=0.0),
            ChapterRow(ord=1, title="Các loại scaling policy", start_s=90.0),
            ChapterRow(ord=2, title="CloudWatch và bài tập", start_s=180.0),
        ],
        chunks=[TranscriptChunkRow(no=i, start_s=i * 30.0, end_s=i * 30.0 + 29.5, text=t)
                for i, t in enumerate(lines)],
    )
    db.add_all([
        ready,
        SessionRow(
            id=DEMO_PROCESSING, class_id=class_id, title="Tuần 10: Giám sát với CloudWatch",
            scheduled_at=now - timedelta(hours=1), session_status=SessionStatus.ENDED,
            recording_status=RecordingStatus.RECORDED, processing_status=ProcessingStatus.PROCESSING,
            updated_at=now - timedelta(minutes=2),
        ),
        SessionRow(
            id=DEMO_SCHEDULED, class_id=class_id, title="Tuần 11: Kiến trúc serverless",
            scheduled_at=now + timedelta(days=5),
        ),
    ])
    db.flush()


if __name__ == "__main__":
    with Session(get_engine()) as db, db.begin():
        seed(db)
