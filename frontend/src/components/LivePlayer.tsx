import { useEffect, useRef, useState } from "react";
import type { MediaPlayer } from "amazon-ivs-player";
import { usePlayback } from "../hooks/usePlayback";
import { ErrorNotice } from "./Feedback";

function IvsVideo({ url }: { url: string }) {
  const videoRef = useRef<HTMLVideoElement>(null);
  const playerRef = useRef<MediaPlayer>();
  const urlRef = useRef(url);
  const [error, setError] = useState("");
  const [revision, setRevision] = useState(0);
  useEffect(() => {
    urlRef.current = url;
    playerRef.current?.load(url);
    playerRef.current?.play();
  }, [url]);
  useEffect(() => {
    let disposed = false;
    let player: MediaPlayer | undefined;
    setError("");
    void import("amazon-ivs-player")
      .then((ivs) => {
        if (disposed || !videoRef.current) return;
        if (!ivs.isPlayerSupported) {
          setError(
            "Trình duyệt chưa hỗ trợ trình phát IVS. Vui lòng dùng phiên bản Chrome, Edge, Firefox hoặc Safari mới.",
          );
          return;
        }
        player = ivs.create({
          wasmWorker: `${import.meta.env.BASE_URL}ivs/amazon-ivs-wasmworker.min.js`,
          wasmBinary: `${import.meta.env.BASE_URL}ivs/amazonivsplayer.wasm`,
        });
        playerRef.current = player;
        player.attachHTMLVideoElement(videoRef.current);
        player.setAutoplay(true);
        player.setMuted(true);
        player.addEventListener(ivs.PlayerEventType.ERROR, () => {
          if (!disposed)
            setError(
              "Chưa thể phát video. Hãy thử tải lại trình phát hoặc chờ giảng viên kết nối.",
            );
        });
        player.addEventListener(ivs.PlayerState.PLAYING, () => {
          if (!disposed) setError("");
        });
        player.load(urlRef.current);
        player.play();
      })
      .catch(() => {
        if (!disposed) setError("Không tải được trình phát. Vui lòng thử lại.");
      });
    return () => {
      disposed = true;
      player?.delete();
      playerRef.current = undefined;
    };
  }, [revision]);
  return (
    <>
      <div className="video-frame">
        <video
          ref={videoRef}
          controls
          playsInline
          aria-label="Bài giảng trực tiếp"
        />
        {error && (
          <div className="video-fallback" role="status">
            <p>Chưa có hình ảnh trực tiếp.</p>
            <small>Trình phát chưa thể mở luồng video.</small>
          </div>
        )}
      </div>
      <ErrorNotice message={error} retry={() => setRevision((n) => n + 1)} />
      <p className="player-hint">
        Video bắt đầu ở chế độ tắt tiếng. Bật âm thanh trên thanh điều khiển để
        nghe bài giảng.
      </p>
    </>
  );
}

export function LivePlayer({ sessionId }: { sessionId: string }) {
  const { playback, error, retry } = usePlayback(sessionId);
  return (
    <div className="player-panel">
      <ErrorNotice message={error} retry={retry} />
      {playback?.mode === "live" ? (
        <IvsVideo url={playback.url} />
      ) : (
        <PlayerPlaceholder
          title={
            playback?.mode === "replay"
              ? "Bản xem lại sẽ có ở giai đoạn 2"
              : "Đang kết nối bài giảng…"
          }
          subtitle="Bạn có thể tiếp tục trao đổi với lớp trong khung trò chuyện."
        />
      )}
    </div>
  );
}

export function PlayerPlaceholder({
  title,
  subtitle,
}: {
  title: string;
  subtitle: string;
}) {
  return (
    <div className="player-placeholder">
      <span className="placeholder-play" aria-hidden="true">
        ▷
      </span>
      <h2>{title}</h2>
      <p>{subtitle}</p>
      <span className="placeholder-brand" aria-hidden="true">
        SyncStream
      </span>
    </div>
  );
}
