import { Link } from "react-router-dom";
import { Brand } from "../components/Layout";

export function NotFoundPage() {
  return (
    <main className="not-found">
      <Brand />
      <span className="error-code">404</span>
      <h1>Trang này chưa có trong lớp học.</h1>
      <p className="muted">
        Liên kết có thể đã thay đổi. Hãy quay lại không gian học tập của bạn.
      </p>
      <Link className="button" to="/">
        Về lớp của tôi →
      </Link>
    </main>
  );
}
