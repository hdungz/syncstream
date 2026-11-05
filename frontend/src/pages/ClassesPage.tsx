import { useState } from "react";
import type { FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api } from "../api/client";
import { useAuth } from "../hooks/useAuth";
import { useResource } from "../hooks/useResource";
import { AppError, errorMessage } from "../lib/errors";
import { EmptyState, ErrorNotice, Loading } from "../components/Feedback";
import { CopyField } from "../components/CopyField";

export function ClassesPage() {
  const { user } = useAuth();
  const { data: classes, error, loading, retry } = useResource(api.classes);
  const navigate = useNavigate();
  const [value, setValue] = useState("");
  const [formError, setFormError] = useState("");
  const [busy, setBusy] = useState(false);
  const teacher = user?.role === "teacher";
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
          <span className="eyebrow">KHÔNG GIAN CỦA BẠN</span>
          <h1>Lớp của tôi</h1>
          <p className="muted">
            Xin chào {user?.name}. Sẵn sàng cho buổi học tiếp theo?
          </p>
        </div>
        <span className="count-pill">{classes?.length ?? "—"} lớp học</span>
      </div>
      <div className="dashboard-grid">
        <section aria-labelledby="classes-heading">
          <div className="section-heading">
            <h2 id="classes-heading">Danh sách lớp học</h2>
            <span className="muted small">Học tập & kết nối</span>
          </div>
          <ErrorNotice message={error} retry={retry} />
          {loading && <Loading>Đang tải lớp học…</Loading>}
          {classes?.length === 0 && (
            <div className="panel">
              <EmptyState title="Lớp học đầu tiên đang chờ bạn">
                {teacher
                  ? "Tạo một lớp học để bắt đầu tổ chức bài giảng trực tiếp."
                  : "Nhập mã lớp do giảng viên cung cấp để tham gia."}
              </EmptyState>
            </div>
          )}
          <div className="class-grid">
            {classes?.map((classroom, index) => (
              <article className="class-card" key={classroom.id}>
                <div
                  className={`class-card-art art-${index % 3}`}
                  aria-hidden="true"
                >
                  <span>0{index + 1}</span>
                  <div className="art-orbit" />
                  <div className="art-square" />
                </div>
                <div className="class-card-body">
                  <span className="eyebrow">
                    {classroom.my_role === "teacher"
                      ? "LỚP BẠN GIẢNG DẠY"
                      : "LỚP ĐÃ THAM GIA"}
                  </span>
                  <h3>
                    <Link to={`/classes/${classroom.id}`}>
                      {classroom.name}
                    </Link>
                  </h3>
                  {classroom.my_role === "teacher" && classroom.join_code && (
                    <CopyField
                      label="Mã tham gia"
                      value={classroom.join_code}
                    />
                  )}
                  <Link className="card-link" to={`/classes/${classroom.id}`}>
                    Vào lớp học <span aria-hidden="true">↗</span>
                  </Link>
                </div>
              </article>
            ))}
          </div>
        </section>
        <aside className="sidebar">
          <div className="panel action-panel">
            <span className="action-icon" aria-hidden="true">
              {teacher ? "+" : "↗"}
            </span>
            <h2>{teacher ? "Tạo lớp học mới" : "Tham gia lớp học"}</h2>
            <p className="muted">
              {teacher
                ? "Một không gian riêng cho bài giảng và sinh viên của bạn."
                : "Kết nối với lớp bằng mã tham gia từ giảng viên."}
            </p>
            <ErrorNotice message={formError} />
            <form
              className="form-stack"
              onSubmit={(event) => void submit(event)}
            >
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
                    teacher ? "Ví dụ: Điện toán đám mây" : "Ví dụ: K7Q2XM"
                  }
                />
              </label>
              <button className="button full-width" disabled={busy}>
                {busy
                  ? "Đang xử lý…"
                  : teacher
                    ? "Tạo lớp học"
                    : "Tham gia lớp"}
              </button>
            </form>
          </div>
          <div className="tip-card">
            <span className="eyebrow">CÙNG HỌC HIỆU QUẢ HƠN</span>
            <p>
              Bài giảng trực tiếp, trao đổi tức thì — tất cả trong một không
              gian.
            </p>
          </div>
        </aside>
      </div>
    </>
  );
}
