import { useCallback, useState } from "react";
import type { FormEvent } from "react";
import {
  Link,
  NavLink,
  Outlet,
  useNavigate,
  useOutletContext,
  useParams,
  useSearchParams,
} from "react-router-dom";
import { api } from "../api/client";
import type { Model } from "../api/client";
import { useAuth } from "../hooks/useAuth";
import { useResource } from "../hooks/useResource";
import type { ClassSession } from "../hooks/useAllSessions";
import { AppError, errorMessage } from "../lib/errors";
import { dateTime, timestamp, vietnamDateToIso } from "../lib/format";
import { hourMinute, relativeDay, weekLabel, weekStart } from "../lib/calendar";
import { CopyField } from "../components/CopyField";
import { EmptyState, ErrorNotice, Loading } from "../components/Feedback";
import { Dialog } from "../components/Dialog";
import { StatusBadge } from "../components/StatusBadges";
import { CalendarView } from "../components/CalendarView";
import { Icon } from "../components/Icon";
import type { IconName } from "../components/Icon";
import { Trail } from "../components/Trail";
import { ModuleBoard } from "../components/Modules";

type ClassContext = {
  classroom: Model<"ClassOut">;
  sessions: ClassSession[];
  teacher: boolean;
  openCreate: () => void;
};

export function useClass() {
  return useOutletContext<ClassContext>();
}

/** Khung trang lớp: tiêu đề, menu của lớp bên trái, nội dung bên phải. */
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
      <Trail
        items={[
          { label: "Lớp học", to: "/" },
          { label: data?.classroom.name || "Chi tiết lớp" },
        ]}
      />
      <ErrorNotice message={error} retry={retry} />
      {loading && <Loading>Đang tải lớp học…</Loading>}
      {data && context && (
        <>
          <div className="course-layout">
            <aside className="catalog-side">
              <h2 className="side-title">Mục của lớp</h2>
              <nav className="side-tiles" aria-label="Mục của lớp">
                {(
                  [
                    ["", "Trang chủ", "home", "Tổng quan và học phần"],
                    [
                      "/sessions",
                      "Buổi học",
                      "list",
                      "Danh sách và trạng thái",
                    ],
                    ["/calendar", "Lịch", "calendar", "Lịch tháng của lớp"],
                    ["/search", "Tìm kiếm", "search", "Tìm trong bản ghi lời"],
                  ] as [string, string, IconName, string][]
                ).map(([path, label, icon, sub]) => (
                  <NavLink
                    key={label}
                    end
                    className="side-tile"
                    to={`/classes/${id}${path}`}
                  >
                    <span className="tile-mark" aria-hidden="true">
                      <Icon name={icon} size={18} />
                    </span>
                    <span className="tile-text">
                      <span className="tile-name">{label}</span>
                      <span className="tile-sub">{sub}</span>
                    </span>
                  </NavLink>
                ))}
              </nav>
              {teacher && data.classroom.join_code && (
                <div className="class-join-code">
                  <CopyField label="Mã lớp" value={data.classroom.join_code} />
                  <p className="small muted">
                    Sinh viên nhập mã này để tham gia lớp.
                  </p>
                </div>
              )}
            </aside>
            <div className="course-main">
              <header className="catalog-head class-head">
                <h1>{data.classroom.name}</h1>
                {teacher && (
                  <button className="button" onClick={() => setOpen(true)}>
                    Tạo buổi học
                  </button>
                )}
              </header>
              <Outlet context={context} />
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

function itemKind(s: ClassSession): {
  icon: IconName;
  note?: string;
  cls: string;
} {
  if (s.status.session_status === "LIVE")
    return { icon: "broadcast", cls: "live" };
  if (s.status.session_status === "SCHEDULED")
    return { icon: "clock", cls: "scheduled" };
  if (s.status.processing_status === "READY")
    return { icon: "play", note: "Có tóm tắt và bản ghi lời", cls: "ready" };
  return { icon: "play", cls: "ended" };
}

function LatestRecording({ session }: { session: ClassSession }) {
  const load = useCallback(
    (signal: AbortSignal) => api.session(session.id, signal),
    [session.id],
  );
  const { data } = useResource(load);
  return (
    <article className="panel highlight-card">
      <h2 className="section-title">Bản ghi mới nhất</h2>
      <h3>
        <Link to={`/sessions/${session.id}`}>{session.title}</Link>
      </h3>
      <p className="small muted">
        {relativeDay(session.scheduled_at)}
        {data?.chapters && data.chapters.length > 0
          ? `, ${data.chapters.length} chương`
          : ""}
      </p>
      {data?.summary && <p className="summary-clamp">{data.summary}</p>}
      <Link className="button secondary compact" to={`/sessions/${session.id}`}>
        Xem nội dung buổi học
      </Link>
    </article>
  );
}

/**
 * Trang chủ của lớp: buổi đang phát, bản ghi mới nhất và học phần. Lớp đã có mục (Modules kiểu Canvas) thì hiện
 * các mục do giáo viên sắp; chưa có thì nhóm buổi học theo tuần. Giáo viên luôn thấy khu Modules để thêm mục.
 */
export function ClassHome() {
  const { classroom, sessions, teacher } = useClass();
  const load = useCallback(
    (signal: AbortSignal) => api.modules(classroom.id, signal),
    [classroom.id],
  );
  const modules = useResource(load);
  const live = sessions.find((s) => s.status.session_status === "LIVE");
  const latestReady = [...sessions]
    .filter((s) => s.status.processing_status === "READY")
    .sort((a, b) => b.scheduled_at.localeCompare(a.scheduled_at))[0];
  const hasModules = (modules.data?.length ?? 0) > 0;
  const weekly = sessions.length ? (
    <WeeklySessions sessions={sessions} />
  ) : (
    <NoSessions />
  );
  return (
    <div className="class-home">
      {live && (
        <section className="live-banner" aria-label="Buổi học đang phát">
          <div>
            <span className="badge live">Đang phát</span>
            <h2>{live.title}</h2>
            <p className="small">Bắt đầu lúc {hourMinute(live.scheduled_at)}</p>
          </div>
          <Link className="button" to={`/sessions/${live.id}`}>
            Vào phòng học
          </Link>
        </section>
      )}
      {latestReady && <LatestRecording session={latestReady} />}
      <ErrorNotice message={modules.error} retry={modules.retry} />
      {modules.loading && <Loading>Đang tải học phần…</Loading>}
      {modules.data &&
        (hasModules || teacher ? (
          <ModuleBoard
            classId={classroom.id}
            teacher={teacher}
            sessions={sessions}
            modules={modules.data}
            empty={
              <>
                <p className="small muted modules-hint">
                  Lớp chưa có mục nào. Thêm mục để tự sắp tài liệu, buổi học và
                  bài tập; trong lúc chưa có, học sinh thấy các buổi học nhóm
                  theo tuần như dưới đây.
                </p>
                {weekly}
              </>
            }
          />
        ) : (
          weekly
        ))}
    </div>
  );
}

/** Học phần tự động khi lớp chưa có mục: các buổi học nhóm theo tuần. */
function WeeklySessions({ sessions }: { sessions: ClassSession[] }) {
  const weeks = new Map<string, ClassSession[]>();
  for (const s of [...sessions].sort((a, b) =>
    a.scheduled_at.localeCompare(b.scheduled_at),
  )) {
    const key = weekStart(s.scheduled_at);
    weeks.set(key, [...(weeks.get(key) ?? []), s]);
  }
  const thisWeek = weekStart(new Date());
  return (
    <section aria-labelledby="weeks-heading">
      <h2 id="weeks-heading" className="section-title">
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
                    <span className={`module-icon ${kind.cls}`}>
                      <Icon name={kind.icon} size={18} />
                    </span>
                    <div>
                      <Link to={`/sessions/${s.id}`}>{s.title}</Link>
                      <span className="small muted">
                        {relativeDay(s.scheduled_at)} lúc{" "}
                        {hourMinute(s.scheduled_at)}
                        {kind.note && <>. {kind.note}</>}
                      </span>
                    </div>
                    <StatusBadge status={s.status} />
                  </li>
                );
              })}
            </ul>
          </details>
        ))}
      </div>
    </section>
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
                <StatusBadge status={session.status} />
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

/** Đoạn trích từ API có từ khóa bọc trong <b>…</b>: tách thành chữ thường và <mark>, không chèn HTML thô. */
function Snippet({ text }: { text: string }) {
  return (
    <>
      {text
        .split(/(<b>.*?<\/b>)/g)
        .filter(Boolean)
        .map((part, i) =>
          part.startsWith("<b>") ? (
            <mark key={i}>{part.slice(3, -4)}</mark>
          ) : (
            <span key={i}>{part}</span>
          ),
        )}
    </>
  );
}

/** Tìm từ khóa trong bản ghi lời các buổi của lớp (FR-13); bấm kết quả thì mở buổi ở đúng mốc thời gian. */
export function ClassSearch() {
  const { classroom } = useClass();
  const [params, setParams] = useSearchParams();
  const q = params.get("q") ?? "";
  const [value, setValue] = useState(q);
  const load = useCallback(
    (signal: AbortSignal) =>
      q.trim().length >= 2
        ? api.search(classroom.id, q.trim(), signal)
        : Promise.resolve(undefined),
    [classroom.id, q],
  );
  const { data, error, loading, retry } = useResource(load);
  return (
    <section aria-labelledby="search-heading">
      <h2 id="search-heading" className="section-title">
        Tìm trong bản ghi lời
      </h2>
      <form
        className="search-form"
        role="search"
        aria-label="Tìm trong bản ghi lời"
        onSubmit={(event) => {
          event.preventDefault();
          setParams(value.trim() ? { q: value.trim() } : {});
        }}
      >
        <label className="sr-only" htmlFor="transcript-search">
          Từ khóa
        </label>
        <input
          id="transcript-search"
          type="search"
          minLength={2}
          maxLength={100}
          value={value}
          onChange={(event) => setValue(event.target.value)}
          placeholder="Ví dụ: cân bằng tải"
        />
        <button className="button">Tìm</button>
      </form>
      <ErrorNotice message={error} retry={retry} />
      {loading && <Loading>Đang tìm và đọc bản ghi lời…</Loading>}
      {data && data.hits.length === 0 && data.moments.length === 0 && (
        <EmptyState title={`Không thấy "${data.q}" trong bản ghi lời.`}>
          <p className="small muted">
            Thử từ khác. Chỉ tìm được trong các buổi đã có bản ghi lời.
          </p>
        </EmptyState>
      )}
      {data && data.moments.length > 0 && (
        <ol className="search-moments" aria-label="Đoạn bài giảng liên quan">
          {data.moments.map((moment) => (
            <li key={`${moment.session_id}-${moment.chunk_nos[0]}`}>
              <Link
                className="search-moment"
                to={`/sessions/${moment.session_id}?t=${Math.floor(moment.start_s)}`}
              >
                <span className="search-hit-head">
                  <span>{moment.session_title}</span>
                  <span className="timecode">
                    {timestamp(moment.start_s)} – {timestamp(moment.end_s)}
                  </span>
                </span>
                <strong className="search-moment-title">{moment.title}</strong>
                <span className="search-hit-text">{moment.explanation}</span>
              </Link>
            </li>
          ))}
        </ol>
      )}
      {data && data.moments.length === 0 && data.hits.length > 0 && (
        <p className="small muted search-note">
          {data.ai_status === "unavailable"
            ? "Chưa tóm được các đoạn liên quan, dưới đây là các đoạn có chứa từ khóa."
            : `Không thấy đoạn nào giảng kỹ về "${data.q}", dưới đây là các đoạn có nhắc tới.`}
        </p>
      )}
      {data && data.hits.length > 0 && (
        <details className="search-all" open={data.moments.length === 0}>
          <summary>Tất cả đoạn khớp chữ ({data.hits.length})</summary>
          <ol className="search-hits" aria-label="Kết quả tìm kiếm">
            {data.hits.map((hit) => (
              <li key={`${hit.session_id}-${hit.chunk_no}`}>
                <Link
                  className="search-hit"
                  to={`/sessions/${hit.session_id}?t=${Math.floor(hit.start_s)}`}
                >
                  <span className="search-hit-head">
                    <strong>{hit.session_title}</strong>
                    <span className="timecode">{timestamp(hit.start_s)}</span>
                  </span>
                  <span className="search-hit-text">
                    <Snippet text={hit.snippet} />
                  </span>
                </Link>
              </li>
            ))}
          </ol>
        </details>
      )}
    </section>
  );
}
