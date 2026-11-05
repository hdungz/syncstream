import { useState } from "react";
import { Link, Navigate, Outlet, useLocation } from "react-router-dom";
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
      Sync<span>Stream</span>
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
  return (
    <>
      <a className="skip-link" href="#main-content">
        Đến nội dung chính
      </a>
      <header className="site-header">
        <div className="header-inner">
          <Brand />
          <nav aria-label="Điều hướng chính">
            <Link className="nav-link" to="/">
              Lớp của tôi
            </Link>
          </nav>
          <div className="account">
            <span className="avatar" aria-hidden="true">
              {auth.user.name.charAt(0).toLocaleUpperCase("vi")}
            </span>
            <div className="account-info">
              <strong>{auth.user.name}</strong>
              <span>
                {auth.user.role === "teacher" ? "Giảng viên" : "Sinh viên"}
              </span>
            </div>
            <button
              className="text-button"
              disabled={busy}
              onClick={() => void logout()}
            >
              {busy ? "Đang thoát…" : "Đăng xuất"}
            </button>
          </div>
        </div>
      </header>
      <main id="main-content" className="container">
        <ErrorNotice message={error} />
        <Outlet />
      </main>
      <footer className="site-footer">
        <span>SyncStream</span>
        <span>Kết nối tri thức, tiếp nối bài học.</span>
        <span>Giờ Việt Nam · UTC+7</span>
      </footer>
    </>
  );
}
