import { useState } from "react";
import type { FormEvent } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { api } from "../api/client";
import type { Model } from "../api/client";
import { useAllSessions } from "../hooks/useAllSessions";
import type { ClassSession } from "../hooks/useAllSessions";
import { classColor } from "../lib/classColor";
import { useAuth } from "../hooks/useAuth";
import { AppError, errorMessage } from "../lib/errors";
import { hourMinute, relativeDay } from "../lib/calendar";
import { EmptyState, ErrorNotice, Loading } from "../components/Feedback";
import { CopyField } from "../components/CopyField";
import { Dialog } from "../components/Dialog";
import { Icon } from "../components/Icon";
import { Trail } from "../components/Trail";

type Filter = "all" | "live" | "upcoming" | "ready";
const FILTERS: { id: Filter; label: string }[] = [
  { id: "all", label: "Tất cả" },
  { id: "live", label: "Đang phát" },
  { id: "upcoming", label: "Sắp có buổi" },
  { id: "ready", label: "Có bản ghi" },
];

function summarize(sessions: ClassSession[]) {
  const sorted = [...sessions].sort((a, b) =>
    a.scheduled_at.localeCompare(b.scheduled_at),
  );
  const live = sorted.find((s) => s.status.session_status === "LIVE");
  const upcoming = sorted.filter(
    (s) => s.status.session_status === "SCHEDULED",
  );
  const ready = sorted.filter((s) => s.status.processing_status === "READY");
  return { live, upcoming, ready, next: live ?? upcoming[0] };
}

function ClassCard({
  classroom,
  sessions,
}: {
  classroom: Model<"ClassOut">;
  sessions: ClassSession[];
}) {
  const { live, ready, next } = summarize(sessions);
  const href = `/classes/${classroom.id}`;
  return (
    <article className="course-card">
      <Link
        className={`course-cover class-color-${classColor(classroom.id)}`}
        to={href}
        tabIndex={-1}
        aria-hidden="true"
      >
        <span className="cover-title">{classroom.name}</span>
        <span className="cover-foot">
          {classroom.my_role === "teacher" ? "Bạn giảng dạy" : "Bạn tham gia"}
          {live && <span className="cover-live">Đang phát</span>}
        </span>
      </Link>
      <h2>
        <Link to={href}>{classroom.name}</Link>
      </h2>
      <ul className="card-stats" aria-label="Tổng quan lớp">
        <li>{sessions.length} buổi học</li>
        <li>{ready.length} bản ghi</li>
      </ul>
      {next && (
        <p className="card-next">
          <Icon name={next === live ? "broadcast" : "clock"} size={16} />
          <span>
            {next === live
              ? "Đang phát: "
              : `${relativeDay(next.scheduled_at)}, ${hourMinute(next.scheduled_at)}: `}
            <Link to={`/sessions/${next.id}`}>{next.title}</Link>
          </span>
        </p>
      )}
      {classroom.my_role === "teacher" && classroom.join_code && (
        <CopyField label="Mã lớp" value={classroom.join_code} />
      )}
    </article>
  );
}

/** So khớp không phân biệt hoa thường và dấu: "dien toan" khớp "Điện toán". */
function fold(text: string) {
  return text
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .replace(/đ/gi, "d")
    .toLocaleLowerCase("vi");
}

function initials(name: string) {
  return name
    .split(/[\s—-]+/)
    .filter((w) => /^\p{L}/u.test(w))
    .slice(0, 2)
    .map((w) => w[0])
    .join("")
    .toLocaleUpperCase("vi");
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
  const [filter, setFilter] = useState<Filter>("all");
  const [params] = useSearchParams();
  const query = params.get("q")?.trim() ?? "";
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
  const groups = new Map<string, ClassSession[]>();
  for (const s of data?.sessions ?? [])
    groups.set(s.class_id, [...(groups.get(s.class_id) ?? []), s]);
  const visible = (classes ?? []).filter((classroom) => {
    if (query && !fold(classroom.name).includes(fold(query))) return false;
    const info = summarize(groups.get(classroom.id) ?? []);
    if (filter === "live") return Boolean(info.live);
    if (filter === "upcoming") return info.upcoming.length > 0;
    if (filter === "ready") return info.ready.length > 0;
    return true;
  });
  return (
    <>
      <Trail items={[{ label: "Lớp học" }]} />
      <div className="catalog">
        <aside className="catalog-side" aria-labelledby="my-classes">
          <h2 id="my-classes" className="side-title">
            Lớp của tôi
          </h2>
          <ul className="side-tiles">
            {classes?.map((classroom) => (
              <li key={classroom.id}>
                <Link className="side-tile" to={`/classes/${classroom.id}`}>
                  <span
                    className={`tile-mark class-color-${classColor(classroom.id)}`}
                    aria-hidden="true"
                  >
                    {initials(classroom.name)}
                  </span>
                  <span className="tile-text">
                    <span className="tile-name">{classroom.name}</span>
                    <span className="tile-sub">
                      {classroom.my_role === "teacher"
                        ? "Giáo viên"
                        : "Sinh viên"}
                    </span>
                  </span>
                </Link>
              </li>
            ))}
            <li className="side-add">
              <button className="side-tile add" onClick={() => setOpen(true)}>
                <span className="tile-mark" aria-hidden="true">
                  <Icon name="plus" size={18} />
                </span>
                <span className="tile-text">
                  <span className="tile-name">{action}</span>
                  <span className="tile-sub">
                    {teacher
                      ? "Tạo lớp mới và nhận mã"
                      : "Nhập mã giáo viên gửi"}
                  </span>
                </span>
              </button>
            </li>
          </ul>
        </aside>
        <section className="catalog-main" aria-label="Danh sách lớp học">
          <div className="catalog-head">
            <h1>Lớp học</h1>
            <button className="button" onClick={() => setOpen(true)}>
              {action}
            </button>
          </div>
          <div className="chips" role="group" aria-label="Lọc lớp học">
            {FILTERS.map((item) => (
              <button
                key={item.id}
                className="chip"
                aria-pressed={filter === item.id}
                onClick={() => setFilter(item.id)}
              >
                {item.label}
              </button>
            ))}
          </div>
          <div className="catalog-tabs">
            <span className="catalog-tab">
              {teacher ? "Lớp bạn giảng dạy" : "Lớp bạn đã tham gia"}
            </span>
            <span className="catalog-count">
              {classes ? `${visible.length} lớp` : ""}
            </span>
          </div>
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
          {classes && classes.length > 0 && visible.length === 0 && (
            <EmptyState title="Không có lớp nào khớp.">
              <p className="small muted">Thử bỏ bộ lọc hoặc xóa ô tìm kiếm.</p>
            </EmptyState>
          )}
          <div className="course-grid">
            {visible.map((classroom) => (
              <ClassCard
                key={classroom.id}
                classroom={classroom}
                sessions={groups.get(classroom.id) ?? []}
              />
            ))}
          </div>
        </section>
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
