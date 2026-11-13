import { Link } from "react-router-dom";
import type { ClassSession } from "../hooks/useAllSessions";
import { dayKey, hourMinute, relativeDay } from "../lib/calendar";
import { classColor } from "../lib/classColor";

const UPCOMING_DAYS = 14;
const LIMIT = 5;

function Item({
  session,
  showClass,
  note,
}: {
  session: ClassSession;
  showClass: boolean;
  note: string;
}) {
  return (
    <li className={`todo-item class-color-${classColor(session.class_id)}`}>
      <Link to={`/sessions/${session.id}`}>{session.title}</Link>
      <span className="small muted">
        {showClass && <>{session.classroom.name} · </>}
        {note}
      </span>
    </li>
  );
}

/** Cột "Việc cần làm": buổi đang phát, buổi sắp tới và bản ghi mới có nội dung AI. */
export function UpcomingPanel({
  sessions,
  showClass = true,
  now = new Date(),
}: {
  sessions: ClassSession[];
  showClass?: boolean;
  now?: Date;
}) {
  const nowIso = now.toISOString();
  const horizon = new Date(
    now.getTime() + UPCOMING_DAYS * 86_400_000,
  ).toISOString();
  const live = sessions.filter((s) => s.status.session_status === "LIVE");
  const upcoming = sessions
    .filter(
      (s) =>
        s.status.session_status === "SCHEDULED" &&
        dayKey(s.scheduled_at) >= dayKey(now) &&
        s.scheduled_at <= horizon,
    )
    .sort((a, b) => a.scheduled_at.localeCompare(b.scheduled_at))
    .slice(0, LIMIT);
  const recent = sessions
    .filter((s) => s.status.processing_status === "READY")
    .sort((a, b) => b.scheduled_at.localeCompare(a.scheduled_at))
    .slice(0, 3);
  const empty = !live.length && !upcoming.length && !recent.length;
  return (
    <aside className="todo-panel" aria-label="Việc cần làm">
      <h2>Việc cần làm</h2>
      {empty && <p className="small muted">Không có việc nào sắp tới.</p>}
      {live.length > 0 && (
        <section>
          <h3>
            <span className="live-dot" aria-hidden="true" /> Đang phát
          </h3>
          <ul>
            {live.map((s) => (
              <Item
                key={s.id}
                session={s}
                showClass={showClass}
                note="Vào lớp ngay"
              />
            ))}
          </ul>
        </section>
      )}
      {upcoming.length > 0 && (
        <section>
          <h3>Sắp diễn ra</h3>
          <ul>
            {upcoming.map((s) => (
              <Item
                key={s.id}
                session={s}
                showClass={showClass}
                note={`${relativeDay(s.scheduled_at, now)} · ${hourMinute(s.scheduled_at)}${
                  s.scheduled_at < nowIso ? " · đã quá giờ" : ""
                }`}
              />
            ))}
          </ul>
        </section>
      )}
      {recent.length > 0 && (
        <section>
          <h3>Bản ghi mới</h3>
          <ul>
            {recent.map((s) => (
              <Item
                key={s.id}
                session={s}
                showClass={showClass}
                note={`${relativeDay(s.scheduled_at, now)} · có tóm tắt và bản ghi lời`}
              />
            ))}
          </ul>
        </section>
      )}
    </aside>
  );
}
