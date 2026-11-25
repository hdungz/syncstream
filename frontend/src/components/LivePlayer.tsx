import { useEffect, useRef, useState } from "react";
import type { MediaPlayer } from "amazon-ivs-player";
import { usePlayback } from "../hooks/usePlayback";
import { ErrorNotice } from "./Feedback";
import { Icon } from "./Icon";
import { QualityMenu, applySavedQuality } from "./QualityMenu";

function IvsVideo({ url, online }: { url: string; online: boolean }) {
  const videoRef = useRef<HTMLVideoElement>(null);
  const frameRef = useRef<HTMLDivElement>(null);
  const playerRef = useRef<MediaPlayer>();
  const urlRef = useRef(url);
  const [error, setError] = useState("");
  const [revision, setRevision] = useState(0);
  const [paused, setPaused] = useState(false);
  const [muted, setMuted] = useState(true);
  const [volume, setVolume] = useState(1);
  const [active, setActive] = useState<MediaPlayer>();
  const [qualityRevision, setQualityRevision] = useState(0);
  useEffect(() => {
    urlRef.current = url;
    playerRef.current?.load(url);
    playerRef.current?.play();
  }, [url]);
  useEffect(() => {
    // Giáo viên phát lại sau khi rớt mạng: mở lại luồng thay vì bắt người xem tự tải lại.
    if (online && playerRef.current) {
      playerRef.current.load(urlRef.current);
      playerRef.current.play();
    }
  }, [online]);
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
          wasmWorker: `${import.meta.env.BASE_URL}player/amazon-ivs-wasmworker.min.js`,
          wasmBinary: `${import.meta.env.BASE_URL}player/amazonivsplayer.wasm`,
        });
        playerRef.current = player;
        player.attachHTMLVideoElement(videoRef.current);
        player.setAutoplay(true);
        player.setMuted(true);
        // NFR-21: sau mỗi lần giật thì nhảy về sát trực tiếp, độ trễ không cộng dồn suốt buổi học.
        player.setRebufferToLive(true);
        player.addEventListener(ivs.PlayerState.READY, () => {
          if (disposed || !player) return;
          applySavedQuality(player);
          setQualityRevision((n) => n + 1);
        });
        player.addEventListener(ivs.PlayerEventType.QUALITY_CHANGED, () => {
          if (!disposed) setQualityRevision((n) => n + 1);
        });
        setActive(player);
        player.addEventListener(ivs.PlayerEventType.ERROR, () => {
          if (!disposed)
            setError(
              "Chưa thể phát video. Hãy thử tải lại trình phát hoặc chờ giảng viên kết nối.",
            );
        });
        player.addEventListener(ivs.PlayerState.PLAYING, () => {
          if (!disposed) {
            setError("");
            setPaused(false);
          }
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
      setActive(undefined);
    };
  }, [revision]);

  // Trực tiếp chỉ xem, không tua: không dùng thanh điều khiển mặc định của trình duyệt.
  function togglePlay() {
    const player = playerRef.current;
    if (!player) return;
    if (paused) {
      // Xem tiếp là nhảy về thời điểm hiện tại của buổi, không phát tiếp đoạn cũ.
      player.load(urlRef.current);
      player.play();
      setPaused(false);
    } else {
      player.pause();
      setPaused(true);
    }
  }
  function toggleMute() {
    const next = !muted;
    playerRef.current?.setMuted(next);
    if (!next && volume === 0) {
      playerRef.current?.setVolume(1);
      setVolume(1);
    }
    setMuted(next);
  }
  function changeVolume(value: number) {
    playerRef.current?.setVolume(value);
    playerRef.current?.setMuted(value === 0);
    setVolume(value);
    setMuted(value === 0);
  }
  function toggleFullscreen() {
    if (document.fullscreenElement) void document.exitFullscreen();
    else void frameRef.current?.requestFullscreen?.();
  }

  return (
    <>
      <div className="video-frame" ref={frameRef}>
        <video
          ref={videoRef}
          playsInline
          aria-label="Bài giảng trực tiếp"
          onClick={togglePlay}
        />
        {!online && (
          <div className="video-fallback" role="status">
            <p>Giáo viên đang mất kết nối</p>
            <small>Video sẽ tự tiếp tục khi giáo viên phát lại.</small>
          </div>
        )}
        {online && error && (
          <div className="video-fallback" role="status">
            <p>Chưa có hình ảnh trực tiếp.</p>
            <small>Trình phát chưa thể mở luồng video.</small>
          </div>
        )}
        <div className="live-controls" aria-label="Điều khiển trình phát">
          <button
            type="button"
            onClick={togglePlay}
            aria-label={paused ? "Xem tiếp" : "Tạm dừng"}
          >
            {paused ? "Xem tiếp" : "Tạm dừng"}
          </button>
          <button
            type="button"
            onClick={toggleMute}
            aria-label={muted ? "Bật tiếng" : "Tắt tiếng"}
          >
            {muted ? "Bật tiếng" : "Tắt tiếng"}
          </button>
          <input
            type="range"
            min={0}
            max={1}
            step={0.05}
            value={muted ? 0 : volume}
            onChange={(event) => changeVolume(Number(event.target.value))}
            aria-label="Âm lượng"
          />
          <span className="live-controls-spacer" />
          <QualityMenu player={active} revision={qualityRevision} />
          <button
            type="button"
            onClick={toggleFullscreen}
            aria-label="Toàn màn hình"
          >
            Toàn màn hình
          </button>
        </div>
      </div>
      <ErrorNotice
        message={online ? error : ""}
        retry={() => setRevision((n) => n + 1)}
      />
      {muted && (
        <p className="player-hint">
          Video bắt đầu ở chế độ tắt tiếng. Bấm “Bật tiếng” để nghe bài giảng.
        </p>
      )}
    </>
  );
}

export function LivePlayer({
  sessionId,
  online = true,
}: {
  sessionId: string;
  online?: boolean;
}) {
  const { playback, error, retry } = usePlayback(sessionId);
  return (
    <div className="player-panel">
      <ErrorNotice message={error} retry={retry} />
      {playback?.mode === "live" ? (
        <IvsVideo url={playback.url} online={online} />
      ) : (
        <PlayerPlaceholder
          title={
            playback?.mode === "replay"
              ? "Buổi học vừa kết thúc"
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
      <span className="placeholder-play">
        <Icon name="play" size={28} />
      </span>
      <h2>{title}</h2>
      <p>{subtitle}</p>
      <span className="placeholder-brand" aria-hidden="true">
        SyncStream
      </span>
    </div>
  );
}
