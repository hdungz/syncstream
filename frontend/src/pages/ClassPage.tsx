import { useCallback, useState } from "react";
import type { FormEvent } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api } from "../api/client";
import { useAuth } from "../hooks/useAuth";
import { useResource } from "../hooks/useResource";
import { AppError, errorMessage } from "../lib/errors";
import { dateTime, vietnamDateToIso } from "../lib/format";
import { CopyField } from "../components/CopyField";
import { EmptyState, ErrorNotice, Loading } from "../components/Feedback";
import { Dialog } from "../components/Dialog";
import { StatusBadges } from "../components/StatusBadges";

export function ClassPage() {
  const { id = "" } = useParams();
  const { user } = useAuth();
  const navigate = useNavigate();
  const load = useCallback(
    async (signal: AbortSignal) => {
      const classes = await api.classes(signal);
      const classroom = classes.find((item) => item.id === id);
      if (!classroom)
        throw new AppError(
          "Không tìm thấy lớp học hoặc bạn chưa tham gia lớp này.",
          404,
        );
      const sessions = await api.sessions(id, signal);
      return { classroom, sessions };
    },
    [id],
  );
  const { data, error, loading, retry } = useResource(load);
  const [open, setOpen] = useState(false);
  const [title, setTitle] = useState("");
  const [scheduled, setScheduled] = useState("");
  const [formError, setFormError] = useState("");
  const [busy, setBusy] = useState(false);
  const teacher =
    user?.role === "teacher" && data?.classroom.my_role === "teacher";
  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setFormError("");
    try {
      if (!title.trim()) throw new AppError("Vui lòng nhập tiêu đề buổi học.");
      const session = await api.createSession(id, {
        title: title.trim(),
        scheduled_at: vietnamDateToIso(scheduled),
      });
      navigate(`/sessions/${session.id}`);
    } catch (error) {
      setFormError(errorMessage(error));
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      <nav className="breadcrumbs" aria-label="Đường dẫn">
        <Link to="/">Lớp học</Link>
        <span>/</span>
        <span>{data?.classroom.name || "Chi tiết lớp"}</span>
      </nav>
      <ErrorNotice message={error} retry={retry} />
      {loading && <Loading>Đang tải lớp học…</Loading>}
      {data && (
        <>
          <header className="page-heading class-heading">
            <div>
              <h1>{data.classroom.name}</h1>
              <p className="muted">
                {data.sessions.length} buổi học · Giờ Việt Nam (UTC+7)
              </p>
            </div>
            {teacher && (
              <button className="button" onClick={() => setOpen(true)}>
                Tạo buổi học
              </button>
            )}
          </header>
          {teacher && data.classroom.join_code && (
            <div className="class-join-code">
              <CopyField label="Mã lớp" value={data.classroom.join_code} />
            </div>
          )}
          <div className="tabs" role="tablist" aria-label="Nội dung lớp">
            <button
              id="sessions-tab"
              role="tab"
              aria-selected="true"
              aria-controls="sessions-panel"
              tabIndex={0}
            >
              Buổi học
            </button>
          </div>
          <section
            id="sessions-panel"
            role="tabpanel"
            aria-labelledby="sessions-tab"
          >
            {data.sessions.length === 0 ? (
              <EmptyState title="Chưa có buổi học.">
                {teacher ? (
                  <button
                    className="button secondary"
                    onClick={() => setOpen(true)}
                  >
                    Tạo buổi học
                  </button>
                ) : (
                  <button className="button secondary" onClick={retry}>
                    Làm mới
                  </button>
                )}
              </EmptyState>
            ) : (
              <div
                className="session-table"
                role="table"
                aria-label="Danh sách buổi học"
              >
                <div className="session-row table-heading" role="row">
                  <span role="columnheader">Ngày và giờ</span>
                  <span role="columnheader">Tiêu đề</span>
                  <span role="columnheader">Trạng thái</span>
                  <span role="columnheader">Thao tác</span>
                </div>
                {[...data.sessions]
                  .sort((a, b) => b.scheduled_at.localeCompare(a.scheduled_at))
                  .map((session) => (
                    <div className="session-row" key={session.id} role="row">
                      <time dateTime={session.scheduled_at} role="cell">
                        {dateTime(session.scheduled_at)}
                      </time>
                      <div role="cell">
                        <Link
                          className="session-title"
                          to={`/sessions/${session.id}`}
                        >
                          {session.title}
                        </Link>
                      </div>
                      <div role="cell">
                        <StatusBadges status={session.status} />
                      </div>
                      <div role="cell">
                        <Link
                          className="button secondary compact"
                          to={`/sessions/${session.id}`}
                        >
                          {session.status.session_status === "ENDED"
                            ? "Xem lại"
                            : "Vào phòng"}
                        </Link>
                      </div>
                    </div>
                  ))}
              </div>
            )}
          </section>
          {teacher && open && (
            <Dialog title="Tạo buổi học" onClose={() => setOpen(false)}>
              <ErrorNotice message={formError} />
              <form
                className="form-stack"
                onSubmit={(event) => void submit(event)}
              >
                <label>
                  Tiêu đề
                  <input
                    required
                    maxLength={200}
                    value={title}
                    onChange={(event) => setTitle(event.target.value)}
                    placeholder="Ví dụ: Tuần 9 — Auto Scaling"
                  />
                </label>
                <label>
                  Thời gian dự kiến
                  <input
                    type="datetime-local"
                    required
                    value={scheduled}
                    onChange={(event) => setScheduled(event.target.value)}
                    aria-describedby="schedule-hint"
                  />
                  <span className="field-hint" id="schedule-hint">
                    Theo giờ Việt Nam (UTC+7).
                  </span>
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
                    {busy ? "Đang tạo buổi học…" : "Tạo buổi học"}
                  </button>
                </div>
              </form>
            </Dialog>
          )}
        </>
      )}
    </>
  );
}
