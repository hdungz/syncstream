import { useCallback, useRef, useState } from "react";
import type { ReactNode } from "react";
import { api } from "../api/client";
import { useResource } from "../hooks/useResource";
import { timestamp } from "../lib/format";
import { ErrorNotice, Loading } from "./Feedback";
import { PlayerPlaceholder } from "./LivePlayer";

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
  const [active, setActive] = useState(0);
  const transcriptRef = useRef<HTMLDivElement>(null);
  const activeChapter = session.data?.chapters?.[active];
  const nextChapter = session.data?.chapters?.[active + 1];
  return (
    <section className="study-layout" aria-label="Nội dung bài giảng">
      <aside className="chapter-sidebar" aria-labelledby="chapters-heading">
        <h2 id="chapters-heading">Nội dung buổi học</h2>
        <ErrorNotice message={session.error} retry={session.retry} />
        {session.loading && <Loading>Đang tải nội dung…</Loading>}
        <ol className="chapters">
          {session.data?.chapters?.map((chapter, index) => (
            <li key={`${chapter.start_s}-${index}`}>
              <button
                className={active === index ? "active" : ""}
                aria-current={active === index ? "true" : undefined}
                onClick={() => {
                  setActive(index);
                  const chunks = transcript.data?.chunks ?? [];
                  const chunk =
                    chunks.find((c) => c.end_s > chapter.start_s) ??
                    chunks.at(-1);
                  if (chunk)
                    transcriptRef.current
                      ?.querySelector(`[data-chunk="${chunk.no}"]`)
                      ?.scrollIntoView({ behavior: "smooth", block: "center" });
                }}
              >
                <span className="timecode">{timestamp(chapter.start_s)}</span>
                <span>{chapter.title}</span>
              </button>
            </li>
          ))}
        </ol>
        {session.data && !session.data.chapters?.length && (
          <p className="muted">Chưa có danh sách chương.</p>
        )}
        <p className="small muted chapter-hint">
          Chọn chương để đọc phần bản ghi lời tương ứng.
        </p>
      </aside>
      <div className="study-main">
        <PlayerPlaceholder
          title="Buổi học đã kết thúc"
          subtitle="Bản xem lại sẽ có ở giai đoạn 2"
        />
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
          <div className="transcript-chunks" ref={transcriptRef}>
            {transcript.data?.chunks.map((chunk) => (
              <div
                data-chunk={chunk.no}
                className={`transcript-chunk ${activeChapter && chunk.end_s > activeChapter.start_s && (!nextChapter || chunk.start_s < nextChapter.start_s) ? "active" : ""}`}
                key={chunk.no}
              >
                <span className="timecode">{timestamp(chunk.start_s)}</span>
                <p>{chunk.text}</p>
              </div>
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
