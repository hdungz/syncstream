import { useEffect, useState } from "react";
import { api } from "../api/client";
import type { Model } from "../api/client";
import { errorMessage, isAbort } from "../lib/errors";

export function isFinalStatus(status: Model<"Status">) {
  return (
    status.session_status === "ENDED" &&
    ["RECORDED", "RECORDING_FAILED"].includes(status.recording_status) &&
    ["READY", "FAILED"].includes(status.processing_status)
  );
}

export function useSessionStatus(id: string, initial: Model<"Status">) {
  const [status, setStatus] = useState(initial);
  // Lần poll kế tiếp vẫn chạy bình thường; replace chỉ hiện ngay kết quả của một thao tác (kết thúc buổi).
  const [error, setError] = useState("");
  useEffect(() => {
    let current = initial;
    let timer: ReturnType<typeof setTimeout> | undefined;
    let controller: AbortController | undefined;
    let disposed = false;

    async function poll() {
      if (disposed || document.hidden || isFinalStatus(current)) return;
      const requestController = new AbortController();
      controller = requestController;
      try {
        const next = await api.status(id, requestController.signal);
        if (disposed || requestController.signal.aborted) return;
        current = next;
        setStatus(next);
        setError("");
      } catch (error) {
        if (!disposed && !requestController.signal.aborted && !isAbort(error))
          setError(errorMessage(error));
      } finally {
        if (
          !disposed &&
          !requestController.signal.aborted &&
          !document.hidden &&
          !isFinalStatus(current)
        ) {
          timer = setTimeout(() => void poll(), 3000);
        }
      }
    }
    function visibilityChanged() {
      clearTimeout(timer);
      controller?.abort();
      if (!document.hidden) void poll();
    }
    void poll();
    document.addEventListener("visibilitychange", visibilityChanged);
    return () => {
      disposed = true;
      clearTimeout(timer);
      controller?.abort();
      document.removeEventListener("visibilitychange", visibilityChanged);
    };
  }, [id, initial]);
  return { status, error, replace: setStatus };
}
