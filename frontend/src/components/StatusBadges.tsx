import type { Model } from "../api/client";

/**
 * Gộp ba cột trạng thái (SRS 6.1) thành một nhãn người dùng cần biết.
 * Thứ tự ưu tiên: đang phát, sắp diễn ra, lỗi, đang xử lý, có bản ghi, đã kết thúc.
 */
export function statusLabel(status: Model<"Status">): {
  label: string;
  tone: "live" | "scheduled" | "danger" | "pending" | "success" | "neutral";
} {
  if (status.session_status === "LIVE")
    return { label: "Đang phát", tone: "live" };
  if (status.session_status === "SCHEDULED")
    return { label: "Sắp diễn ra", tone: "scheduled" };
  if (status.recording_status === "RECORDING_FAILED")
    return { label: "Lỗi ghi hình", tone: "danger" };
  if (status.processing_status === "FAILED")
    return { label: "Xử lý lỗi", tone: "danger" };
  if (status.recording_status === "RECORDING")
    return { label: "Đang lưu bản ghi", tone: "pending" };
  if (status.processing_status === "PROCESSING")
    return { label: "Đang xử lý", tone: "pending" };
  if (status.processing_status === "READY")
    return { label: "Có bản ghi", tone: "success" };
  return { label: "Đã kết thúc", tone: "neutral" };
}

export function StatusBadge({ status }: { status: Model<"Status"> }) {
  const { label, tone } = statusLabel(status);
  return <span className={`badge ${tone}`}>{label}</span>;
}

/** Nhãn trạng thái có vùng thông báo cho trình đọc màn hình, dùng ở trang buổi học (trạng thái tự cập nhật). */
export function StatusBadges({ status }: { status: Model<"Status"> }) {
  return (
    <div
      className="badges"
      aria-label="Trạng thái buổi học"
      role="status"
      aria-live="polite"
    >
      <StatusBadge status={status} />
    </div>
  );
}
