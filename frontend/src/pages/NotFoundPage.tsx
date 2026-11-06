import { Link } from "react-router-dom";
import { Brand } from "../components/Layout";

export function NotFoundPage() {
  return (
    <main className="not-found">
      <Brand />
      <span className="error-code">404</span>
      <h1>Không tìm thấy trang</h1>
      <p className="muted">
        Kiểm tra liên kết hoặc quay lại danh sách lớp học.
      </p>
      <Link className="button" to="/">
        Về lớp học
      </Link>
    </main>
  );
}
