import { useCallback, useState } from "react";
import type { FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api } from "../api/client";
import type { Model } from "../api/client";
import { useAuth } from "../hooks/useAuth";
import { useResource } from "../hooks/useResource";
import { AppError, errorMessage } from "../lib/errors";
import { dateTime } from "../lib/format";
import { EmptyState, ErrorNotice, Loading } from "../components/Feedback";
import { CopyField } from "../components/CopyField";
import { Dialog } from "../components/Dialog";
import { SessionBadge } from "../components/StatusBadges";

function ClassCard({ classroom }: { classroom: Model<"ClassOut"> }) {
  const load = useCallback(
    (signal: AbortSignal) => api.sessions(classroom.id, signal),
    [classroom.id],
  );
  const { data, loading, error, retry } = useResource(load);
  const sorted = [...(data ?? [])].sort((a, b) =>
    a.scheduled_at.localeCompare(b.scheduled_at),
  );
  const next =
    sorted.find((s) => s.status.session_status === "LIVE") ??
    sorted.find((s) => s.status.session_status === "SCHEDULED") ??
    sorted.at(-1);
  const color =
    [...classroom.id].reduce(
      (hash, char) => (hash * 31 + char.charCodeAt(0)) >>> 0,
      0,
    ) % 6;
  return (
    <article className={`class-card class-color-${color}`}>
      <header className="class-card-header">
        <h2>
          <Link to={`/classes/${classroom.id}`}>{classroom.name}</Link>
        </h2>
        <p>
          {classroom.my_role === "teacher"
            ? "Giáo viên · Lớp bạn giảng dạy"
            : "Sinh viên · Lớp đã tham gia"}
        </p>
      </header>
      <div className="class-card-body">
        {loading && <Loading>Đang tải buổi học…</Loading>}
        <ErrorNotice message={error} retry={retry} />
        {!loading &&
          !error &&
          (next ? (
            <>
              <p className="small muted">
                {next.status.session_status === "ENDED"
                  ? "Buổi học gần nhất"
                  : "Buổi học tiếp theo"}
              </p>
              <h3>
                <Link to={`/sessions/${next.id}`}>{next.title}</Link>
              </h3>
              <time className="small muted" dateTime={next.scheduled_at}>
                {dateTime(next.scheduled_at)}
              </time>
              <SessionBadge status={next.status.session_status} />
            </>
          ) : (
            <p className="muted">Chưa có buổi học.</p>
          ))}
      </div>
      <footer className="class-card-footer">
        {classroom.my_role === "teacher" && classroom.join_code && (
          <CopyField label="Mã lớp" value={classroom.join_code} />
        )}
        <Link className="button ghost compact" to={`/classes/${classroom.id}`}>
          Vào lớp học
        </Link>
      </footer>
    </article>
  );
}

export function ClassesPage() {
  const { user } = useAuth();
  const { data: classes, error, loading, retry } = useResource(api.classes);
  const navigate = useNavigate();
  const [open, setOpen] = useState(false);
  const [value, setValue] = useState("");
  const [formError, setFormError] = useState("");
  const [busy, setBusy] = useState(false);
  const teacher = user?.role === "teacher";
  const action = teacher ? "Tạo lớp" : "Tham gia lớp";
  async function submit(event: FormEvent) {
    event.preventDefault();
    setFormError("");
    setBusy(true);
    try {
      if (!value.trim())
        throw new AppError(
          teacher ? "Vui lòng nhập tên lớp." : "Vui lòng nhập mã lớp.",
        );
      const classroom = teacher
        ? await api.createClass({ name: value.trim() })
        : await api.joinClass({ join_code: value.trim().toUpperCase() });
      navigate(`/classes/${classroom.id}`);
    } catch (error) {
      setFormError(errorMessage(error));
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      <div className="page-heading">
        <div>
          <h1>Lớp học</h1>
          <p className="muted">
            {classes?.length ?? "—"} lớp học{" "}
            {teacher ? "đang giảng dạy" : "đã tham gia"}
          </p>
        </div>
        <button className="button" onClick={() => setOpen(true)}>
          {action}
        </button>
      </div>
      <section aria-label="Danh sách lớp học">
        <ErrorNotice message={error} retry={retry} />
        {loading && <Loading>Đang tải lớp học…</Loading>}
        {classes?.length === 0 && (
          <EmptyState title="Bạn chưa có lớp học.">
            <button className="button secondary" onClick={() => setOpen(true)}>
              {action}
            </button>
          </EmptyState>
        )}
        <div className="class-grid">
          {classes?.map((classroom) => (
            <ClassCard key={classroom.id} classroom={classroom} />
          ))}
        </div>
      </section>
      {open && (
        <Dialog title={action} onClose={() => setOpen(false)}>
          <ErrorNotice message={formError} />
          <form className="form-stack" onSubmit={(event) => void submit(event)}>
            <label>
              {teacher ? "Tên lớp học" : "Mã tham gia"}
              <input
                required
                minLength={teacher ? 1 : 6}
                maxLength={teacher ? 200 : 12}
                autoCapitalize={teacher ? "sentences" : "characters"}
                value={value}
                onChange={(event) => setValue(event.target.value)}
                placeholder={
                  teacher
                    ? "Ví dụ: Điện toán đám mây"
                    : "Mã do giáo viên cung cấp"
                }
              />
            </label>
            <div className="dialog-actions">
              <button
                type="button"
                className="button secondary"
                onClick={() => setOpen(false)}
              >
                Hủy
              </button>
              <button className="button" disabled={busy}>
                {busy ? "Đang xử lý…" : action}
              </button>
            </div>
          </form>
        </Dialog>
      )}
    </>
  );
}
