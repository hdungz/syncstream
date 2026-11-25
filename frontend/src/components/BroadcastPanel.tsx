import { useCallback, useState } from "react";
import { api } from "../api/client";
import { useResource } from "../hooks/useResource";
import { BrowserBroadcast } from "./BrowserBroadcast";
import { CopyField } from "./CopyField";
import { ErrorNotice, Loading } from "./Feedback";

type Mode = "browser" | "obs";

function BroadcastDetails({ sessionId }: { sessionId: string }) {
  const load = useCallback(
    (signal: AbortSignal) => api.broadcast(sessionId, signal),
    [sessionId],
  );
  const { data, error, loading, retry } = useResource(load);
  const [mode, setMode] = useState<Mode>("browser");
  return (
    <div className="broadcast-content">
      <div className="broadcast-modes" role="tablist" aria-label="Cách phát">
        {(
          [
            ["browser", "Phát từ trình duyệt"],
            ["obs", "Phát bằng OBS"],
          ] as const
        ).map(([value, label]) => (
          <button
            key={value}
            type="button"
            role="tab"
            aria-selected={mode === value}
            className={mode === value ? "active" : undefined}
            onClick={() => setMode(value)}
          >
            {label}
          </button>
        ))}
      </div>
      <ErrorNotice message={error} retry={retry} />
      {loading && <Loading>Đang lấy thông tin phát…</Loading>}
      {/* Ẩn chứ không bỏ khi đổi thẻ: đang phát từ trình duyệt mà bỏ component là mất luồng. */}
      {data && (
        <div role="tabpanel" hidden={mode !== "browser"}>
          <BrowserBroadcast
            ingestEndpoint={data.ingest_endpoint}
            streamKey={data.stream_key}
          />
        </div>
      )}
      <div role="tabpanel" hidden={mode !== "obs"}>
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
            Bắt buộc: <strong>720p, 30 fps</strong>; bitrate{" "}
            <strong>CBR 2500 kbps</strong> (tối đa 3000); keyframe{" "}
            <strong>2 giây</strong>. Hệ thống tự tạo các mức 480p, 360p, 160p
            cho học sinh mạng yếu, nên không cần phát cao hơn 720p. Buổi tạo
            trước 26/11 giới hạn 3,5 Mbps; vượt mức này luồng bị ngắt liên tục.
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
    </div>
  );
}

export function BroadcastPanel({ sessionId }: { sessionId: string }) {
  // Chỉ lấy stream key khi mở lần đầu; sau đó giữ nguyên để thu gọn bảng không ngắt luồng đang phát.
  const [opened, setOpened] = useState(false);
  return (
    <details
      className="panel broadcast-panel"
      onToggle={(event) => event.currentTarget.open && setOpened(true)}
    >
      <summary>
        <strong>Phát bài giảng</strong>
      </summary>
      {opened && <BroadcastDetails sessionId={sessionId} />}
    </details>
  );
}
