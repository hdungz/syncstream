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
      <Link className="back-link" to="/">
        ← Lớp của tôi
      </Link>
      <ErrorNotice message={error} retry={retry} />
      {loading && <Loading>Đang tải lớp học…</Loading>}
      {data && (
        <>
          <div className="page-heading">
            <div>
              <span className="eyebrow">LỚP HỌC</span>
              <h1>{data.classroom.name}</h1>
              <p className="muted">
                Không gian bài giảng và các buổi học của lớp.
              </p>
            </div>
            <span className="count-pill">{data.sessions.length} buổi học</span>
          </div>
          <div className={teacher ? "dashboard-grid" : ""}>
            <section>
              <div className="section-heading">
                <h2>Buổi học</h2>
                <span className="muted small">Giờ Việt Nam · UTC+7</span>
              </div>
              {data.sessions.length === 0 && (
                <div className="panel">
                  <EmptyState title="Chưa có buổi học">
                    {teacher
                      ? "Tạo buổi học đầu tiên cho lớp của bạn."
                      : "Buổi học sẽ xuất hiện tại đây khi giảng viên lên lịch."}
                  </EmptyState>
                </div>
              )}
              <div className="session-list">
                {[...data.sessions]
                  .sort((a, b) => b.scheduled_at.localeCompare(a.scheduled_at))
                  .map((session, index) => (
                    <article className="session-card" key={session.id}>
                      <div className="session-number" aria-hidden="true">
                        {(index + 1).toString().padStart(2, "0")}
                      </div>
                      <div className="session-info">
                        <h3>
                          <Link to={`/sessions/${session.id}`}>
                            {session.title}
                          </Link>
                        </h3>
                        <p className="muted small">
                          <time dateTime={session.scheduled_at}>
                            {dateTime(session.scheduled_at)}
                          </time>
                        </p>
                        <StatusBadges status={session.status} />
                      </div>
                      <Link
                        className="button secondary compact"
                        to={`/sessions/${session.id}`}
                      >
                        Vào buổi học <span aria-hidden="true">→</span>
                      </Link>
                    </article>
                  ))}
              </div>
            </section>
            {teacher && (
              <aside className="sidebar">
                {data.classroom.join_code && (
                  <div className="panel">
                    <span className="eyebrow">MỜI SINH VIÊN</span>
                    <h2>Mã tham gia lớp</h2>
                    <p className="muted small">
                      Chia sẻ mã này với sinh viên của lớp.
                    </p>
                    <CopyField
                      label="Mã lớp"
                      value={data.classroom.join_code}
                    />
                  </div>
                )}
                <div className="panel">
                  <h2>Tạo buổi học</h2>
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
                    <button className="button full-width" disabled={busy}>
                      {busy ? "Đang tạo buổi học…" : "Tạo buổi học"}
                    </button>
                  </form>
                </div>
              </aside>
            )}
          </div>
        </>
      )}
    </>
  );
}
