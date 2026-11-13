import { useState } from "react";
import type { FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api } from "../api/client";
import type { Model } from "../api/client";
import { useAllSessions } from "../hooks/useAllSessions";
import type { ClassSession } from "../hooks/useAllSessions";
import { classColor } from "../lib/classColor";
import { UpcomingPanel } from "../components/UpcomingPanel";
import { useAuth } from "../hooks/useAuth";
import { AppError, errorMessage } from "../lib/errors";
import { dateTime } from "../lib/format";
import { EmptyState, ErrorNotice, Loading } from "../components/Feedback";
import { CopyField } from "../components/CopyField";
import { Dialog } from "../components/Dialog";
import { SessionBadge } from "../components/StatusBadges";

function ClassCard({
  classroom,
  sessions,
}: {
  classroom: Model<"ClassOut">;
  sessions: ClassSession[];
}) {
  const sorted = [...sessions].sort((a, b) =>
    a.scheduled_at.localeCompare(b.scheduled_at),
  );
  const live = sorted.find((s) => s.status.session_status === "LIVE");
  const upcoming = sorted.filter(
    (s) => s.status.session_status === "SCHEDULED",
  );
  const ready = sorted.filter((s) => s.status.processing_status === "READY");
  const next = live ?? upcoming[0] ?? sorted.at(-1);
  return (
    <article className={`class-card class-color-${classColor(classroom.id)}`}>
      <header className="class-card-header">
        <h2>
          <Link to={`/classes/${classroom.id}`}>{classroom.name}</Link>
        </h2>
        <p>
          {classroom.my_role === "teacher"
            ? "Giáo viên · Lớp bạn giảng dạy"
            : "Sinh viên · Lớp đã tham gia"}
        </p>
        {live && (
          <span className="card-live">
            <span className="live-dot" aria-hidden="true" /> Đang phát
          </span>
        )}
      </header>
      <div className="class-card-body">
        <ul className="card-stats" aria-label="Tổng quan lớp">
          <li>
            <strong>{sessions.length}</strong> buổi học
          </li>
          <li>
            <strong>{upcoming.length}</strong> sắp tới
          </li>
          <li>
            <strong>{ready.length}</strong> bản ghi
          </li>
        </ul>
        {next ? (
          <>
            <p className="small muted">
              {next === live
                ? "Đang diễn ra"
                : next.status.session_status === "ENDED"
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
        )}
      </div>
      <footer className="class-card-footer">
        {classroom.my_role === "teacher" && classroom.join_code && (
          <CopyField label="Mã lớp" value={classroom.join_code} />
        )}
        <nav className="card-links" aria-label={`Lối tắt ${classroom.name}`}>
          <Link to={`/classes/${classroom.id}/sessions`}>Buổi học</Link>
          <Link to={`/classes/${classroom.id}/calendar`}>Lịch</Link>
        </nav>
        <Link className="button ghost compact" to={`/classes/${classroom.id}`}>
          Vào lớp học
        </Link>
      </footer>
    </article>
  );
}

export function ClassesPage() {
  const { user } = useAuth();
  const { data, error, loading, retry } = useAllSessions();
  const classes = data?.classes;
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
          <h1>Bảng điều khiển</h1>
          <p className="muted">
            {classes?.length ?? "—"} lớp học{" "}
            {teacher ? "đang giảng dạy" : "đã tham gia"}
          </p>
        </div>
        <button className="button" onClick={() => setOpen(true)}>
          {action}
        </button>
      </div>
      <div className="with-aside">
        <section aria-label="Danh sách lớp học">
          <ErrorNotice message={error} retry={retry} />
          {loading && <Loading>Đang tải lớp học…</Loading>}
          {classes?.length === 0 && (
            <EmptyState title="Bạn chưa có lớp học.">
              <button
                className="button secondary"
                onClick={() => setOpen(true)}
              >
                {action}
              </button>
            </EmptyState>
          )}
          <div className="class-grid">
            {classes?.map((classroom) => (
              <ClassCard
                key={classroom.id}
                classroom={classroom}
                sessions={data!.sessions.filter(
                  (s) => s.class_id === classroom.id,
                )}
              />
            ))}
          </div>
        </section>
        {data && <UpcomingPanel sessions={data.sessions} />}
      </div>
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
