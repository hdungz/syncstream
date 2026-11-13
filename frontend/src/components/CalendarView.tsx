import { useState } from "react";
import { Link } from "react-router-dom";
import type { ClassSession } from "../hooks/useAllSessions";
import {
  WEEKDAYS,
  currentMonth,
  dayKey,
  hourMinute,
  inMonth,
  monthGrid,
  monthLabel,
  relativeDay,
  shiftMonth,
} from "../lib/calendar";
import { classColor } from "../lib/classColor";

function eventClass(session: ClassSession) {
  const s = session.status;
  if (s.session_status === "LIVE") return "live";
  if (s.session_status === "SCHEDULED") return "scheduled";
  return s.processing_status === "READY" ? "ready" : "ended";
}

/** Lịch tháng (thứ Hai đầu tuần, giờ Việt Nam); trên màn hình hẹp chuyển thành danh sách theo ngày. */
export function CalendarView({
  sessions,
  showClass = true,
  now = new Date(),
}: {
  sessions: ClassSession[];
  showClass?: boolean;
  now?: Date;
}) {
  const [view, setView] = useState(() => currentMonth(now));
  const today = dayKey(now);
  const byDay = new Map<string, ClassSession[]>();
  for (const s of [...sessions].sort((a, b) =>
    a.scheduled_at.localeCompare(b.scheduled_at),
  )) {
    const key = dayKey(s.scheduled_at);
    byDay.set(key, [...(byDay.get(key) ?? []), s]);
  }
  const weeks = monthGrid(view.year, view.month);
  const monthDays = weeks
    .flat()
    .filter((k) => inMonth(k, view.year, view.month) && byDay.has(k));
  const classes = [
    ...new Map(sessions.map((s) => [s.class_id, s.classroom])).values(),
  ];
  return (
    <section className="calendar" aria-label="Lịch học">
      <header className="calendar-toolbar">
        <h2 aria-live="polite">{monthLabel(view.year, view.month)}</h2>
        <div className="calendar-nav">
          <button
            className="button secondary compact"
            onClick={() => setView(currentMonth(now))}
          >
            Hôm nay
          </button>
          <button
            className="button ghost compact"
            aria-label="Tháng trước"
            onClick={() => setView((v) => shiftMonth(v.year, v.month, -1))}
          >
            ‹
          </button>
          <button
            className="button ghost compact"
            aria-label="Tháng sau"
            onClick={() => setView((v) => shiftMonth(v.year, v.month, 1))}
          >
            ›
          </button>
        </div>
      </header>
      {showClass && classes.length > 1 && (
        <ul className="calendar-legend" aria-label="Chú thích màu lớp">
          {classes.map((c) => (
            <li key={c.id} className={`class-color-${classColor(c.id)}`}>
              <span className="legend-swatch" aria-hidden="true" />
              {c.name}
            </li>
          ))}
        </ul>
      )}
      <div
        className="calendar-grid"
        role="grid"
        aria-label={monthLabel(view.year, view.month)}
      >
        <div className="calendar-row calendar-head" role="row">
          {WEEKDAYS.map((d) => (
            <span key={d} role="columnheader">
              {d}
            </span>
          ))}
        </div>
        {weeks.map((week) => (
          <div className="calendar-row" role="row" key={week[0]}>
            {week.map((key) => (
              <div
                key={key}
                role="gridcell"
                className={[
                  "calendar-day",
                  inMonth(key, view.year, view.month) ? "" : "outside",
                  key === today ? "today" : "",
                ].join(" ")}
              >
                <span className="calendar-date">
                  {Number(key.slice(8, 10))}
                </span>
                {(byDay.get(key) ?? []).map((s) => (
                  <Link
                    key={s.id}
                    to={`/sessions/${s.id}`}
                    className={`calendar-event ${eventClass(s)} class-color-${classColor(s.class_id)}`}
                    title={`${hourMinute(s.scheduled_at)} · ${s.title}${showClass ? ` · ${s.classroom.name}` : ""}`}
                  >
                    <span className="event-time">
                      {hourMinute(s.scheduled_at)}
                    </span>{" "}
                    {s.title}
                  </Link>
                ))}
              </div>
            ))}
          </div>
        ))}
      </div>
      <ol className="calendar-agenda" aria-label="Lịch dạng danh sách">
        {monthDays.length === 0 && (
          <li className="muted small">Không có buổi học trong tháng này.</li>
        )}
        {monthDays.map((key) => (
          <li key={key}>
            <h3>{relativeDay(byDay.get(key)![0].scheduled_at, now)}</h3>
            <ul>
              {byDay.get(key)!.map((s) => (
                <li
                  key={s.id}
                  className={`class-color-${classColor(s.class_id)}`}
                >
                  <span className="event-time">
                    {hourMinute(s.scheduled_at)}
                  </span>
                  <Link to={`/sessions/${s.id}`}>{s.title}</Link>
                  {showClass && (
                    <span className="small muted">{s.classroom.name}</span>
                  )}
                </li>
              ))}
            </ul>
          </li>
        ))}
      </ol>
    </section>
  );
}
