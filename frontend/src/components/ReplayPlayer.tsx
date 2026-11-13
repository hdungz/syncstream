import {
  forwardRef,
  useEffect,
  useImperativeHandle,
  useRef,
  useState,
} from "react";
import type { MediaPlayer } from "amazon-ivs-player";
import { usePlayback } from "../hooks/usePlayback";
import { ErrorNotice } from "./Feedback";
import { PlayerPlaceholder } from "./LivePlayer";

export type ReplayHandle = {
  seek: (seconds: number) => void;
  /** Khung hình đang hiện, JPEG base64 (không có tiền tố data:), rộng tối đa 1024px; null nếu chưa có hình. */
  captureFrame: () => string | null;
};

const FRAME_MAX_WIDTH = 1024;

/**
 * Xem lại bản ghi (FR-09, FR-12). API đặt signed cookie CloudFront cho thư mục bản ghi rồi trả URL playlist HLS
 * cùng domain với web, nên trình phát tự gửi cookie. `seek` để chương, đoạn bản ghi lời và kết quả tìm kiếm nhảy tới.
 */
export const ReplayPlayer = forwardRef<
  ReplayHandle,
  { sessionId: string; startAt?: number; onTime?: (seconds: number) => void }
>(function ReplayPlayer({ sessionId, startAt, onTime }, ref) {
  const { playback, error, retry } = usePlayback(sessionId);
  const url = playback?.mode === "replay" ? playback.url : undefined;
  const videoRef = useRef<HTMLVideoElement>(null);
  const playerRef = useRef<MediaPlayer>();
  const pendingSeek = useRef<number | undefined>(startAt);
  const onTimeRef = useRef(onTime);
  onTimeRef.current = onTime;
  const [playerError, setPlayerError] = useState("");
  const [revision, setRevision] = useState(0);

  useImperativeHandle(ref, () => ({
    seek(seconds: number) {
      const player = playerRef.current;
      if (!player) {
        pendingSeek.current = seconds;
        return;
      }
      player.seekTo(seconds);
      player.play();
    },
    captureFrame() {
      const video = videoRef.current;
      // HAVE_CURRENT_DATA: chưa bấm phát lần nào thì chưa có khung hình để chụp.
      if (!video || video.readyState < 2 || !video.videoWidth) return null;
      const scale = Math.min(1, FRAME_MAX_WIDTH / video.videoWidth);
      const canvas = document.createElement("canvas");
      canvas.width = Math.round(video.videoWidth * scale);
      canvas.height = Math.round(video.videoHeight * scale);
      const context = canvas.getContext("2d");
      if (!context) return null;
      try {
        context.drawImage(video, 0, 0, canvas.width, canvas.height);
        // Bản ghi cùng domain với web nên canvas không bị khóa; nếu trình duyệt vẫn chặn thì bỏ ảnh.
        const url = canvas.toDataURL("image/jpeg", 0.8);
        return url.startsWith("data:image/jpeg;base64,")
          ? url.slice("data:image/jpeg;base64,".length)
          : null;
      } catch {
        return null;
      }
    },
  }));

  useEffect(() => {
    if (!url) return;
    let disposed = false;
    let player: MediaPlayer | undefined;
    setPlayerError("");
    void import("amazon-ivs-player")
      .then((ivs) => {
        if (disposed || !videoRef.current) return;
        if (!ivs.isPlayerSupported) {
          setPlayerError(
            "Trình duyệt chưa hỗ trợ trình phát. Vui lòng dùng Chrome, Edge, Firefox hoặc Safari bản mới.",
          );
          return;
        }
        player = ivs.create({
          wasmWorker: `${import.meta.env.BASE_URL}player/amazon-ivs-wasmworker.min.js`,
          wasmBinary: `${import.meta.env.BASE_URL}player/amazonivsplayer.wasm`,
        });
        playerRef.current = player;
        player.attachHTMLVideoElement(videoRef.current);
        player.setAutoplay(false);
        player.addEventListener(ivs.PlayerEventType.ERROR, () => {
          if (!disposed)
            setPlayerError(
              "Chưa phát được bản ghi. Quyền xem có thể đã hết hạn, hãy thử tải lại.",
            );
        });
        player.addEventListener(ivs.PlayerEventType.TIME_UPDATE, () => {
          if (!disposed && player) onTimeRef.current?.(player.getPosition());
        });
        player.addEventListener(ivs.PlayerState.READY, () => {
          const seconds = pendingSeek.current;
          if (seconds !== undefined && player) {
            pendingSeek.current = undefined;
            player.seekTo(seconds);
          }
        });
        player.load(url);
      })
      .catch(() => {
        if (!disposed)
          setPlayerError("Không tải được trình phát. Vui lòng thử lại.");
      });
    return () => {
      disposed = true;
      player?.delete();
      playerRef.current = undefined;
    };
  }, [url, revision]);

  if (!url)
    return (
      <>
        <ErrorNotice message={error} retry={retry} />
        <PlayerPlaceholder
          title="Buổi học đã kết thúc"
          subtitle={
            error ? "Chưa lấy được bản ghi." : "Đang chuẩn bị bản xem lại…"
          }
        />
      </>
    );
  return (
    <div className="replay-player">
      <div className="video-frame">
        <video
          ref={videoRef}
          controls
          playsInline
          preload="metadata"
          aria-label="Bản ghi buổi học"
        />
      </div>
      <ErrorNotice
        message={playerError}
        retry={() => {
          retry();
          setRevision((n) => n + 1);
        }}
      />
    </div>
  );
});
