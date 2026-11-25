import { useEffect, useRef, useState } from "react";
import type { AmazonIVSBroadcastClient } from "amazon-ivs-web-broadcast";
import { ErrorNotice } from "./Feedback";

/**
 * FR-16: giáo viên phát từ trình duyệt (camera, micro, chia sẻ màn hình) bằng IVS Web Broadcast SDK, thay cho OBS.
 * Dùng cùng địa chỉ ingest và stream key với OBS (GET /sessions/{id}/broadcast), nên buổi học, ghi hình và pipeline
 * không đổi gì. Kênh BASIC giới hạn 3,5 Mbps (SRS 5.5): phát 720p, 30 fps, tối đa 2.500 kbps như cấu hình OBS.
 */
export const BROWSER_STREAM_CONFIG = {
  maxResolution: { width: 1280, height: 720 },
  maxFramerate: 30,
  maxBitrate: 2500,
};

export type Source = "camera" | "screen" | "screen-camera";

const SOURCES: { value: Source; label: string }[] = [
  { value: "screen-camera", label: "Màn hình kèm camera góc phải" },
  { value: "screen", label: "Chỉ màn hình" },
  { value: "camera", label: "Chỉ camera" },
];

type Phase = "idle" | "preparing" | "ready" | "starting" | "live" | "error";

const { width: W, height: H } = BROWSER_STREAM_CONFIG.maxResolution;
// Camera góc dưới bên phải khi chia sẻ màn hình: rộng 1/4 khung hình, cách mép 24 px.
export const CAMERA_CORNER = {
  index: 1,
  width: W / 4,
  height: H / 4,
  x: W - W / 4 - 24,
  y: H - H / 4 - 24,
};

function mediaError(error: unknown): string {
  const name = error instanceof Error ? error.name : "";
  if (name === "NotAllowedError")
    return "Trình duyệt chưa được cấp quyền camera, micro hoặc chia sẻ màn hình. Hãy cho phép rồi thử lại.";
  if (name === "NotFoundError")
    return "Không tìm thấy camera hoặc micro. Hãy cắm thiết bị rồi thử lại.";
  if (name === "NotReadableError")
    return "Camera hoặc micro đang được ứng dụng khác dùng. Hãy tắt ứng dụng đó rồi thử lại.";
  return "Không mở được thiết bị. Vui lòng thử lại.";
}

function stopAll(streams: MediaStream[]) {
  for (const stream of streams)
    for (const track of stream.getTracks()) track.stop();
}

export function BrowserBroadcast({
  ingestEndpoint,
  streamKey,
}: {
  ingestEndpoint: string;
  streamKey: string;
}) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const clientRef = useRef<AmazonIVSBroadcastClient>();
  const streamsRef = useRef<MediaStream[]>([]);
  const [supported, setSupported] = useState<boolean>();
  const [source, setSource] = useState<Source>("screen-camera");
  const [phase, setPhase] = useState<Phase>("idle");
  const [error, setError] = useState("");
  const [muted, setMuted] = useState(false);
  const [connection, setConnection] = useState("");

  // Dọn khi rời trang: dừng phát, tắt camera, micro, chia sẻ màn hình.
  useEffect(
    () => () => {
      clientRef.current?.stopBroadcast();
      clientRef.current?.delete();
      clientRef.current = undefined;
      stopAll(streamsRef.current);
    },
    [],
  );

  useEffect(() => {
    let disposed = false;
    void import("amazon-ivs-web-broadcast")
      .then((sdk) => !disposed && setSupported(sdk.default.isSupported()))
      .catch(() => !disposed && setSupported(false));
    return () => {
      disposed = true;
    };
  }, []);

  // Đang phát mà đóng hay tải lại trang thì buổi học mất hình: hỏi lại trước.
  useEffect(() => {
    if (phase !== "live") return;
    const warn = (event: BeforeUnloadEvent) => {
      event.preventDefault();
    };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [phase]);

  async function reset() {
    clientRef.current?.stopBroadcast();
    clientRef.current?.delete();
    clientRef.current = undefined;
    stopAll(streamsRef.current);
    streamsRef.current = [];
    setMuted(false);
    setConnection("");
  }

  async function prepare() {
    setError("");
    setPhase("preparing");
    await reset();
    try {
      const sdk = (await import("amazon-ivs-web-broadcast")).default;
      const client = sdk.create({
        streamConfig: BROWSER_STREAM_CONFIG,
        ingestEndpoint,
      });
      clientRef.current = client;
      // Kiểu `on` của SDK khai báo callback không tham số, nhưng SDK vẫn truyền payload của sự kiện.
      const on = <T,>(event: string, handler: (payload: T) => void) =>
        client.on(event, handler as unknown as () => void);
      on<string>(sdk.BroadcastClientEvents.CONNECTION_STATE_CHANGE, (state) =>
        setConnection(String(state)),
      );
      on<boolean>(sdk.BroadcastClientEvents.ACTIVE_STATE_CHANGE, (active) => {
        if (!active)
          setPhase((current) => (current === "live" ? "ready" : current));
      });
      on<unknown>(sdk.BroadcastClientEvents.ERROR, () =>
        setError("Kết nối phát gặp lỗi. Hãy kiểm tra mạng rồi bắt đầu lại."),
      );
      const mic = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: true, noiseSuppression: true },
      });
      streamsRef.current.push(mic);
      await client.addAudioInputDevice(mic, "mic");
      if (source !== "camera") {
        const screen = await navigator.mediaDevices.getDisplayMedia({
          video: { width: { ideal: W }, height: { ideal: H }, frameRate: 30 },
          audio: false,
        });
        streamsRef.current.push(screen);
        await client.addVideoInputDevice(screen, "screen", { index: 0 });
        // Bấm "Dừng chia sẻ" của trình duyệt: bỏ lớp màn hình, giữ phần còn lại.
        screen.getVideoTracks()[0]?.addEventListener("ended", () => {
          client.removeVideoInputDevice("screen");
          setError(
            "Đã dừng chia sẻ màn hình. Bấm Chuẩn bị lại để chọn màn hình khác.",
          );
        });
      }
      if (source !== "screen") {
        const camera = await navigator.mediaDevices.getUserMedia({
          video: { width: { ideal: W }, height: { ideal: H } },
        });
        streamsRef.current.push(camera);
        await client.addVideoInputDevice(
          camera,
          "camera",
          source === "camera" ? { index: 0 } : CAMERA_CORNER,
        );
      }
      if (canvasRef.current) client.attachPreview(canvasRef.current);
      setPhase("ready");
    } catch (error) {
      await reset();
      setError(mediaError(error));
      setPhase("error");
    }
  }

  async function start() {
    const client = clientRef.current;
    if (!client) return;
    setError("");
    setPhase("starting");
    try {
      await client.startBroadcast(streamKey);
      setPhase("live");
    } catch {
      setError(
        "Không bắt đầu phát được. Có thể OBS đang phát vào buổi này hoặc mạng chặn kết nối; hãy dừng OBS rồi thử lại.",
      );
      setPhase("ready");
    }
  }

  function stop() {
    clientRef.current?.stopBroadcast();
    setPhase("ready");
  }

  function toggleMute() {
    const mic = clientRef.current?.getAudioInputDevice("mic");
    const track = mic?.getAudioTracks()[0];
    if (!track) return;
    track.enabled = muted;
    setMuted(!muted);
  }

  if (supported === false)
    return (
      <p className="notice">
        Trình duyệt này chưa hỗ trợ phát trực tiếp. Hãy dùng Chrome hoặc Edge
        bản mới trên máy tính, hoặc phát bằng OBS.
      </p>
    );
  const live = phase === "live";
  const busy = phase === "preparing" || phase === "starting";
  return (
    <div className="browser-broadcast">
      <ErrorNotice message={error} />
      <div className="browser-broadcast-controls">
        <label>
          Nguồn hình
          <select
            value={source}
            disabled={live || busy}
            onChange={(event) => setSource(event.target.value as Source)}
          >
            {SOURCES.map((s) => (
              <option key={s.value} value={s.value}>
                {s.label}
              </option>
            ))}
          </select>
        </label>
        {!live && (
          <button
            type="button"
            className="button secondary"
            disabled={busy || supported === undefined}
            onClick={() => void prepare()}
          >
            {phase === "preparing"
              ? "Đang mở thiết bị…"
              : phase === "ready"
                ? "Chuẩn bị lại"
                : "Chuẩn bị"}
          </button>
        )}
      </div>
      <canvas
        ref={canvasRef}
        className="browser-broadcast-preview"
        width={W}
        height={H}
        aria-label="Xem trước hình sẽ phát"
        hidden={phase === "idle" || phase === "error"}
      />
      {(phase === "ready" || phase === "starting" || live) && (
        <div className="browser-broadcast-actions">
          {live ? (
            <>
              <span className="badge live" role="status">
                Đang phát
                {connection && connection !== "connected"
                  ? ` (${connection})`
                  : ""}
              </span>
              <button
                type="button"
                className="button secondary"
                onClick={toggleMute}
                aria-pressed={muted}
              >
                {muted ? "Bật micro" : "Tắt micro"}
              </button>
              <button type="button" className="button danger" onClick={stop}>
                Dừng phát
              </button>
            </>
          ) : (
            <button
              type="button"
              className="button"
              disabled={phase === "starting"}
              onClick={() => void start()}
            >
              {phase === "starting" ? "Đang kết nối…" : "Bắt đầu phát"}
            </button>
          )}
        </div>
      )}
      <p className="small muted">
        Phát 720p, 30 fps, tối đa 2.500 kbps. Giữ tab này mở trong lúc dạy; đóng
        tab là dừng phát nhưng buổi học vẫn tiếp tục, phát lại là học sinh xem
        tiếp. Dạy xong bấm <strong>Kết thúc buổi học</strong>.
      </p>
    </div>
  );
}
