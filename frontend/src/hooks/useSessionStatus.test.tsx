// @vitest-environment jsdom
import { act, cleanup, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { api } from "../api/client";
import type { Model } from "../api/client";
import { useSessionStatus } from "./useSessionStatus";

vi.mock("../api/client", () => ({ api: { status: vi.fn() } }));
const initial: Model<"Status"> = {
  session_status: "SCHEDULED",
  recording_status: "NONE",
  processing_status: "NOT_STARTED",
  updated_at: "2026-11-06T00:00:00Z",
  stream_online: false,
};
const final: Model<"Status"> = {
  ...initial,
  session_status: "ENDED",
  recording_status: "RECORDED",
  processing_status: "READY",
};
let hidden = false;

beforeEach(() => {
  vi.useFakeTimers();
  vi.resetAllMocks();
  hidden = false;
  Object.defineProperty(document, "hidden", {
    configurable: true,
    get: () => hidden,
  });
  vi.mocked(api.status).mockResolvedValue(initial);
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
});
async function flush() {
  await act(async () => {
    await Promise.resolve();
  });
}

describe("status polling", () => {
  it("polls every 3 seconds, pauses when hidden, resumes immediately, and stops at final state", async () => {
    const hook = renderHook(() => useSessionStatus("s1", initial));
    await flush();
    expect(api.status).toHaveBeenCalledTimes(1);
    await act(() => vi.advanceTimersByTimeAsync(3000));
    expect(api.status).toHaveBeenCalledTimes(2);
    act(() => {
      hidden = true;
      document.dispatchEvent(new Event("visibilitychange"));
    });
    await act(() => vi.advanceTimersByTimeAsync(9000));
    expect(api.status).toHaveBeenCalledTimes(2);
    vi.mocked(api.status).mockResolvedValue(final);
    act(() => {
      hidden = false;
      document.dispatchEvent(new Event("visibilitychange"));
    });
    await flush();
    expect(hook.result.current.status).toEqual(final);
    expect(api.status).toHaveBeenCalledTimes(3);
    await act(() => vi.advanceTimersByTimeAsync(30_000));
    expect(api.status).toHaveBeenCalledTimes(3);
  });
  it("aborts outstanding requests when unmounted", async () => {
    const hook = renderHook(() => useSessionStatus("s1", initial));
    await flush();
    const signal = vi.mocked(api.status).mock.calls[0][1];
    hook.unmount();
    expect(signal?.aborted).toBe(true);
    await act(() => vi.advanceTimersByTimeAsync(9000));
    expect(api.status).toHaveBeenCalledTimes(1);
  });
  it("recovers after a transient error", async () => {
    vi.mocked(api.status).mockRejectedValueOnce(new TypeError("network"));
    const hook = renderHook(() => useSessionStatus("s1", initial));
    await flush();
    expect(hook.result.current.error).toContain("kết nối");
    await act(() => vi.advanceTimersByTimeAsync(3000));
    expect(hook.result.current.error).toBe("");
    expect(api.status).toHaveBeenCalledTimes(2);
  });
});
