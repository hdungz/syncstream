import { useCallback, useState } from "react";
import { api } from "../api/client";
import { useResource } from "../hooks/useResource";
import { CopyField } from "./CopyField";
import { ErrorNotice, Loading } from "./Feedback";

function BroadcastDetails({ sessionId }: { sessionId: string }) {
  const load = useCallback(
    (signal: AbortSignal) => api.broadcast(sessionId, signal),
    [sessionId],
  );
  const { data, error, loading, retry } = useResource(load);
  return (
    <div className="broadcast-content">
      <ErrorNotice message={error} retry={retry} />
      {loading && <Loading>Đang lấy thông tin phát…</Loading>}
      {data && (
        <div className="broadcast-fields">
          <CopyField label="Máy chủ" value={data.ingest_endpoint} />
          <CopyField label="Khóa luồng" value={data.stream_key} secret />
        </div>
      )}
      <div className="obs-guide">
        <h3>Thiết lập OBS Studio</h3>
        <ol>
          <li>
            Mở <strong>Settings / Stream</strong>.
          </li>
          <li>
            Chọn Service <strong>“Custom…”</strong>.
          </li>
          <li>
            Dán địa chỉ ingest vào <strong>Server</strong> và khóa vào{" "}
            <strong>Stream Key</strong>.
          </li>
          <li>
            Chọn <strong>Start Streaming</strong> để bắt đầu buổi học.
          </li>
        </ol>
        <p>
          Bắt buộc: <strong>720p, 30 fps</strong> · bitrate{" "}
          <strong>CBR 2500 kbps</strong> (tối đa 3000) · keyframe{" "}
          <strong>2 giây</strong>. Kênh giới hạn 3,5 Mbps; vượt mức này luồng bị
          ngắt liên tục.
        </p>
        <p className="small muted">
          Rớt mạng thì cứ bấm Start Streaming lại, buổi học vẫn tiếp tục. Dạy
          xong bấm <strong>Kết thúc buổi học</strong>.
        </p>
        <p className="small muted">
          Giữ riêng khóa luồng; chỉ chia sẻ mã lớp với sinh viên.
        </p>
      </div>
    </div>
  );
}

export function BroadcastPanel({ sessionId }: { sessionId: string }) {
  const [open, setOpen] = useState(false);
  return (
    <details
      className="panel broadcast-panel"
      onToggle={(event) => setOpen(event.currentTarget.open)}
    >
      <summary>
        <strong>Thiết lập phát (OBS)</strong>
      </summary>
      {open && <BroadcastDetails sessionId={sessionId} />}
    </details>
  );
}
