import { useState } from "react";
import type { FormEvent, ReactNode } from "react";
import { Link, Navigate, useLocation, useNavigate } from "react-router-dom";
import {
  confirmSignUp,
  resendSignUpCode,
  signIn,
  signUp,
} from "aws-amplify/auth";
import { useAuth } from "../hooks/useAuth";
import { AppError, errorMessage } from "../lib/errors";
import { Brand } from "../components/Layout";
import { ErrorNotice, Loading } from "../components/Feedback";

function AuthShell({
  title,
  intro,
  children,
}: {
  title: string;
  intro: string;
  children: ReactNode;
}) {
  return (
    <main className="auth-layout">
      <aside className="auth-story">
        <Brand />
        <div className="story-content">
          <span className="eyebrow">KHÔNG GIAN HỌC TẬP TRỰC TUYẾN</span>
          <h1>
            Lớp học luôn
            <br />ở ngay bên bạn.
          </h1>
          <p>
            Theo dõi bài giảng trực tiếp, trao đổi cùng lớp và tiếp nối việc học
            theo cách của bạn.
          </p>
          <div className="story-illustration" aria-hidden="true">
            <div className="mock-screen">
              <span className="mock-dot" /> Lớp học trực tiếp
              <div className="mock-board">
                <span>
                  Học cùng nhau.
                  <br />
                  <b>Tiến xa hơn.</b>
                </span>
                <div className="mock-bars">
                  <i />
                  <i />
                  <i />
                  <i />
                  <i />
                </div>
              </div>
              <span className="mock-caption">
                ● Kết nối với lớp học của bạn
              </span>
            </div>
            <div className="floating-note">✦ Một không gian, nhiều kết nối</div>
          </div>
        </div>
        <small>SyncStream · Đồng hành cùng mỗi buổi học</small>
      </aside>
      <section className="auth-form-area">
        <div className="mobile-brand">
          <Brand />
        </div>
        <div className="auth-card">
          <span className="eyebrow">CHÀO MỪNG ĐẾN SYNCSTREAM</span>
          <h2>{title}</h2>
          <p className="muted">{intro}</p>
          {children}
        </div>
        <p className="auth-footer">Dành cho giảng viên và sinh viên đại học</p>
      </section>
    </main>
  );
}

export function LoginPage() {
  const auth = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const from: unknown = (location.state as { from?: unknown } | null)?.from;
  const destination =
    typeof from === "string" &&
    /^\/(?:classes\/[^/]+|sessions\/[^/]+)?$/.test(from) &&
    !from.includes("\\")
      ? from
      : "/";
  if (auth.loading) return <Loading />;
  if (auth.user) return <Navigate to={destination} replace />;
  async function submit(event: FormEvent) {
    event.preventDefault();
    setError("");
    setBusy(true);
    try {
      const result = await signIn({
        username: email.trim(),
        password,
        options: { authFlowType: "USER_SRP_AUTH" },
      });
      if (result.nextStep.signInStep === "CONFIRM_SIGN_UP") {
        navigate("/confirm", { state: { email: email.trim() } });
        return;
      }
      if (!result.isSignedIn)
        throw new AppError(
          "Tài khoản yêu cầu thêm bước xác thực. Vui lòng liên hệ quản trị viên.",
        );
      await auth.refresh();
      navigate(destination, { replace: true });
    } catch (error) {
      if (error instanceof Error && error.name === "UserNotConfirmedException")
        navigate("/confirm", { state: { email: email.trim() } });
      else setError(errorMessage(error));
    } finally {
      setBusy(false);
    }
  }
  return (
    <AuthShell title="Đăng nhập" intro="Tiếp tục hành trình học tập của bạn.">
      <ErrorNotice message={error || auth.error} />
      <form onSubmit={(event) => void submit(event)} className="form-stack">
        <label>
          Email
          <input
            type="email"
            autoComplete="username"
            required
            maxLength={254}
            value={email}
            onChange={(event) => setEmail(event.target.value)}
            placeholder="ban@truong.edu.vn"
          />
        </label>
        <label>
          Mật khẩu
          <input
            type="password"
            autoComplete="current-password"
            required
            value={password}
            onChange={(event) => setPassword(event.target.value)}
            placeholder="Nhập mật khẩu của bạn"
          />
        </label>
        <button className="button full-width" disabled={busy}>
          {busy ? "Đang đăng nhập…" : "Đăng nhập →"}
        </button>
      </form>
      <p className="auth-link">
        Chưa có tài khoản? <Link to="/signup">Đăng ký</Link>
      </p>
      <p className="auth-link small">
        <Link to="/confirm">Xác nhận email đã đăng ký</Link>
      </p>
    </AuthShell>
  );
}

export function SignupPage() {
  const navigate = useNavigate();
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  async function submit(event: FormEvent) {
    event.preventDefault();
    setError("");
    setBusy(true);
    try {
      if (!name.trim()) throw new AppError("Vui lòng nhập họ tên.");
      const result = await signUp({
        username: email.trim(),
        password,
        options: { userAttributes: { name: name.trim(), email: email.trim() } },
      });
      navigate(result.isSignUpComplete ? "/login" : "/confirm", {
        state: { email: email.trim() },
      });
    } catch (error) {
      setError(errorMessage(error));
    } finally {
      setBusy(false);
    }
  }
  return (
    <AuthShell
      title="Tạo tài khoản"
      intro="Bắt đầu kết nối với lớp học của bạn."
    >
      <ErrorNotice message={error} />
      <form className="form-stack" onSubmit={(event) => void submit(event)}>
        <label>
          Họ tên
          <input
            autoComplete="name"
            required
            maxLength={200}
            value={name}
            onChange={(event) => setName(event.target.value)}
            placeholder="Nguyễn Minh Anh"
          />
        </label>
        <label>
          Email
          <input
            type="email"
            autoComplete="username"
            required
            maxLength={254}
            value={email}
            onChange={(event) => setEmail(event.target.value)}
            placeholder="ban@truong.edu.vn"
          />
        </label>
        <label>
          Mật khẩu
          <input
            type="password"
            autoComplete="new-password"
            aria-label="Mật khẩu"
            required
            minLength={8}
            pattern="(?=.*[a-z])(?=.*[0-9]).{8,}"
            aria-describedby="password-hint"
            value={password}
            onChange={(event) => setPassword(event.target.value)}
          />
          <span id="password-hint" className="field-hint">
            Ít nhất 8 ký tự, có chữ thường và số.
          </span>
        </label>
        <button className="button full-width" disabled={busy}>
          {busy ? "Đang tạo tài khoản…" : "Tạo tài khoản →"}
        </button>
      </form>
      <p className="small muted">
        Tài khoản mới là sinh viên. Quyền giảng viên do quản trị viên cấp.
      </p>
      <p className="auth-link">
        Đã có tài khoản? <Link to="/login">Đăng nhập</Link>
      </p>
    </AuthShell>
  );
}

export function ConfirmPage() {
  const location = useLocation();
  const [email, setEmail] = useState(
    (location.state as { email?: string } | null)?.email ?? "",
  );
  const [code, setCode] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const [confirmed, setConfirmed] = useState(false);
  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError("");
    setNotice("");
    try {
      await confirmSignUp({
        username: email.trim(),
        confirmationCode: code.trim(),
      });
      setConfirmed(true);
    } catch (error) {
      setError(errorMessage(error));
    } finally {
      setBusy(false);
    }
  }
  async function resend() {
    setBusy(true);
    setError("");
    setNotice("");
    try {
      await resendSignUpCode({ username: email.trim() });
      setNotice("Đã gửi mã mới. Hãy kiểm tra hộp thư và thư rác.");
    } catch (error) {
      setError(errorMessage(error));
    } finally {
      setBusy(false);
    }
  }
  return (
    <AuthShell
      title={confirmed ? "Email đã được xác nhận" : "Xác nhận email"}
      intro={
        confirmed
          ? "Tài khoản của bạn đã sẵn sàng."
          : "Nhập mã xác nhận được gửi đến email đăng ký."
      }
    >
      {confirmed ? (
        <Link className="button full-width" to="/login">
          Đến trang đăng nhập →
        </Link>
      ) : (
        <>
          <ErrorNotice message={error} />
          {notice && (
            <p className="notice success" role="status">
              {notice}
            </p>
          )}
          <form className="form-stack" onSubmit={(event) => void submit(event)}>
            <label>
              Email
              <input
                type="email"
                autoComplete="email"
                required
                value={email}
                onChange={(event) => setEmail(event.target.value)}
              />
            </label>
            <label>
              Mã xác nhận
              <input
                inputMode="numeric"
                autoComplete="one-time-code"
                required
                maxLength={10}
                value={code}
                onChange={(event) => setCode(event.target.value)}
                placeholder="Nhập mã trong email"
              />
            </label>
            <button className="button full-width" disabled={busy}>
              {busy ? "Đang xử lý…" : "Xác nhận email"}
            </button>
          </form>
          <p className="auth-link">
            Chưa nhận được mã?{" "}
            <button
              className="text-button"
              disabled={busy || !email.trim()}
              onClick={() => void resend()}
            >
              Gửi lại mã
            </button>
          </p>
        </>
      )}
      <p className="auth-link">
        <Link to="/login">← Quay lại đăng nhập</Link>
      </p>
    </AuthShell>
  );
}
