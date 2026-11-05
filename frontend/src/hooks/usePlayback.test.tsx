// @vitest-environment jsdom
import { act, cleanup, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { api } from "../api/client";
import { AppError } from "../lib/errors";
import { usePlayback } from "./usePlayback";

vi.mock("../api/client", () => ({ api: { playback: vi.fn() } }));
beforeEach(() => {
  vi.useFakeTimers();
  vi.resetAllMocks();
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
const live = () => ({
  mode: "live" as const,
  url: "https://example.invalid/live.m3u8?token=one",
  token: "one",
  expires_at: new Date(Date.now() + 120_000).toISOString(),
});

describe("authorized playback", () => {
  it("refreshes signed playback URL before expiry and stops on unmount", async () => {
    vi.mocked(api.playback).mockImplementation(async () => live());
    const hook = renderHook(() => usePlayback("s1"));
    await flush();
    expect(hook.result.current.playback?.url).toContain("?token=one");
    await act(() => vi.advanceTimersByTimeAsync(89_999));
    expect(api.playback).toHaveBeenCalledTimes(1);
    await act(() => vi.advanceTimersByTimeAsync(1));
    expect(api.playback).toHaveBeenCalledTimes(2);
    hook.unmount();
    await act(() => vi.advanceTimersByTimeAsync(200_000));
    expect(api.playback).toHaveBeenCalledTimes(2);
  });
  it("recovers from a 409 when a stream is still starting", async () => {
    vi.mocked(api.playback)
      .mockRejectedValueOnce(new AppError("Conflict", 409))
      .mockResolvedValueOnce(live());
    const hook = renderHook(() => usePlayback("s1"));
    await flush();
    expect(hook.result.current.error).toContain("chưa sẵn sàng");
    await act(() => vi.advanceTimersByTimeAsync(5000));
    expect(hook.result.current.playback?.mode).toBe("live");
    expect(hook.result.current.error).toBe("");
  });
  it("returns replay metadata without scheduling live token refreshes", async () => {
    vi.mocked(api.playback).mockResolvedValue({ ...live(), mode: "replay" });
    const hook = renderHook(() => usePlayback("s1"));
    await flush();
    expect(hook.result.current.playback?.mode).toBe("replay");
    await act(() => vi.advanceTimersByTimeAsync(200_000));
    expect(api.playback).toHaveBeenCalledTimes(1);
  });
});
