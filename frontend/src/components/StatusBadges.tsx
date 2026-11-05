import type { Model } from "../api/client";

const sessions = {
  SCHEDULED: "Chưa bắt đầu",
  LIVE: "Đang trực tiếp",
  ENDED: "Đã kết thúc",
};
const recordings = {
  NONE: "Chưa ghi hình",
  RECORDING: "Đang ghi hình",
  RECORDED: "Đã ghi hình",
  RECORDING_FAILED: "Ghi hình thất bại",
};
const processing = {
  NOT_STARTED: "Chưa xử lý",
  PROCESSING: "Đang xử lý",
  READY: "Nội dung sẵn sàng",
  FAILED: "Xử lý thất bại",
};

export function StatusBadges({ status }: { status: Model<"Status"> }) {
  return (
    <div className="badges" aria-label="Trạng thái buổi học">
      <span
        className={`badge ${status.session_status === "LIVE" ? "live" : "neutral"}`}
      >
        <span aria-hidden="true">●</span> {sessions[status.session_status]}
      </span>
      <span
        className={`badge ${status.recording_status === "RECORDING_FAILED" ? "danger" : "neutral"}`}
      >
        {recordings[status.recording_status]}
      </span>
      <span
        className={`badge ${status.processing_status === "READY" ? "success" : status.processing_status === "FAILED" ? "danger" : "neutral"}`}
      >
        {processing[status.processing_status]}
      </span>
    </div>
  );
}
