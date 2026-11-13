import { useState } from "react";
import { Link, NavLink, Navigate, Outlet, useLocation } from "react-router-dom";
import { useAuth } from "../hooks/useAuth";
import { errorMessage } from "../lib/errors";
import { ErrorNotice, Loading } from "./Feedback";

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
        <Brand />
        <nav className="app-breadcrumb" aria-label="Vị trí hiện tại">
          <Link to="/">Bảng điều khiển</Link>
          {location.pathname.startsWith("/classes/") && <span>/ Lớp học</span>}
          {location.pathname === "/calendar" && <span>/ Lịch học</span>}
          {sessionPage && <span>/ Buổi học</span>}
        </nav>
        <div className="account">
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
          <button
            className="button ghost compact"
            disabled={busy}
            onClick={() => void logout()}
          >
            {busy ? "Đang thoát…" : "Đăng xuất"}
          </button>
        </div>
      </header>
      <div className="app-body">
        <nav className="global-nav" aria-label="Điều hướng chính">
          <NavLink end to="/">
            <span className="nav-icon" aria-hidden="true">
              ▦
            </span>
            <span>Bảng điều khiển</span>
          </NavLink>
          <NavLink to="/calendar">
            <span className="nav-icon" aria-hidden="true">
              ▤
            </span>
            <span>Lịch</span>
          </NavLink>
        </nav>
        <main
          id="main-content"
          className={sessionPage ? "session-container" : "container"}
        >
          <ErrorNotice message={error} />
          <Outlet />
        </main>
      </div>
    </>
  );
}
