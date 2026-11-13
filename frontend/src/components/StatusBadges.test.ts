import { describe, expect, it } from "vitest";
import { statusLabel } from "./StatusBadges";

const s = (
  session_status: "SCHEDULED" | "LIVE" | "ENDED",
  recording_status: "NONE" | "RECORDING" | "RECORDED" | "RECORDING_FAILED",
  processing_status: "NOT_STARTED" | "PROCESSING" | "READY" | "FAILED",
) =>
  statusLabel({
    session_status,
    recording_status,
    processing_status,
    updated_at: "2026-11-13T00:00:00Z",
    stream_online: false,
  }).label;

describe("một nhãn trạng thái thay cho ba", () => {
  it("ưu tiên trạng thái buổi khi chưa kết thúc", () => {
    expect(s("SCHEDULED", "NONE", "NOT_STARTED")).toBe("Sắp diễn ra");
    expect(s("LIVE", "RECORDING", "NOT_STARTED")).toBe("Đang phát");
  });
  it("sau khi kết thúc thì theo bản ghi và xử lý", () => {
    expect(s("ENDED", "RECORDING", "NOT_STARTED")).toBe("Đang lưu bản ghi");
    expect(s("ENDED", "RECORDED", "PROCESSING")).toBe("Đang xử lý");
    expect(s("ENDED", "RECORDED", "READY")).toBe("Có bản ghi");
    expect(s("ENDED", "RECORDED", "FAILED")).toBe("Xử lý lỗi");
    expect(s("ENDED", "RECORDING_FAILED", "NOT_STARTED")).toBe("Lỗi ghi hình");
    expect(s("ENDED", "NONE", "NOT_STARTED")).toBe("Đã kết thúc");
  });
});
