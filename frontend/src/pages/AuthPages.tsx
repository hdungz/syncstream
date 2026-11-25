import { useState } from "react";
import type { FormEvent, ReactNode } from "react";
import { Link, Navigate, useLocation, useNavigate } from "react-router-dom";
import {
  confirmResetPassword,
  confirmSignIn,
  confirmSignUp,
  resendSignUpCode,
  resetPassword,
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
      <section className="auth-card" aria-labelledby="auth-title">
        <Brand />
        <h1 id="auth-title">{title}</h1>
        <p className="muted">{intro}</p>
        {children}
      </section>
    </main>
  );
}

/** Ô mật khẩu mới theo chính sách của user pool (8 ký tự, có chữ thường và số). */
function NewPasswordField({
  label = "Mật khẩu mới",
  value,
  onChange,
}: {
  label?: string;
  value: string;
  onChange: (value: string) => void;
}) {
  return (
    <label>
      {label}
      <input
        type="password"
        autoComplete="new-password"
        aria-label={label}
        required
        minLength={8}
        pattern="(?=.*[a-z])(?=.*[0-9]).{8,}"
        aria-describedby="password-hint"
        value={value}
        onChange={(event) => onChange(event.target.value)}
      />
      <span id="password-hint" className="field-hint">
        Ít nhất 8 ký tự, có chữ thường và số.
      </span>
    </label>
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
  // Tài khoản do quản trị viên tạo trên Cognito phải đặt mật khẩu mới ở lần đăng nhập đầu.
  const [newPasswordRequired, setNewPasswordRequired] = useState(false);
  const [newPassword, setNewPassword] = useState("");
  const from: unknown = (location.state as { from?: unknown } | null)?.from;
  const destination =
    typeof from === "string" &&
    /^\/(?:classes\/[^/]+|sessions\/[^/]+)?$/.test(from) &&
    !from.includes("\\")
      ? from
      : "/";
  if (auth.loading) return <Loading />;
  if (auth.user && !(import.meta.env.DEV && import.meta.env.VITE_MOCK === "1"))
    return <Navigate to={destination} replace />;
  async function submit(event: FormEvent) {
    event.preventDefault();
    setError("");
    setBusy(true);
    try {
      if (import.meta.env.DEV && import.meta.env.VITE_MOCK === "1") {
        const mock = await import("../mock/fixtures");
        mock.login();
        await auth.refresh();
        navigate(destination, { replace: true });
        return;
      }
      const result = await signIn({
        username: email.trim(),
        password,
        options: { authFlowType: "USER_SRP_AUTH" },
      });
      if (result.nextStep.signInStep === "CONFIRM_SIGN_UP") {
        navigate("/confirm", { state: { email: email.trim() } });
        return;
      }
      if (result.nextStep.signInStep === "RESET_PASSWORD") {
        navigate("/forgot", { state: { email: email.trim(), required: true } });
        return;
      }
      if (
        result.nextStep.signInStep ===
        "CONFIRM_SIGN_IN_WITH_NEW_PASSWORD_REQUIRED"
      ) {
        setNewPasswordRequired(true);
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
  async function submitNewPassword(event: FormEvent) {
    event.preventDefault();
    setError("");
    setBusy(true);
    try {
      const result = await confirmSignIn({ challengeResponse: newPassword });
      if (!result.isSignedIn)
        throw new AppError(
          "Tài khoản yêu cầu thêm bước xác thực. Vui lòng liên hệ quản trị viên.",
        );
      await auth.refresh();
      navigate(destination, { replace: true });
    } catch (error) {
      setError(errorMessage(error));
    } finally {
      setBusy(false);
    }
  }
  if (newPasswordRequired)
    return (
      <AuthShell
        title="Đặt mật khẩu mới"
        intro="Đây là lần đăng nhập đầu tiên. Hãy đặt mật khẩu của riêng bạn."
      >
        <ErrorNotice message={error} />
        <form
          onSubmit={(event) => void submitNewPassword(event)}
          className="form-stack"
        >
          <NewPasswordField value={newPassword} onChange={setNewPassword} />
          <button className="button full-width" disabled={busy}>
            {busy ? "Đang lưu…" : "Lưu mật khẩu và đăng nhập"}
          </button>
        </form>
      </AuthShell>
    );
  return (
    <AuthShell
      title="Đăng nhập"
      intro="Sử dụng tài khoản của bạn để vào lớp học."
    >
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
          {busy ? "Đang đăng nhập…" : "Đăng nhập"}
        </button>
      </form>
      <p className="auth-link small">
        <Link to="/forgot" state={{ email: email.trim() }}>
          Quên mật khẩu?
        </Link>
      </p>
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
      if (import.meta.env.DEV && import.meta.env.VITE_MOCK === "1") {
        navigate("/confirm", { state: { email: email.trim() } });
        return;
      }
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
      intro="Nhập thông tin để đăng ký tài khoản."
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
        <NewPasswordField
          label="Mật khẩu"
          value={password}
          onChange={setPassword}
        />
        <button className="button full-width" disabled={busy}>
          {busy ? "Đang tạo tài khoản…" : "Tạo tài khoản"}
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
      if (import.meta.env.DEV && import.meta.env.VITE_MOCK === "1") {
        setConfirmed(true);
        return;
      }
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
      if (!(import.meta.env.DEV && import.meta.env.VITE_MOCK === "1"))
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
          Đến trang đăng nhập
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

/**
 * Quên mật khẩu: Cognito gửi mã về email đã xác nhận (AccountRecovery.EMAIL_ONLY), người dùng nhập mã và
 * mật khẩu mới. Không báo email có tồn tại hay không, để trang này không dùng được để dò tài khoản.
 */
export function ForgotPasswordPage() {
  const location = useLocation();
  const state = location.state as { email?: string; required?: boolean } | null;
  const [email, setEmail] = useState(state?.email ?? "");
  const [step, setStep] = useState<"email" | "code" | "done">("email");
  const [code, setCode] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const mock = import.meta.env.DEV && import.meta.env.VITE_MOCK === "1";

  async function sendCode() {
    setBusy(true);
    setError("");
    setNotice("");
    try {
      if (!mock) {
        try {
          const result = await resetPassword({ username: email.trim() });
          if (result.nextStep.resetPasswordStep === "DONE") {
            setStep("done");
            return;
          }
        } catch (error) {
          if (!(
            error instanceof Error && error.name === "UserNotFoundException"
          ))
            throw error;
        }
      }
      setStep("code");
      setNotice(
        "Nếu email này đã đăng ký, mã đặt lại mật khẩu đã được gửi. Hãy kiểm tra hộp thư và thư rác.",
      );
    } catch (error) {
      setError(errorMessage(error));
    } finally {
      setBusy(false);
    }
  }
  async function submitEmail(event: FormEvent) {
    event.preventDefault();
    await sendCode();
  }
  async function submitCode(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError("");
    setNotice("");
    try {
      if (!mock)
        await confirmResetPassword({
          username: email.trim(),
          confirmationCode: code.trim(),
          newPassword: password,
        });
      setStep("done");
    } catch (error) {
      setError(errorMessage(error));
    } finally {
      setBusy(false);
    }
  }
  const intro = {
    email: state?.required
      ? "Tài khoản của bạn cần đặt lại mật khẩu. Nhập email để nhận mã."
      : "Nhập email đã đăng ký, chúng tôi sẽ gửi mã để đặt mật khẩu mới.",
    code: "Nhập mã trong email và mật khẩu mới.",
    done: "Hãy đăng nhập bằng mật khẩu mới.",
  }[step];
  return (
    <AuthShell
      title={step === "done" ? "Đã đổi mật khẩu" : "Quên mật khẩu"}
      intro={intro}
    >
      {step === "done" ? (
        <Link className="button full-width" to="/login">
          Đến trang đăng nhập
        </Link>
      ) : (
        <>
          <ErrorNotice message={error} />
          {notice && (
            <p className="notice success" role="status">
              {notice}
            </p>
          )}
          {step === "email" ? (
            <form
              className="form-stack"
              onSubmit={(event) => void submitEmail(event)}
            >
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
              <button className="button full-width" disabled={busy}>
                {busy ? "Đang gửi…" : "Gửi mã"}
              </button>
            </form>
          ) : (
            <>
              <form
                className="form-stack"
                onSubmit={(event) => void submitCode(event)}
              >
                <label>
                  Email
                  <input
                    type="email"
                    autoComplete="username"
                    value={email}
                    readOnly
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
                <NewPasswordField value={password} onChange={setPassword} />
                <button className="button full-width" disabled={busy}>
                  {busy ? "Đang lưu…" : "Đặt mật khẩu mới"}
                </button>
              </form>
              <p className="auth-link">
                Chưa nhận được mã?{" "}
                <button
                  className="text-button"
                  disabled={busy}
                  onClick={() => void sendCode()}
                >
                  Gửi lại mã
                </button>
                {" · "}
                <button
                  className="text-button"
                  disabled={busy}
                  onClick={() => {
                    setStep("email");
                    setNotice("");
                    setError("");
                  }}
                >
                  Đổi email
                </button>
              </p>
            </>
          )}
        </>
      )}
      <p className="auth-link">
        <Link to="/login">← Quay lại đăng nhập</Link>
      </p>
    </AuthShell>
  );
}
