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
        .where(SessionRow.id == session_id, Enrollment.user_sub == user_sub),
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
    return db.scalars(select(SessionRow).where(SessionRow.class_id == class_id)
                      .order_by(SessionRow.scheduled_at, SessionRow.id)).all()


def create_session(db: Session, class_id: UUID, body: SessionCreate) -> SessionRow:
    row = SessionRow(class_id=class_id, title=body.title, scheduled_at=body.scheduled_at)
    db.add(row)
    # The caller commits after provisioning IVS resources; rollback removes this row on failure.
    db.flush()
    return row


def search(db: Session, class_id: UUID, q: str) -> list[SearchHit]:
    rows = db.execute(text("""
        SELECT s.id AS session_id, s.title AS session_title, c.no AS chunk_no, c.start_s,
               ts_headline('simple', c.text, query,
                   'StartSel=<b>,StopSel=</b>,MaxWords=30,MinWords=10') AS snippet,
               ts_rank(c.tsv, query) AS rank
        FROM transcript_chunks c
        JOIN sessions s ON s.id = c.session_id
        CROSS JOIN websearch_to_tsquery('simple', public.f_unaccent(:q)) AS query
        WHERE s.class_id = :class_id AND c.tsv @@ query
        ORDER BY rank DESC, s.scheduled_at, s.id, c.no
        LIMIT 20
    """), {"class_id": class_id, "q": q}).mappings()
    return [SearchHit(**row) for row in rows]
