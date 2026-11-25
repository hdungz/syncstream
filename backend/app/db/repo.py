import json
import secrets
from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from ..models import Role, SearchHit, SessionCreate
from .models import ClassRow, Enrollment, SessionRow


def class_for(db: Session, class_id: UUID, user_sub: str) -> tuple[ClassRow, Role] | None:
    row = db.execute(
        select(ClassRow, Enrollment.role).join(Enrollment).where(
            ClassRow.id == class_id, Enrollment.user_sub == user_sub,
        ),
    ).first()
    return (row[0], Role(row[1])) if row else None


def session_for(db: Session, session_id: UUID, user_sub: str) -> tuple[SessionRow, Role] | None:
    row = db.execute(
        select(SessionRow, Enrollment.role).join(Enrollment, Enrollment.class_id == SessionRow.class_id)
        .where(SessionRow.id == session_id, Enrollment.user_sub == user_sub, SessionRow.deleted_at.is_(None)),
    ).first()
    return (row[0], Role(row[1])) if row else None


def create_class(db: Session, name: str, user_sub: str) -> ClassRow:
    while True:
        code = "".join(secrets.choice("ABCDEFGHJKLMNPQRSTUVWXYZ23456789") for _ in range(6))
        # ON CONFLICT xử lý cả trường hợp hai yêu cầu sinh trùng mã cùng lúc.
        class_id = db.scalar(insert(ClassRow).values(name=name, join_code=code, created_by_sub=user_sub)
                             .on_conflict_do_nothing(index_elements=[ClassRow.join_code]).returning(ClassRow.id))
        if class_id is not None:
            break
    db.add(Enrollment(class_id=class_id, user_sub=user_sub, role=Role.TEACHER))
    db.commit()
    return db.get_one(ClassRow, class_id)


def join_class(db: Session, code: str, user_sub: str) -> tuple[ClassRow, Role] | None:
    row = db.scalar(select(ClassRow).where(ClassRow.join_code == code.upper()))
    if row is None:
        return None
    db.execute(insert(Enrollment).values(class_id=row.id, user_sub=user_sub, role=Role.STUDENT)
               .on_conflict_do_nothing(index_elements=[Enrollment.class_id, Enrollment.user_sub]))
    db.commit()
    enrollment = db.get_one(Enrollment, (row.id, user_sub))
    return row, Role(enrollment.role)


def my_classes(db: Session, user_sub: str) -> list[tuple[ClassRow, Role]]:
    rows = db.execute(select(ClassRow, Enrollment.role).join(Enrollment)
                      .where(Enrollment.user_sub == user_sub).order_by(ClassRow.created_at, ClassRow.id))
    return [(row, Role(role)) for row, role in rows]


def list_sessions(db: Session, class_id: UUID) -> Sequence[SessionRow]:
    return db.scalars(select(SessionRow).where(SessionRow.class_id == class_id, SessionRow.deleted_at.is_(None))
                      .order_by(SessionRow.scheduled_at, SessionRow.id)).all()


def delete_session(db: Session, session_id: UUID) -> bool:
    """Xóa hẳn buổi chưa từng ghi hình (kèm nội dung Modules trỏ tới nó). Có điều kiện: buổi vừa bắt đầu phát trong lúc
    API xóa kênh thì không xóa, trả False để router báo 409."""
    # Khóa ngoại module_items.session_id là ON DELETE SET NULL: xóa trước các mục "buổi học" trỏ tới buổi này,
    # nếu không xóa được buổi thì rollback cả hai.
    db.execute(text("DELETE FROM module_items WHERE kind = 'session' AND session_id = :id"), {"id": session_id})
    deleted = db.execute(text("""
        DELETE FROM sessions WHERE id = :id AND recording_status = 'NONE' AND session_status <> 'LIVE'
    """), {"id": session_id}).rowcount
    if not deleted:
        db.rollback()
        return False
    db.commit()
    return True


def hide_session(db: Session, session_id: UUID) -> None:
    db.execute(text("UPDATE sessions SET deleted_at = now() WHERE id = :id AND deleted_at IS NULL"),
               {"id": session_id})
    db.commit()


def create_session(db: Session, class_id: UUID, body: SessionCreate) -> SessionRow:
    row = SessionRow(class_id=class_id, title=body.title, scheduled_at=body.scheduled_at)
    db.add(row)
    # The caller commits after provisioning IVS resources; rollback removes this row on failure.
    db.flush()
    return row


# Bản giống hệt pipeline/lambdas/dispatcher/handler.py (FINALIZE_RECORDING_SQL); sửa một bên thì sửa cả hai.
# Chốt ghi hình khi buổi đã ENDED và không còn mảnh nào đang ghi.
FINALIZE_RECORDING_SQL = """
UPDATE sessions s SET
    recording_status = CASE WHEN r.ok > 0 THEN 'RECORDED' ELSE 'RECORDING_FAILED' END,
    recording_prefix = r.first_prefix,
    recorded_at = CASE WHEN r.ok > 0 THEN r.last_end END,
    updated_at = now()
FROM (
    SELECT count(*) FILTER (WHERE status = 'ENDED') AS ok,
           count(*) FILTER (WHERE status = 'RECORDING') AS open,
           count(*) AS total,
           (array_agg(prefix ORDER BY started_at NULLS LAST, ended_at, prefix)
                FILTER (WHERE status = 'ENDED'))[1] AS first_prefix,
           max(ended_at) AS last_end
    FROM session_recordings WHERE session_id = :id
) r
WHERE s.id = :id AND s.session_status = 'ENDED'
  AND s.recording_status IN ('NONE', 'RECORDING')
  AND r.total > 0 AND r.open = 0
RETURNING s.recording_status
"""


def end_session(db: Session, session_id: UUID) -> bool:
    """Giáo viên kết thúc buổi. Trả False nếu buổi đã ENDED từ trước (gọi lại không đổi gì)."""
    ended = db.execute(text("""
        UPDATE sessions SET session_status = 'ENDED', ended_at = now(), stream_online = false,
                            updated_at = now()
        WHERE id = :id AND session_status IN ('SCHEDULED', 'LIVE') RETURNING id
    """), {"id": session_id}).first() is not None
    if ended:
        # Mảnh cuối có thể đã đóng trước khi bấm kết thúc; khi đó chốt luôn, không chờ sự kiện IVS.
        # Router khởi động pipeline sau commit (pipeline_input + mark_processing).
        db.execute(text(FINALIZE_RECORDING_SQL), {"id": session_id})
    db.commit()
    return ended


def pipeline_input(db: Session, session_id: UUID) -> str | None:
    """Input execution nếu buổi RECORDED mà chưa xử lý, ngược lại None.

    Phải giống hệt `pipeline_input` trong pipeline/lambdas/dispatcher/handler.py (cùng thứ tự mảnh,
    cùng cách mã hóa JSON) để StartExecution lặp lại không báo ExecutionAlreadyExists.
    """
    row = db.execute(text("SELECT recording_status, processing_status FROM sessions WHERE id = :id"),
                     {"id": session_id}).first()
    if not row or row.recording_status != "RECORDED" or row.processing_status != "NOT_STARTED":
        return None
    prefixes = list(db.execute(text("""
        SELECT prefix FROM session_recordings WHERE session_id = :id AND status = 'ENDED'
        ORDER BY started_at NULLS LAST, ended_at, prefix"""), {"id": session_id}).scalars())
    if not prefixes:
        return None
    return json.dumps({"session_id": str(session_id), "recording_prefix": prefixes[0],
                       "recording_prefixes": prefixes, "language": "vi-VN"},
                      sort_keys=True, separators=(",", ":"))


def recording_prefixes(db: Session, session_id: UUID) -> list[str]:
    """Thư mục các mảnh ghi hình tốt của buổi, cùng thứ tự với `pipeline_input` (thứ tự âm thanh được nối)."""
    return list(db.execute(text("""
        SELECT prefix FROM session_recordings WHERE session_id = :id AND status = 'ENDED'
        ORDER BY started_at NULLS LAST, ended_at, prefix"""), {"id": session_id}).scalars())


def mark_processing(db: Session, session_id: UUID, execution_arn: str) -> None:
    db.execute(text("""
        UPDATE sessions SET processing_status = 'PROCESSING', execution_arn = :arn,
               processing_started_at = coalesce(processing_started_at, now()), updated_at = now()
        WHERE id = :id AND processing_status = 'NOT_STARTED'"""), {"id": session_id, "arn": execution_arn})
    db.commit()


def search(db: Session, class_id: UUID, q: str) -> list[SearchHit]:
    # Xếp hạng: đoạn chứa nguyên cụm từ như gõ (kể cả dấu) trước, rồi đoạn có các từ đứng liền nhau theo thứ tự
    # (bỏ dấu), rồi mới tới đoạn chỉ có đủ các từ rải rác (ts_rank_cd ưu tiên các từ đứng gần nhau).
    rows = db.execute(text("""
        SELECT s.id AS session_id, s.title AS session_title, c.no AS chunk_no, c.start_s,
               ts_headline('public.vi_unaccent', c.text, query,
                   'StartSel=<b>,StopSel=</b>,MaxWords=30,MinWords=10') AS snippet,
               ts_rank_cd(c.tsv, query) AS rank
        FROM transcript_chunks c
        JOIN sessions s ON s.id = c.session_id
        CROSS JOIN websearch_to_tsquery('simple', public.f_unaccent(:q)) AS query
        CROSS JOIN phraseto_tsquery('simple', public.f_unaccent(:q)) AS phrase
        WHERE s.class_id = :class_id AND s.deleted_at IS NULL AND c.tsv @@ query
        ORDER BY strpos(lower(c.text), lower(btrim(:q))) > 0 DESC,
                 c.tsv @@ phrase DESC,
                 rank DESC, s.scheduled_at, s.id, c.no
        LIMIT 20
    """), {"class_id": class_id, "q": q}).mappings()
    return [SearchHit(**row) for row in rows]


def search_candidates(db: Session, class_id: UUID, q: str, top: int = 12) -> list[dict]:
    """Ứng viên cho LLM chọn khoảng thời gian (FR-13): `top` đoạn khớp tốt nhất, chỉ cần có MỘT từ của câu tìm
    (để không bỏ sót đoạn nói về chủ đề mà dùng chữ khác), kèm đoạn liền trước và liền sau làm ngữ cảnh.
    Trả các đoạn theo buổi rồi theo số thứ tự, mỗi đoạn có `hit` = có khớp từ khóa hay chỉ là ngữ cảnh."""
    rows = db.execute(text("""
        WITH query AS (
            SELECT to_tsquery('simple', string_agg(quote_literal(lexeme), ' | ')) AS any_word,
                   phraseto_tsquery('simple', public.f_unaccent(:q)) AS phrase
            FROM unnest(tsvector_to_array(to_tsvector('simple', public.f_unaccent(:q)))) AS lexeme
        ), best AS (
            SELECT c.session_id, c.no
            FROM transcript_chunks c
            JOIN sessions s ON s.id = c.session_id
            CROSS JOIN query
            WHERE s.class_id = :class_id AND s.deleted_at IS NULL AND c.tsv @@ query.any_word
            ORDER BY strpos(lower(c.text), lower(btrim(:q))) > 0 DESC,
                     c.tsv @@ query.phrase DESC,
                     ts_rank_cd(c.tsv, query.any_word) DESC, c.session_id, c.no
            LIMIT :top
        )
        SELECT DISTINCT c.session_id, s.title AS session_title, s.scheduled_at, c.no, c.start_s, c.end_s, c.text,
               EXISTS (SELECT 1 FROM best b2 WHERE b2.session_id = c.session_id AND b2.no = c.no) AS hit
        FROM best b
        JOIN transcript_chunks c ON c.session_id = b.session_id AND c.no BETWEEN b.no - 1 AND b.no + 1
        JOIN sessions s ON s.id = c.session_id
        ORDER BY s.scheduled_at, c.session_id, c.no
    """), {"class_id": class_id, "q": q, "top": top}).mappings()
    return [dict(row) for row in rows]


def ask_candidates(db: Session, session_id: UUID, words: list[str], top: int = 5) -> list[int]:
    """FR-15: tối đa `top` đoạn của MỘT buổi khớp ít nhất một từ (đã bỏ từ dừng), xếp theo ts_rank_cd."""
    if not words:
        return []
    rows = db.execute(text("""
        WITH query AS (
            SELECT to_tsquery('simple', string_agg(quote_literal(lexeme), ' | ')) AS any_word
            FROM unnest(tsvector_to_array(to_tsvector('simple', public.f_unaccent(:q)))) AS lexeme
        )
        SELECT c.no
        FROM transcript_chunks c CROSS JOIN query
        WHERE c.session_id = :sid AND c.tsv @@ query.any_word
        ORDER BY ts_rank_cd(c.tsv, query.any_word) DESC, c.no
        LIMIT :top
    """), {"sid": session_id, "q": " ".join(words), "top": top})
    return [row[0] for row in rows]
