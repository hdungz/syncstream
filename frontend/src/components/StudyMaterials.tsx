import { useCallback, useRef, useState } from "react";
import type { ReactNode } from "react";
import { api } from "../api/client";
import { useResource } from "../hooks/useResource";
import { timestamp } from "../lib/format";
import { ErrorNotice, Loading } from "./Feedback";
import { useSearchParams } from "react-router-dom";
import { AskPanel } from "./AskPanel";
import { ReplayPlayer } from "./ReplayPlayer";
import type { ReplayHandle } from "./ReplayPlayer";

export function StudyMaterials({
  sessionId,
  children,
}: {
  sessionId: string;
  children?: ReactNode;
}) {
  const loadSession = useCallback(
    (signal: AbortSignal) => api.session(sessionId, signal),
    [sessionId],
  );
  const loadTranscript = useCallback(
    (signal: AbortSignal) => api.transcript(sessionId, signal),
    [sessionId],
  );
  const session = useResource(loadSession);
  const transcript = useResource(loadTranscript);
  const [params] = useSearchParams();
  const startParam = Number(params.get("t"));
  const startAt =
    Number.isFinite(startParam) && startParam > 0 ? startParam : undefined;
  const player = useRef<ReplayHandle>(null);
  // Vị trí đang xem: theo video khi đang phát, theo chỗ vừa bấm khi chưa phát.
  const [position, setPosition] = useState(startAt ?? 0);
  const chapters = session.data?.chapters ?? [];
  const active = chapters.reduce(
    (found, chapter, index) =>
      chapter.start_s <= position + 0.5 ? index : found,
    0,
  );
  const chunks = transcript.data?.chunks ?? [];
  const playingChunk = chunks.find(
    (c) => c.start_s <= position + 0.5 && position < c.end_s,
  );
  const playerBox = useRef<HTMLDivElement>(null);
  /** Bấm chương hoặc đoạn bản ghi lời: video nhảy tới mốc đó và đưa người xem lên trình phát. */
  function jump(seconds: number) {
    setPosition(seconds);
    player.current?.seek(seconds);
    playerBox.current?.scrollIntoView?.({ behavior: "smooth", block: "start" });
  }
  return (
    <section className="study-layout" aria-label="Nội dung bài giảng">
      <div className="replay-anchor study-player" ref={playerBox}>
        <ReplayPlayer
          ref={player}
          sessionId={sessionId}
          startAt={startAt}
          onTime={setPosition}
        />
      </div>
      <AskPanel
        sessionId={sessionId}
        position={position}
        onJump={jump}
        captureFrame={() => player.current?.captureFrame() ?? null}
      />
      <div className="study-main">
        <article
          className="panel chapter-panel"
          aria-labelledby="chapters-heading"
        >
          <h2 id="chapters-heading">Nội dung buổi học</h2>
          <ErrorNotice message={session.error} retry={session.retry} />
          {session.loading && <Loading>Đang tải nội dung…</Loading>}
          <ol className="chapters">
            {chapters.map((chapter, index) => (
              <li key={`${chapter.start_s}-${index}`}>
                <button
                  className={active === index ? "active" : ""}
                  aria-current={active === index ? "true" : undefined}
                  onClick={() => jump(chapter.start_s)}
                >
                  <span className="timecode">{timestamp(chapter.start_s)}</span>
                  <span>{chapter.title}</span>
                </button>
              </li>
            ))}
          </ol>
          {session.data && !chapters.length && (
            <p className="muted">Chưa có danh sách chương.</p>
          )}
        </article>
        {session.data && (
          <article className="panel">
            <h2>Tóm tắt bài giảng</h2>
            <p className="summary-text">
              {session.data.summary || "Chưa có nội dung tóm tắt."}
            </p>
          </article>
        )}
        <article className="panel transcript">
          <h2>Bản ghi lời</h2>
          <ErrorNotice message={transcript.error} retry={transcript.retry} />
          {transcript.loading && <Loading>Đang tải bản ghi lời…</Loading>}
          <div className="transcript-chunks">
            {chunks.map((chunk) => (
              <button
                type="button"
                data-chunk={chunk.no}
                className={`transcript-chunk ${chunk === playingChunk ? "active" : ""}`}
                aria-current={chunk === playingChunk ? "true" : undefined}
                key={chunk.no}
                onClick={() => jump(chunk.start_s)}
              >
                <span className="timecode">{timestamp(chunk.start_s)}</span>
                <p>{chunk.text}</p>
              </button>
            ))}
          </div>
          {transcript.data && !transcript.data.chunks.length && (
            <p className="muted">Chưa có bản ghi lời.</p>
          )}
        </article>
        {children}
      </div>
    </section>
  );
}
