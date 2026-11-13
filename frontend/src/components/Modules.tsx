import { useState } from "react";
import type { FormEvent, ReactNode } from "react";
import { Link } from "react-router-dom";
import { api, uploadFile, UPLOAD_ACCEPT } from "../api/client";
import type { Model } from "../api/client";
import type { ClassSession } from "../hooks/useAllSessions";
import { errorMessage } from "../lib/errors";
import {
  dateTime,
  fileSize,
  isoToVietnamInput,
  vietnamDateToIso,
} from "../lib/format";
import { Dialog } from "./Dialog";
import { ErrorNotice } from "./Feedback";
import { Icon } from "./Icon";
import type { IconName } from "./Icon";

type Module = Model<"ModuleOut">;
type Item = Model<"ModuleItemOut">;
type Kind = Item["kind"];

const KINDS: { kind: Kind; label: string; icon: IconName }[] = [
  { kind: "text", label: "Trang nội dung", icon: "text" },
  { kind: "file", label: "Tài liệu (file)", icon: "file" },
  { kind: "link", label: "Đường dẫn", icon: "link" },
  { kind: "session", label: "Buổi học", icon: "play" },
  { kind: "assignment", label: "Bài tập", icon: "assignment" },
];
const kindInfo = (kind: Kind) => KINDS.find((k) => k.kind === kind)!;

/** Mở file tài liệu: API cấp URL ký sẵn 15 phút rồi mở ở tab mới. */
export async function openFile(get: () => Promise<Model<"FileUrlOut">>) {
  const { url } = await get();
  window.open(url, "_blank", "noopener");
}

/**
 * Modules kiểu Canvas (S3): các mục thu/mở, mỗi dòng có icon theo loại. Giáo viên thêm, sửa, xóa và đổi thứ tự;
 * học sinh chỉ xem, thấy trạng thái nộp bài và điểm của mình.
 */
export function ModuleBoard({
  classId,
  teacher,
  sessions,
  modules: initial,
  empty,
}: {
  classId: string;
  teacher: boolean;
  sessions: ClassSession[];
  modules: Module[];
  /** Hiện khi lớp chưa có mục nào (giáo viên vẫn thấy nút Thêm mục). */
  empty?: ReactNode;
}) {
  const [modules, setModules] = useState(initial);
  const [error, setError] = useState("");
  const [editingModule, setEditingModule] = useState<Module | "new">();
  const [itemDialog, setItemDialog] = useState<
    { module: Module; item?: Item } | undefined
  >();
  const [openText, setOpenText] = useState<string>();

  async function run(action: () => Promise<Module[] | void>) {
    setError("");
    try {
      const result = await action();
      setModules(result ?? (await api.modules(classId)));
    } catch (reason) {
      setError(errorMessage(reason));
    }
  }
  const sorted = [...modules].sort((a, b) => a.position - b.position);

  return (
    <section aria-labelledby="modules-heading">
      <div className="section-head">
        <h2 id="modules-heading" className="section-title">
          Học phần
        </h2>
        {teacher && (
          <button
            className="button secondary compact"
            onClick={() => setEditingModule("new")}
          >
            <Icon name="plus" size={16} /> Thêm mục
          </button>
        )}
      </div>
      <ErrorNotice message={error} />
      {sorted.length === 0 && empty}
      <div className="modules">
        {sorted.map((module, index) => (
          <details key={module.id} className="module" open>
            <summary>
              <span className="module-title">{module.title}</span>
              <span className="small muted">
                {module.items.length} nội dung
              </span>
            </summary>
            {teacher && (
              <div
                className="module-toolbar"
                aria-label={`Sửa mục ${module.title}`}
              >
                <button
                  className="button ghost compact"
                  onClick={() => setItemDialog({ module })}
                >
                  <Icon name="plus" size={16} /> Thêm nội dung
                </button>
                <span className="toolbar-spacer" />
                <IconButton
                  icon="up"
                  label={`Đưa mục ${module.title} lên`}
                  disabled={index === 0}
                  onClick={() =>
                    void run(() =>
                      api.updateModule(module.id, { position: index - 1 }),
                    )
                  }
                />
                <IconButton
                  icon="down"
                  label={`Đưa mục ${module.title} xuống`}
                  disabled={index === sorted.length - 1}
                  onClick={() =>
                    void run(() =>
                      api.updateModule(module.id, { position: index + 1 }),
                    )
                  }
                />
                <IconButton
                  icon="edit"
                  label={`Đổi tên mục ${module.title}`}
                  onClick={() => setEditingModule(module)}
                />
                <IconButton
                  icon="trash"
                  label={`Xóa mục ${module.title}`}
                  onClick={() => {
                    if (
                      window.confirm(
                        `Xóa mục "${module.title}" cùng mọi nội dung, file và bài nộp trong mục? Không hoàn tác được.`,
                      )
                    )
                      void run(() => api.deleteModule(module.id));
                  }}
                />
              </div>
            )}
            {module.items.length === 0 && (
              <p className="module-empty small muted">
                Mục này chưa có nội dung.
              </p>
            )}
            <ul>
              {[...module.items]
                .sort((a, b) => a.position - b.position)
                .map((item, itemIndex, items) => (
                  <li key={item.id} className="module-item">
                    <span className={`module-icon kind-${item.kind}`}>
                      <Icon name={kindInfo(item.kind).icon} size={18} />
                    </span>
                    <div>
                      <ItemTitle
                        item={item}
                        classId={classId}
                        expanded={openText === item.id}
                        onToggle={() =>
                          setOpenText(
                            openText === item.id ? undefined : item.id,
                          )
                        }
                        onError={setError}
                      />
                      <ItemMeta item={item} teacher={teacher} />
                      {item.kind === "text" && openText === item.id && (
                        <div className="module-text">{item.body}</div>
                      )}
                    </div>
                    {teacher ? (
                      <div className="item-actions">
                        <IconButton
                          icon="up"
                          label={`Đưa ${item.title} lên`}
                          disabled={itemIndex === 0}
                          onClick={() =>
                            void run(() =>
                              api.updateItem(item.id, {
                                position: itemIndex - 1,
                              }),
                            )
                          }
                        />
                        <IconButton
                          icon="down"
                          label={`Đưa ${item.title} xuống`}
                          disabled={itemIndex === items.length - 1}
                          onClick={() =>
                            void run(() =>
                              api.updateItem(item.id, {
                                position: itemIndex + 1,
                              }),
                            )
                          }
                        />
                        <IconButton
                          icon="edit"
                          label={`Sửa ${item.title}`}
                          onClick={() => setItemDialog({ module, item })}
                        />
                        <IconButton
                          icon="trash"
                          label={`Xóa ${item.title}`}
                          onClick={() => {
                            if (
                              window.confirm(
                                `Xóa "${item.title}"${item.kind === "assignment" ? " cùng mọi bài nộp" : ""}? Không hoàn tác được.`,
                              )
                            )
                              void run(() => api.deleteItem(item.id));
                          }}
                        />
                      </div>
                    ) : (
                      <StudentStatus item={item} />
                    )}
                  </li>
                ))}
            </ul>
          </details>
        ))}
      </div>
      {editingModule && (
        <ModuleDialog
          module={editingModule === "new" ? undefined : editingModule}
          onClose={() => setEditingModule(undefined)}
          onSave={async (title) => {
            if (editingModule === "new") {
              await api.createModule(classId, { title });
              setModules(await api.modules(classId));
            } else
              setModules(await api.updateModule(editingModule.id, { title }));
            setEditingModule(undefined);
          }}
        />
      )}
      {itemDialog && (
        <ItemDialog
          classId={classId}
          module={itemDialog.module}
          item={itemDialog.item}
          modules={sorted}
          sessions={sessions}
          onClose={() => setItemDialog(undefined)}
          onSaved={async () => {
            setModules(await api.modules(classId));
            setItemDialog(undefined);
          }}
        />
      )}
    </section>
  );
}

function IconButton({
  icon,
  label,
  onClick,
  disabled,
}: {
  icon: IconName;
  label: string;
  onClick: () => void;
  disabled?: boolean;
}) {
  return (
    <button
      type="button"
      className="icon-button"
      aria-label={label}
      title={label}
      disabled={disabled}
      onClick={onClick}
    >
      <Icon name={icon} size={16} />
    </button>
  );
}

function ItemTitle({
  item,
  classId,
  expanded,
  onToggle,
  onError,
}: {
  item: Item;
  classId: string;
  expanded: boolean;
  onToggle: () => void;
  onError: (message: string) => void;
}) {
  switch (item.kind) {
    case "text":
      return (
        <button
          type="button"
          className="link-button module-link"
          aria-expanded={expanded}
          onClick={onToggle}
        >
          {item.title}
        </button>
      );
    case "link":
      return (
        <a
          className="module-link"
          href={item.url ?? "#"}
          target="_blank"
          rel="noopener noreferrer"
        >
          {item.title}
        </a>
      );
    case "file":
      return (
        <button
          type="button"
          className="link-button module-link"
          onClick={() =>
            void openFile(() => api.itemFile(item.id)).catch((reason) =>
              onError(errorMessage(reason)),
            )
          }
        >
          {item.title}
        </button>
      );
    case "session":
      return item.session_id ? (
        <Link className="module-link" to={`/sessions/${item.session_id}`}>
          {item.title}
        </Link>
      ) : (
        <span className="module-link muted">{item.title} (buổi đã xóa)</span>
      );
    case "assignment":
      return (
        <Link
          className="module-link"
          to={`/classes/${classId}/assignments/${item.id}`}
        >
          {item.title}
        </Link>
      );
  }
}

function ItemMeta({ item, teacher }: { item: Item; teacher: boolean }) {
  const parts: string[] = [];
  if (item.kind === "file" && item.file_name)
    parts.push(
      `${item.file_name}${item.file_size ? ` · ${fileSize(item.file_size)}` : ""}`,
    );
  if (item.kind === "link" && item.url) parts.push(new URL(item.url).host);
  if (item.kind === "session" && item.session_scheduled_at)
    parts.push(
      `${item.session_title} · ${dateTime(item.session_scheduled_at)}`,
    );
  if (item.kind === "assignment") {
    if (item.due_at) parts.push(`Hạn nộp ${dateTime(item.due_at)}`);
    if (item.points != null) parts.push(`${item.points} điểm`);
    if (teacher) parts.push(`${item.submission_count ?? 0} bài đã nộp`);
  }
  if (!parts.length) return null;
  return <span className="small muted">{parts.join(" · ")}</span>;
}

function StudentStatus({ item }: { item: Item }) {
  if (item.kind !== "assignment") return <span />;
  const sub = item.my_submission;
  if (!sub) {
    const overdue = item.due_at && item.due_at < new Date().toISOString();
    return (
      <span className={`badge ${overdue ? "danger" : "scheduled"}`}>
        {overdue ? "Quá hạn" : "Chưa nộp"}
      </span>
    );
  }
  if (sub.grade != null)
    return (
      <span className="badge success">
        {sub.grade}
        {item.points != null && `/${item.points}`} điểm
      </span>
    );
  return (
    <span className="badge pending">{sub.late ? "Nộp muộn" : "Đã nộp"}</span>
  );
}

function ModuleDialog({
  module,
  onClose,
  onSave,
}: {
  module?: Module;
  onClose: () => void;
  onSave: (title: string) => Promise<void>;
}) {
  const [title, setTitle] = useState(module?.title ?? "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  return (
    <Dialog title={module ? "Đổi tên mục" : "Thêm mục"} onClose={onClose}>
      <ErrorNotice message={error} />
      <form
        className="form-stack"
        onSubmit={(event) => {
          event.preventDefault();
          setBusy(true);
          onSave(title.trim())
            .catch((reason) => setError(errorMessage(reason)))
            .finally(() => setBusy(false));
        }}
      >
        <label>
          Tên mục
          <input
            required
            maxLength={200}
            value={title}
            onChange={(event) => setTitle(event.target.value)}
            placeholder="Ví dụ: Tuần 1, Thông tin chung, Thực hành"
          />
        </label>
        <div className="dialog-actions">
          <button type="button" className="button secondary" onClick={onClose}>
            Hủy
          </button>
          <button className="button" disabled={busy || !title.trim()}>
            {busy ? "Đang lưu…" : "Lưu"}
          </button>
        </div>
      </form>
    </Dialog>
  );
}

function ItemDialog({
  classId,
  module,
  item,
  modules,
  sessions,
  onClose,
  onSaved,
}: {
  classId: string;
  module: Module;
  item?: Item;
  modules: Module[];
  sessions: ClassSession[];
  onClose: () => void;
  onSaved: () => Promise<void>;
}) {
  const [kind, setKind] = useState<Kind>(item?.kind ?? "text");
  const [title, setTitle] = useState(item?.title ?? "");
  const [body, setBody] = useState(item?.body ?? "");
  const [url, setUrl] = useState(item?.url ?? "");
  const [sessionId, setSessionId] = useState(item?.session_id ?? "");
  const [due, setDue] = useState(
    item?.due_at ? isoToVietnamInput(item.due_at) : "",
  );
  const [points, setPoints] = useState(item?.points?.toString() ?? "");
  const [file, setFile] = useState<File>();
  const [moduleId, setModuleId] = useState(module.id);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");

  async function save(event: FormEvent) {
    event.preventDefault();
    setError("");
    try {
      const assignment =
        kind === "assignment"
          ? {
              due_at: due ? vietnamDateToIso(due) : null,
              points: points === "" ? null : Number(points),
            }
          : {};
      if (item) {
        setBusy("Đang lưu…");
        await api.updateItem(item.id, {
          title: title.trim(),
          ...(kind === "text" || kind === "assignment"
            ? { body: body || null }
            : {}),
          ...(kind === "link" ? { url } : {}),
          ...assignment,
          ...(moduleId !== module.id ? { module_id: moduleId } : {}),
        });
      } else {
        let ref: Model<"FileRef"> | undefined;
        if (file) {
          setBusy("Đang tải file lên…");
          ref = await uploadFile(classId, file, "material");
        }
        setBusy("Đang lưu…");
        await api.createItem(module.id, {
          kind,
          title: title.trim(),
          ...(kind === "text" || kind === "assignment"
            ? { body: body || null }
            : {}),
          ...(kind === "link" ? { url } : {}),
          ...(kind === "session" ? { session_id: sessionId } : {}),
          ...(ref ? { file: ref } : {}),
          ...assignment,
        });
      }
      await onSaved();
    } catch (reason) {
      setError(errorMessage(reason));
    } finally {
      setBusy("");
    }
  }

  return (
    <Dialog
      title={item ? "Sửa nội dung" : `Thêm vào "${module.title}"`}
      onClose={onClose}
    >
      <ErrorNotice message={error} />
      <form className="form-stack" onSubmit={(event) => void save(event)}>
        {!item && (
          <fieldset className="kind-picker">
            <legend>Loại nội dung</legend>
            {KINDS.map((k) => (
              <label key={k.kind} className={kind === k.kind ? "selected" : ""}>
                <input
                  type="radio"
                  name="kind"
                  value={k.kind}
                  checked={kind === k.kind}
                  onChange={() => setKind(k.kind)}
                />
                <Icon name={k.icon} size={16} />
                {k.label}
              </label>
            ))}
          </fieldset>
        )}
        <label>
          Tiêu đề
          <input
            required
            maxLength={200}
            value={title}
            onChange={(event) => setTitle(event.target.value)}
          />
        </label>
        {(kind === "text" || kind === "assignment") && (
          <label>
            {kind === "text" ? "Nội dung" : "Đề bài"}
            <textarea
              rows={6}
              required={kind === "text"}
              maxLength={20000}
              value={body}
              onChange={(event) => setBody(event.target.value)}
            />
          </label>
        )}
        {kind === "link" && (
          <label>
            Đường dẫn
            <input
              type="url"
              required
              pattern="https?://.*"
              value={url}
              onChange={(event) => setUrl(event.target.value)}
              placeholder="https://"
            />
          </label>
        )}
        {kind === "session" && !item && (
          <label>
            Buổi học
            <select
              required
              value={sessionId}
              onChange={(event) => {
                setSessionId(event.target.value);
                const picked = sessions.find(
                  (s) => s.id === event.target.value,
                );
                if (picked && !title) setTitle(picked.title);
              }}
            >
              <option value="">Chọn buổi học</option>
              {[...sessions]
                .sort((a, b) => a.scheduled_at.localeCompare(b.scheduled_at))
                .map((s) => (
                  <option key={s.id} value={s.id}>
                    {dateTime(s.scheduled_at)} · {s.title}
                  </option>
                ))}
            </select>
          </label>
        )}
        {(kind === "file" || kind === "assignment") && !item && (
          <label>
            {kind === "file" ? "File" : "File đề bài (không bắt buộc)"}
            <input
              type="file"
              required={kind === "file"}
              accept={UPLOAD_ACCEPT}
              onChange={(event) => {
                const picked = event.target.files?.[0];
                setFile(picked);
                if (picked && !title)
                  setTitle(picked.name.replace(/\.[^.]+$/, ""));
              }}
            />
            <span className="field-hint">
              Tối đa 50 MB: PDF, Word, PowerPoint, Excel, ZIP, IPYNB, CSV, TXT,
              MD, PNG, JPG.
            </span>
          </label>
        )}
        {kind === "assignment" && (
          <div className="form-row">
            <label>
              Hạn nộp
              <input
                type="datetime-local"
                value={due}
                onChange={(event) => setDue(event.target.value)}
              />
              <span className="field-hint">
                Giờ Việt Nam. Bỏ trống nếu không có hạn.
              </span>
            </label>
            <label>
              Điểm tối đa
              <input
                type="number"
                min={0}
                max={1000}
                step="0.5"
                value={points}
                onChange={(event) => setPoints(event.target.value)}
              />
            </label>
          </div>
        )}
        {item && modules.length > 1 && (
          <label>
            Thuộc mục
            <select
              value={moduleId}
              onChange={(event) => setModuleId(event.target.value)}
            >
              {modules.map((m) => (
                <option key={m.id} value={m.id}>
                  {m.title}
                </option>
              ))}
            </select>
          </label>
        )}
        <div className="dialog-actions">
          <button type="button" className="button secondary" onClick={onClose}>
            Hủy
          </button>
          <button className="button" disabled={!!busy}>
            {busy || (item ? "Lưu" : "Thêm")}
          </button>
        </div>
      </form>
    </Dialog>
  );
}
