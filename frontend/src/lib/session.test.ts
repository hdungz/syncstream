import { describe, expect, it } from "vitest";
import { isFinalStatus } from "../hooks/useSessionStatus";
import { dateTime, timestamp, vietnamDateToIso } from "./format";
import type { Model } from "../api/client";

const base: Model<"Status"> = {
  session_status: "ENDED",
  recording_status: "RECORDED",
  processing_status: "READY",
  updated_at: "2026-11-06T00:00:00Z",
  stream_online: false,
};

describe("session lifecycle", () => {
  it("waits for both recording and processing to finish", () => {
    expect(isFinalStatus(base)).toBe(true);
    expect(
      isFinalStatus({
        ...base,
        recording_status: "RECORDING_FAILED",
        processing_status: "FAILED",
      }),
    ).toBe(true);
    expect(isFinalStatus({ ...base, session_status: "LIVE" })).toBe(false);
    expect(isFinalStatus({ ...base, recording_status: "RECORDING" })).toBe(
      false,
    );
    expect(isFinalStatus({ ...base, recording_status: "NONE" })).toBe(false);
    expect(isFinalStatus({ ...base, processing_status: "PROCESSING" })).toBe(
      false,
    );
  });
  it("interprets scheduled input in Vietnam regardless of browser timezone", () => {
    expect(vietnamDateToIso("2026-11-06T09:30")).toBe(
      "2026-11-06T02:30:00.000Z",
    );
    expect(dateTime("2026-11-06T02:30:00Z")).toBe("06/11/2026, 09:30");
  });
  it("formats elapsed time with hours instead of growing minutes", () => {
    expect(timestamp(65)).toBe("01:05");
    expect(timestamp(3599)).toBe("59:59");
    expect(timestamp(3600)).toBe("1:00:00");
    expect(timestamp(75570)).toBe("20:59:30");
  });
});
