import type { Model } from "../api/client";

const sessions = {
  SCHEDULED: "Sắp diễn ra",
  LIVE: "Đang phát",
  ENDED: "Đã kết thúc",
};
const recordings = {
  NONE: "Chưa ghi",
  RECORDING: "Đang ghi",
  RECORDED: "Đã ghi",
  RECORDING_FAILED: "Lỗi ghi hình",
};
const processing = {
  NOT_STARTED: "Chưa xử lý",
  PROCESSING: "Đang xử lý",
  READY: "Sẵn sàng",
  FAILED: "Xử lý lỗi",
};

export function SessionBadge({
  status,
}: {
  status: Model<"Status">["session_status"];
}) {
  return (
    <span
      className={`badge ${status === "LIVE" ? "live" : status === "SCHEDULED" ? "scheduled" : "neutral"}`}
    >
      <span className="status-dot" aria-hidden="true" />
      {sessions[status]}
    </span>
  );
}
export function StatusBadges({ status }: { status: Model<"Status"> }) {
  return (
    <div
      className="badges"
      aria-label="Trạng thái buổi học"
      role="status"
      aria-live="polite"
    >
      <SessionBadge status={status.session_status} />
      <span
        className={`badge ${status.recording_status === "RECORDING_FAILED" ? "danger" : status.recording_status === "RECORDED" ? "success" : "neutral"}`}
      >
        <span className="status-dot" aria-hidden="true" />
        {recordings[status.recording_status]}
      </span>
      <span
        className={`badge ${status.processing_status === "READY" ? "success" : status.processing_status === "FAILED" ? "danger" : status.processing_status === "PROCESSING" ? "pending" : "neutral"}`}
      >
        <span className="status-dot" aria-hidden="true" />
        {processing[status.processing_status]}
      </span>
    </div>
  );
}
