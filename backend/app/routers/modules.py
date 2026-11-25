"""Modules kiểu Canvas (S3): mục học phần, dòng nội dung, tài liệu và bài tập.

Quyền: thành viên lớp xem được; chỉ giáo viên của lớp tạo, sửa, xóa, sắp xếp và chấm. Người ngoài lớp nhận 404.
File đi thẳng giữa trình duyệt và bucket tài liệu bằng URL ký sẵn 15 phút; API chỉ cấp URL và kiểm key thuộc đúng
lớp (và đúng học sinh với bài nộp) trước khi lưu vào DB.
"""

import logging
import re
import unicodedata
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, Response, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..auth import CurrentUser, User
from ..aws import Aws, AwsGateway
from ..db.models import Enrollment, ModuleItemRow, ModuleRow, SessionRow, SubmissionRow
from ..db.session import Database
from ..deps import get_class_for, require_class_teacher
from ..models import (
    FileRef,
    FileUrlOut,
    GradeIn,
    ModuleIn,
    ModuleItemIn,
    ModuleItemOut,
    ModuleItemPatch,
    ModuleOut,
    ModulePatch,
    Role,
    SubmissionIn,
    SubmissionOut,
    UploadIn,
    UploadOut,
)

logger = logging.getLogger(__name__)
router = APIRouter(tags=["modules"])

MAX_FILE_BYTES = 50 * 1024 * 1024
URL_TTL_S = 900
ALLOWED_EXTENSIONS = {"pdf", "ppt", "pptx", "doc", "docx", "xls", "xlsx", "zip", "ipynb", "csv", "txt", "md",
                      "png", "jpg", "jpeg"}
INLINE_EXTENSIONS = {"pdf", "png", "jpg", "jpeg", "txt"}


# --- Kiểm quyền ---

def _module_for(db: Session, user: User, module_id: UUID) -> tuple[ModuleRow, Role]:
    row = db.execute(
        select(ModuleRow, Enrollment.role).join(Enrollment, Enrollment.class_id == ModuleRow.class_id)
        .where(ModuleRow.id == module_id, Enrollment.user_sub == user.id)).first()
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Không tìm thấy mục")
    return row[0], Role(row[1])


def _item_for(db: Session, user: User, item_id: UUID) -> tuple[ModuleItemRow, ModuleRow, Role]:
    row = db.execute(
        select(ModuleItemRow, ModuleRow, Enrollment.role).join(ModuleRow, ModuleRow.id == ModuleItemRow.module_id)
        .join(Enrollment, Enrollment.class_id == ModuleRow.class_id)
        .where(ModuleItemRow.id == item_id, Enrollment.user_sub == user.id)).first()
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Không tìm thấy nội dung")
    return row[0], row[1], Role(row[2])


def _assignment_for(db: Session, user: User, item_id: UUID) -> tuple[ModuleItemRow, ModuleRow, Role]:
    item, module, role = _item_for(db, user, item_id)
    if item.kind != "assignment":
        raise HTTPException(status.HTTP_409_CONFLICT, "Nội dung này không phải bài tập")
    return item, module, role


# --- Chuyển đổi ---

def _extension(name: str) -> str:
    return name.rsplit(".", 1)[-1].lower() if "." in name else ""


def _safe_name(name: str) -> str:
    """Tên file dùng trong key S3: bỏ dấu, chỉ giữ chữ, số, '.', '-', '_'."""
    ascii_name = unicodedata.normalize("NFKD", name.replace("đ", "d").replace("Đ", "D"))
    ascii_name = ascii_name.encode("ascii", "ignore").decode()
    return re.sub(r"[^A-Za-z0-9._-]+", "-", ascii_name).strip("-.")[:120] or "file"


def _submission_out(sub: SubmissionRow, item: ModuleItemRow) -> SubmissionOut:
    return SubmissionOut(
        id=sub.id, item_id=sub.item_id, student_name=sub.student_name, text=sub.text, file_name=sub.file_name,
        file_size=sub.file_size, submitted_at=sub.submitted_at,
        late=bool(item.due_at and sub.submitted_at > item.due_at),
        grade=sub.grade, feedback=sub.feedback, graded_at=sub.graded_at)


def _item_out(item: ModuleItemRow, role: Role, mine: dict[UUID, SubmissionRow],
              counts: dict[UUID, int]) -> ModuleItemOut:
    out = ModuleItemOut(
        id=item.id, module_id=item.module_id, position=item.position, kind=item.kind, title=item.title,
        body=item.body, url=item.url, file_name=item.file_name, file_size=item.file_size,
        session_id=item.session_id, session_title=item.session.title if item.session else None,
        session_scheduled_at=item.session.scheduled_at if item.session else None,
        due_at=item.due_at, points=item.points)
    if item.kind == "assignment":
        if role == Role.TEACHER:
            out.submission_count = counts.get(item.id, 0)
        elif item.id in mine:
            out.my_submission = _submission_out(mine[item.id], item)
    return out


def _modules_out(db: Session, user: User, class_id: UUID, role: Role) -> list[ModuleOut]:
    # Phiên không hết hạn sau commit (expire_on_commit=False): nạp lại để thấy thứ tự, mục vừa đổi.
    db.flush()
    db.expire_all()
    modules = sorted(db.scalars(select(ModuleRow).where(ModuleRow.class_id == class_id)).all(),
                     key=lambda row: row.position)
    item_ids = [item.id for module in modules for item in module.items if item.kind == "assignment"]
    mine: dict[UUID, SubmissionRow] = {}
    counts: dict[UUID, int] = {}
    if item_ids and role == Role.TEACHER:
        counts = dict(db.execute(select(SubmissionRow.item_id, func.count()).where(
            SubmissionRow.item_id.in_(item_ids)).group_by(SubmissionRow.item_id)).all())
    elif item_ids:
        mine = {sub.item_id: sub for sub in db.scalars(select(SubmissionRow).where(
            SubmissionRow.item_id.in_(item_ids), SubmissionRow.student_sub == user.id))}
    return [ModuleOut(id=m.id, title=m.title, position=m.position,
                      # Sắp lại theo position: collection đã nạp trước khi đổi thứ tự vẫn giữ thứ tự cũ.
                      # Nội dung trỏ tới buổi đã bị giáo viên xóa (ẩn) thì không hiện.
                      items=[_item_out(item, role, mine, counts)
                             for item in sorted(m.items, key=lambda row: row.position)
                             if not (item.session and item.session.deleted_at)]) for m in modules]


def _reorder(rows: list, moving, position: int) -> None:
    """Đặt `moving` vào vị trí `position` trong `rows` (đã sắp theo position) rồi đánh số lại 0..n-1."""
    ordered = [row for row in rows if row is not moving]
    ordered.insert(min(position, len(ordered)), moving)
    for index, row in enumerate(ordered):
        row.position = index


def _check_file(aws: AwsGateway, ref: FileRef, prefix: str) -> int:
    """Key phải nằm dưới `prefix` (đúng lớp, đúng người) và đã tải lên xong; trả kích thước thật."""
    if not ref.key.startswith(prefix) or ".." in ref.key:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "File không thuộc lớp này")
    size = aws.material_size(ref.key)
    if size is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "File chưa tải lên xong, vui lòng thử lại")
    return size


def _delete_quietly(aws: AwsGateway, keys: list[str | None]) -> None:
    for key in keys:
        if key:
            try:
                aws.delete_material(key)
            except Exception:  # noqa: BLE001 - xóa file là dọn dẹp, không làm hỏng thao tác chính
                logger.warning("Không xóa được file tài liệu %s", key)


def _download(aws: AwsGateway, key: str, name: str) -> FileUrlOut:
    url = aws.presign_download(key, name, inline=_extension(name) in INLINE_EXTENSIONS, ttl=URL_TTL_S)
    return FileUrlOut(url=url, expires_at=datetime.now(UTC) + timedelta(seconds=URL_TTL_S))


# --- Mục ---

@router.get("/classes/{class_id}/modules", summary="Các mục học phần của lớp và nội dung từng mục")
def list_modules(class_id: UUID, user: CurrentUser, db: Database) -> list[ModuleOut]:
    _, role = get_class_for(db, user, class_id)
    return _modules_out(db, user, class_id, role)


@router.post("/classes/{class_id}/modules", status_code=201, summary="Tạo mục (giáo viên)")
def create_module(class_id: UUID, body: ModuleIn, user: CurrentUser, db: Database) -> ModuleOut:
    _, role = get_class_for(db, user, class_id)
    require_class_teacher(role)
    last = db.scalar(select(func.max(ModuleRow.position)).where(ModuleRow.class_id == class_id))
    module = ModuleRow(class_id=class_id, title=body.title.strip(), position=(last + 1) if last is not None else 0)
    db.add(module)
    db.commit()
    return ModuleOut(id=module.id, title=module.title, position=module.position, items=[])


@router.patch("/modules/{module_id}", summary="Đổi tên hoặc vị trí mục (giáo viên)")
def update_module(module_id: UUID, body: ModulePatch, user: CurrentUser, db: Database) -> list[ModuleOut]:
    module, role = _module_for(db, user, module_id)
    require_class_teacher(role)
    if body.title is not None:
        module.title = body.title.strip()
    if body.position is not None:
        siblings = db.scalars(select(ModuleRow).where(ModuleRow.class_id == module.class_id)
                              .order_by(ModuleRow.position)).all()
        _reorder(list(siblings), module, body.position)
    db.commit()
    return _modules_out(db, user, module.class_id, role)


@router.delete("/modules/{module_id}", status_code=204, summary="Xóa mục và mọi nội dung trong mục (giáo viên)")
def delete_module(module_id: UUID, user: CurrentUser, db: Database, aws: Aws) -> Response:
    module, role = _module_for(db, user, module_id)
    require_class_teacher(role)
    item_ids = [item.id for item in module.items]
    keys = [item.file_key for item in module.items]
    if item_ids:
        keys += list(db.scalars(select(SubmissionRow.file_key).where(SubmissionRow.item_id.in_(item_ids))))
    db.delete(module)
    db.commit()
    _delete_quietly(aws, keys)
    return Response(status_code=204)


# --- Dòng nội dung ---

@router.post("/modules/{module_id}/items", status_code=201, summary="Thêm nội dung vào mục (giáo viên)")
def create_item(module_id: UUID, body: ModuleItemIn, user: CurrentUser, db: Database, aws: Aws) -> ModuleItemOut:
    module, role = _module_for(db, user, module_id)
    require_class_teacher(role)
    item = ModuleItemRow(module_id=module.id, kind=body.kind, title=body.title.strip(),
                         position=len(module.items))
    if body.kind == "text":
        if not (body.body or "").strip():
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Nội dung chữ không được để trống")
        item.body = body.body
    elif body.kind == "link":
        if not body.url:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Cần đường dẫn http(s)")
        item.url = body.url
    elif body.kind == "session":
        session = db.get(SessionRow, body.session_id) if body.session_id else None
        if session is None or session.class_id != module.class_id or session.deleted_at:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Buổi học không thuộc lớp này")
        item.session_id = session.id
    elif body.kind == "assignment":
        item.body, item.due_at, item.points = body.body, body.due_at, body.points
    if body.kind == "file" and body.file is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Cần chọn file")
    if body.file is not None and body.kind in ("file", "assignment"):
        item.file_size = _check_file(aws, body.file, f"materials/{module.class_id}/")
        item.file_key, item.file_name = body.file.key, body.file.name
    db.add(item)
    db.commit()
    db.refresh(item)
    return _item_out(item, role, {}, {})


@router.patch("/module-items/{item_id}", summary="Sửa, chuyển mục hoặc đổi vị trí nội dung (giáo viên)")
def update_item(item_id: UUID, body: ModuleItemPatch, user: CurrentUser, db: Database) -> list[ModuleOut]:
    item, module, role = _item_for(db, user, item_id)
    require_class_teacher(role)
    fields = body.model_fields_set
    if "title" in fields and body.title:
        item.title = body.title.strip()
    for name in ("body", "url", "due_at", "points"):
        if name in fields:
            setattr(item, name, getattr(body, name))
    if item.kind == "link" and not item.url:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Cần đường dẫn http(s)")
    target = module
    if body.module_id is not None and body.module_id != module.id:
        target, _ = _module_for(db, user, body.module_id)
        if target.class_id != module.class_id:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Mục đích không thuộc lớp này")
        # Nạp danh sách mục cũ trước khi gắn sang mục mới (autoflush sẽ đổi module_id); không gỡ khỏi
        # collection cũ để cascade delete-orphan không xóa dòng này. Commit xong collection được nạp lại.
        siblings = [row for row in module.items if row is not item]
        target.items.append(item)
        item.position = len(target.items) - 1
        for index, row in enumerate(siblings):
            row.position = index
    if body.position is not None:
        _reorder(sorted(target.items, key=lambda r: r.position), item, body.position)
    db.commit()
    return _modules_out(db, user, module.class_id, role)


@router.delete("/module-items/{item_id}", status_code=204, summary="Xóa nội dung (giáo viên)")
def delete_item(item_id: UUID, user: CurrentUser, db: Database, aws: Aws) -> Response:
    item, module, role = _item_for(db, user, item_id)
    require_class_teacher(role)
    keys = [item.file_key, *db.scalars(select(SubmissionRow.file_key).where(SubmissionRow.item_id == item.id))]
    module.items.remove(item)
    for index, row in enumerate(module.items):
        row.position = index
    db.commit()
    _delete_quietly(aws, keys)
    return Response(status_code=204)


@router.get("/module-items/{item_id}/file", summary="URL tải file của nội dung (15 phút)")
def item_file(item_id: UUID, user: CurrentUser, db: Database, aws: Aws) -> FileUrlOut:
    item, _, _ = _item_for(db, user, item_id)
    if not item.file_key:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Nội dung này không có file")
    return _download(aws, item.file_key, item.file_name or "file")


# --- Tải lên ---

@router.post("/classes/{class_id}/uploads", summary="Xin URL tải file lên bucket tài liệu (15 phút)",
             description="material: giáo viên tải tài liệu/đề bài. submission: học sinh tải bài nộp cho `item_id`. "
                         "Tối đa 50 MB; chỉ PDF, Office, ZIP, IPYNB, CSV, TXT, MD, PNG, JPG.")
def create_upload(class_id: UUID, body: UploadIn, user: CurrentUser, db: Database, aws: Aws) -> UploadOut:
    _, role = get_class_for(db, user, class_id)
    if _extension(body.file_name) not in ALLOWED_EXTENSIONS:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT,
                            "Chỉ nhận PDF, Word, PowerPoint, Excel, ZIP, IPYNB, CSV, TXT, MD, PNG, JPG")
    if body.purpose == "material":
        require_class_teacher(role)
        prefix = f"materials/{class_id}/"
    else:
        if body.item_id is None:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Thiếu bài tập cần nộp")
        item, module, _ = _assignment_for(db, user, body.item_id)
        if module.class_id != class_id:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Không tìm thấy nội dung")
        prefix = f"submissions/{class_id}/{item.id}/{user.id}/"
    key = f"{prefix}{uuid4()}/{_safe_name(body.file_name)}"
    content_type = body.content_type or "application/octet-stream"
    url = aws.presign_upload(key, content_type, body.size, ttl=URL_TTL_S)
    return UploadOut(url=url, key=key, headers={"Content-Type": content_type})


# --- Bài tập ---

@router.put("/module-items/{item_id}/submission", summary="Nộp hoặc nộp lại bài (học sinh)")
def submit(item_id: UUID, body: SubmissionIn, user: CurrentUser, db: Database, aws: Aws) -> SubmissionOut:
    item, module, role = _assignment_for(db, user, item_id)
    if role != Role.STUDENT:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Chỉ học sinh của lớp nộp bài")
    text = (body.text or "").strip() or None
    if text is None and body.file is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Bài nộp cần có chữ hoặc file")
    size = _check_file(aws, body.file, f"submissions/{module.class_id}/{item.id}/{user.id}/") if body.file else None
    sub = db.scalar(select(SubmissionRow).where(SubmissionRow.item_id == item.id,
                                                SubmissionRow.student_sub == user.id))
    old_key = None
    if sub is None:
        sub = SubmissionRow(item_id=item.id, student_sub=user.id, student_name=aws.display_name(user.username))
        db.add(sub)
    elif sub.file_key and (body.file is None or body.file.key != sub.file_key):
        old_key = sub.file_key
    sub.text = text
    sub.file_key, sub.file_name, sub.file_size = (body.file.key, body.file.name, size) if body.file else (None,) * 3
    sub.submitted_at = datetime.now(UTC)
    # Nộp lại thì điểm cũ không còn đúng với bài mới.
    sub.grade = sub.feedback = sub.graded_at = None
    db.commit()
    _delete_quietly(aws, [old_key])
    return _submission_out(sub, item)


@router.get("/module-items/{item_id}/submissions", summary="Danh sách bài nộp (giáo viên)")
def list_submissions(item_id: UUID, user: CurrentUser, db: Database) -> list[SubmissionOut]:
    item, _, role = _assignment_for(db, user, item_id)
    require_class_teacher(role)
    subs = db.scalars(select(SubmissionRow).where(SubmissionRow.item_id == item.id)
                      .order_by(SubmissionRow.student_name)).all()
    return [_submission_out(sub, item) for sub in subs]


def _submission_for(db: Session, user: User, submission_id: UUID) -> tuple[SubmissionRow, ModuleItemRow, Role]:
    sub = db.get(SubmissionRow, submission_id)
    if sub is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Không tìm thấy bài nộp")
    item, _, role = _item_for(db, user, sub.item_id)
    if role != Role.TEACHER and sub.student_sub != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Không tìm thấy bài nộp")
    return sub, item, role


@router.patch("/submissions/{submission_id}", summary="Chấm điểm và nhận xét (giáo viên)")
def grade(submission_id: UUID, body: GradeIn, user: CurrentUser, db: Database) -> SubmissionOut:
    sub, item, role = _submission_for(db, user, submission_id)
    require_class_teacher(role)
    if body.grade is not None and item.points is not None and body.grade > item.points:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"Điểm tối đa là {item.points:g}")
    sub.grade = body.grade
    sub.feedback = (body.feedback or "").strip() or None
    sub.graded_at = datetime.now(UTC) if sub.grade is not None or sub.feedback else None
    db.commit()
    return _submission_out(sub, item)


@router.get("/submissions/{submission_id}/file", summary="URL tải file bài nộp (giáo viên hoặc chính học sinh)")
def submission_file(submission_id: UUID, user: CurrentUser, db: Database, aws: Aws) -> FileUrlOut:
    sub, _, _ = _submission_for(db, user, submission_id)
    if not sub.file_key:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Bài nộp không có file")
    return _download(aws, sub.file_key, sub.file_name or "file")
