import { useState } from "react";
import {
  Link,
  NavLink,
  Navigate,
  Outlet,
  useLocation,
  useNavigate,
  useSearchParams,
} from "react-router-dom";
import { useAuth } from "../hooks/useAuth";
import { errorMessage } from "../lib/errors";
import { ErrorNotice, Loading } from "./Feedback";
import { Icon } from "./Icon";

export function Brand() {
  return (
    <Link className="brand" to="/" aria-label="SyncStream — Trang chủ">
      <span className="brand-mark" aria-hidden="true">
        <i />
        <i />
        <i />
      </span>
      <span>SyncStream</span>
    </Link>
  );
}

/** Ô tìm lớp trên header: gõ là lọc ngay danh sách lớp ở trang chủ (tham số ?q=). */
function ClassSearch() {
  const navigate = useNavigate();
  const location = useLocation();
  const [params] = useSearchParams();
  const value = location.pathname === "/" ? (params.get("q") ?? "") : "";
  return (
    <form
      className="top-search"
      role="search"
      onSubmit={(event) => event.preventDefault()}
    >
      <Icon name="search" size={18} />
      <input
        type="search"
        aria-label="Tìm lớp học"
        placeholder="Tìm lớp học"
        value={value}
        onChange={(event) => {
          const q = event.target.value;
          navigate(q ? `/?q=${encodeURIComponent(q)}` : "/", {
            replace: location.pathname === "/",
          });
        }}
      />
    </form>
  );
}

export function ProtectedLayout() {
  const auth = useAuth();
  const location = useLocation();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  if (auth.loading) return <Loading>Đang kiểm tra đăng nhập…</Loading>;
  if (!auth.user)
    return <Navigate to="/login" state={{ from: location.pathname }} replace />;
  async function logout() {
    setBusy(true);
    try {
      await auth.logout();
    } catch (error) {
      setError(errorMessage(error));
    } finally {
      setBusy(false);
    }
  }
  const sessionPage = location.pathname.startsWith("/sessions/");
  return (
    <>
      <a className="skip-link" href="#main-content">
        Đến nội dung chính
      </a>
      <header className="site-header">
        <div className="site-header-inner">
          <Brand />
          <ClassSearch />
          <nav className="top-nav" aria-label="Điều hướng chính">
            <NavLink
              to="/"
              className={() =>
                location.pathname === "/" ||
                location.pathname.startsWith("/classes/") ||
                sessionPage
                  ? "active"
                  : ""
              }
            >
              <Icon name="classes" size={18} />
              Lớp học
            </NavLink>
            <NavLink to="/calendar">
              <Icon name="calendar" size={18} />
              Lịch học
            </NavLink>
          </nav>
          <div className="account">
            {import.meta.env.DEV && import.meta.env.VITE_MOCK === "1" && (
              <label className="account-switch">
                Xem thử
                <select
                  aria-label="Vai trò xem thử"
                  value={auth.user.role}
                  onChange={(event) => {
                    const role =
                      event.target.value === "teacher" ? "teacher" : "student";
                    void import("../mock/fixtures").then((mock) =>
                      mock.switchRole(role),
                    );
                  }}
                >
                  <option value="teacher">Giáo viên</option>
                  <option value="student">Sinh viên</option>
                </select>
              </label>
            )}
            <span className="avatar" aria-hidden="true">
              {auth.user.name
                .split(" ")
                .slice(-2)
                .map((part) => part[0])
                .join("")
                .toLocaleUpperCase("vi")}
            </span>
            <div className="account-info">
              <strong>{auth.user.name}</strong>
              <span>
                {auth.user.role === "teacher" ? "Giáo viên" : "Sinh viên"}
              </span>
            </div>
            <button
              className="button ghost compact"
              disabled={busy}
              onClick={() => void logout()}
            >
              {busy ? "Đang thoát…" : "Đăng xuất"}
            </button>
          </div>
        </div>
      </header>
      <main
        id="main-content"
        className={sessionPage ? "session-container" : "container"}
      >
        <ErrorNotice message={error} />
        <Outlet />
      </main>
    </>
  );
}
