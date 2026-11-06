import { useEffect, useState } from "react";
import { api } from "../api/client";
import type { Model } from "../api/client";
import { AppError, errorMessage, isAbort } from "../lib/errors";

export function usePlayback(sessionId: string) {
  const [playback, setPlayback] = useState<Model<"PlaybackOut">>();
  const [error, setError] = useState("");
  const [revision, setRevision] = useState(0);
  useEffect(() => {
    let disposed = false;
    let current: Model<"PlaybackOut"> | undefined;
    let timer: ReturnType<typeof setTimeout> | undefined;
    let controller: AbortController | undefined;
    async function refresh() {
      clearTimeout(timer);
      controller?.abort();
      const requestController = new AbortController();
      controller = requestController;
      try {
        const result = await api.playback(sessionId, requestController.signal);
        if (disposed || requestController.signal.aborted) return;
        current = result;
        setPlayback(result);
        setError("");
        if (result.mode === "live") {
          const remaining = new Date(result.expires_at).getTime() - Date.now();
          if (remaining <= 0)
            throw new AppError("Liên kết phát đã hết hạn. Đang kết nối lại…");
          timer = setTimeout(
            () => void refresh(),
            Math.max(1000, remaining - Math.min(30_000, remaining / 2)),
          );
        }
      } catch (error) {
        if (disposed || requestController.signal.aborted || isAbort(error))
          return;
        if (!current || new Date(current.expires_at).getTime() <= Date.now())
          setPlayback(undefined);
        setError(
          error instanceof AppError && error.status === 409
            ? "Luồng phát chưa sẵn sàng. Đang chờ giảng viên kết nối…"
            : errorMessage(error),
        );
        timer = setTimeout(() => void refresh(), 5000);
      }
    }
    function visible() {
      if (!document.hidden) void refresh();
    }
    void refresh();
    document.addEventListener("visibilitychange", visible);
    return () => {
      disposed = true;
      controller?.abort();
      clearTimeout(timer);
      document.removeEventListener("visibilitychange", visible);
    };
  }, [sessionId, revision]);
  return { playback, error, retry: () => setRevision((n) => n + 1) };
}
