import { useCallback, useState } from "react";
import type { FormEvent } from "react";
import {
  Link,
  NavLink,
  Outlet,
  useNavigate,
  useOutletContext,
  useParams,
} from "react-router-dom";
import { api } from "../api/client";
import type { Model } from "../api/client";
import { useAuth } from "../hooks/useAuth";
import { useResource } from "../hooks/useResource";
import type { ClassSession } from "../hooks/useAllSessions";
import { AppError, errorMessage } from "../lib/errors";
import { dateTime, vietnamDateToIso } from "../lib/format";
import { hourMinute, relativeDay, weekLabel, weekStart } from "../lib/calendar";
import { classColor } from "../lib/classColor";
import { CopyField } from "../components/CopyField";
import { EmptyState, ErrorNotice, Loading } from "../components/Feedback";
import { Dialog } from "../components/Dialog";
import { SessionBadge, StatusBadges } from "../components/StatusBadges";
import { UpcomingPanel } from "../components/UpcomingPanel";
import { CalendarView } from "../components/CalendarView";

type ClassContext = {
  classroom: Model<"ClassOut">;
  sessions: ClassSession[];
  teacher: boolean;
  openCreate: () => void;
};

function useClass() {
  return useOutletContext<ClassContext>();
}

/** Khung trang lớp: tiêu đề, menu của lớp bên trái, nội dung ở giữa, "Việc cần làm" bên phải. */
export function ClassLayout() {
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
      const list = await api.sessions(id, signal);
      const sessions: ClassSession[] = list.map((s) => ({ ...s, classroom }));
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
  const context: ClassContext | undefined = data && {
    ...data,
    teacher,
    openCreate: () => setOpen(true),
  };
  return (
    <>
      <nav className="breadcrumbs" aria-label="Đường dẫn">
        <Link to="/">Bảng điều khiển</Link>
        <span>/</span>
        <span>{data?.classroom.name || "Chi tiết lớp"}</span>
      </nav>
      <ErrorNotice message={error} retry={retry} />
      {loading && <Loading>Đang tải lớp học…</Loading>}
      {data && context && (
        <>
          <header
            className={`page-heading class-heading class-banner class-color-${classColor(data.classroom.id)}`}
          >
            <div>
              <h1>{data.classroom.name}</h1>
              <p>
                {teacher ? "Giáo viên" : "Sinh viên"} · {data.sessions.length}{" "}
                buổi học · Giờ Việt Nam (UTC+7)
              </p>
            </div>
            {teacher && (
              <button className="button" onClick={() => setOpen(true)}>
                Tạo buổi học
              </button>
            )}
          </header>
          <div className="course-layout">
            <nav className="course-nav" aria-label="Mục của lớp">
              <NavLink end to={`/classes/${id}`}>
                Trang chủ
              </NavLink>
              <NavLink to={`/classes/${id}/sessions`}>Buổi học</NavLink>
              <NavLink to={`/classes/${id}/calendar`}>Lịch</NavLink>
            </nav>
            <div className="course-main">
              <Outlet context={context} />
            </div>
            <div className="course-aside">
              {teacher && data.classroom.join_code && (
                <div className="panel class-join-code">
                  <CopyField label="Mã lớp" value={data.classroom.join_code} />
                  <p className="small muted">
                    Sinh viên nhập mã này để tham gia lớp.
                  </p>
                </div>
              )}
              <UpcomingPanel sessions={data.sessions} showClass={false} />
            </div>
          </div>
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

function NoSessions() {
  const { teacher, openCreate } = useClass();
  return (
    <EmptyState title="Chưa có buổi học.">
      {teacher ? (
        <button className="button secondary" onClick={openCreate}>
          Tạo buổi học
        </button>
      ) : (
        <p className="small muted">Giáo viên chưa lên lịch buổi nào.</p>
      )}
    </EmptyState>
  );
}

function itemKind(s: ClassSession) {
  if (s.status.session_status === "LIVE")
    return { icon: "●", label: "Đang phát", cls: "live" };
  if (s.status.session_status === "SCHEDULED")
    return { icon: "◷", label: "Buổi học trực tiếp", cls: "scheduled" };
  if (s.status.processing_status === "READY")
    return {
      icon: "▶",
      label: "Xem lại, có tóm tắt và bản ghi lời",
      cls: "ready",
    };
  return { icon: "▶", label: "Đã kết thúc", cls: "ended" };
}

function LatestRecording({ session }: { session: ClassSession }) {
  const load = useCallback(
    (signal: AbortSignal) => api.session(session.id, signal),
    [session.id],
  );
  const { data } = useResource(load);
  return (
    <article className="panel highlight-card">
      <p className="small muted">
        Bản ghi mới nhất · {relativeDay(session.scheduled_at)}
      </p>
      <h2>
        <Link to={`/sessions/${session.id}`}>{session.title}</Link>
      </h2>
      {data?.summary && <p className="summary-clamp">{data.summary}</p>}
      {data?.chapters && data.chapters.length > 0 && (
        <p className="small muted">
          {data.chapters.length} chương · tóm tắt tự động
        </p>
      )}
      <Link className="button secondary compact" to={`/sessions/${session.id}`}>
        Xem nội dung buổi học
      </Link>
    </article>
  );
}

/** Trang chủ của lớp: buổi đang phát, bản ghi mới nhất và các buổi học nhóm theo tuần (kiểu học phần). */
export function ClassHome() {
  const { sessions } = useClass();
  if (sessions.length === 0) return <NoSessions />;
  const live = sessions.find((s) => s.status.session_status === "LIVE");
  const latestReady = [...sessions]
    .filter((s) => s.status.processing_status === "READY")
    .sort((a, b) => b.scheduled_at.localeCompare(a.scheduled_at))[0];
  const weeks = new Map<string, ClassSession[]>();
  for (const s of [...sessions].sort((a, b) =>
    a.scheduled_at.localeCompare(b.scheduled_at),
  )) {
    const key = weekStart(s.scheduled_at);
    weeks.set(key, [...(weeks.get(key) ?? []), s]);
  }
  const thisWeek = weekStart(new Date());
  return (
    <div className="class-home">
      {live && (
        <section className="live-banner" aria-label="Buổi học đang phát">
          <div>
            <span className="badge live">
              <span className="status-dot" aria-hidden="true" />
              Đang phát
            </span>
            <h2>{live.title}</h2>
            <p className="small">Bắt đầu lúc {hourMinute(live.scheduled_at)}</p>
          </div>
          <Link className="button" to={`/sessions/${live.id}`}>
            Vào phòng học
          </Link>
        </section>
      )}
      {latestReady && <LatestRecording session={latestReady} />}
      <section aria-labelledby="modules-heading">
        <h2 id="modules-heading" className="section-title">
          Học phần theo tuần
        </h2>
        <div className="modules">
          {[...weeks.entries()].map(([start, items], index) => (
            <details
              key={start}
              className={`module${start === thisWeek ? " current" : ""}`}
              open={start >= thisWeek || index === weeks.size - 1}
            >
              <summary>
                <span className="module-title">
                  Tuần {weekLabel(start)}
                  {start === thisWeek && (
                    <span className="badge scheduled">Tuần này</span>
                  )}
                </span>
                <span className="small muted">{items.length} buổi học</span>
              </summary>
              <ul>
                {items.map((s) => {
                  const kind = itemKind(s);
                  return (
                    <li key={s.id} className="module-item">
                      <span
                        className={`module-icon ${kind.cls}`}
                        aria-hidden="true"
                      >
                        {kind.icon}
                      </span>
                      <div>
                        <Link to={`/sessions/${s.id}`}>{s.title}</Link>
                        <span className="small muted">
                          {relativeDay(s.scheduled_at)} ·{" "}
                          {hourMinute(s.scheduled_at)} · {kind.label}
                        </span>
                      </div>
                      <SessionBadge status={s.status.session_status} />
                    </li>
                  );
                })}
              </ul>
            </details>
          ))}
        </div>
      </section>
    </div>
  );
}

/** Danh sách đầy đủ các buổi học kèm ba trạng thái (SRS 6.1). */
export function ClassSessions() {
  const { sessions } = useClass();
  if (sessions.length === 0) return <NoSessions />;
  return (
    <section aria-labelledby="sessions-heading">
      <h2 id="sessions-heading" className="section-title">
        Buổi học
      </h2>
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
        {[...sessions]
          .sort((a, b) => b.scheduled_at.localeCompare(a.scheduled_at))
          .map((session) => (
            <div className="session-row" key={session.id} role="row">
              <time dateTime={session.scheduled_at} role="cell">
                {dateTime(session.scheduled_at)}
              </time>
              <div role="cell">
                <Link className="session-title" to={`/sessions/${session.id}`}>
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
    </section>
  );
}

export function ClassCalendar() {
  const { sessions } = useClass();
  return <CalendarView sessions={sessions} showClass={false} />;
}
