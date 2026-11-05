import { useCallback } from "react";
import { api } from "../api/client";
import { useResource } from "../hooks/useResource";
import { timestamp } from "../lib/format";
import { ErrorNotice, Loading } from "./Feedback";

export function StudyMaterials({ sessionId }: { sessionId: string }) {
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
  return (
    <section className="study-materials" aria-labelledby="materials-heading">
      <div className="section-heading">
        <div>
          <span className="eyebrow">SAU BUỔI HỌC</span>
          <h2 id="materials-heading">Nội dung bài giảng</h2>
        </div>
        <span className="badge success">Sẵn sàng</span>
      </div>
      <p className="notice">
        Bản xem lại sẽ có ở giai đoạn 2. Các mốc thời gian hiện chỉ để tham
        khảo.
      </p>
      <ErrorNotice message={session.error} retry={session.retry} />
      {session.loading && <Loading>Đang tải nội dung…</Loading>}
      {session.data && (
        <div className="materials-grid">
          <article className="panel">
            <h3>Tóm tắt bài giảng</h3>
            <p className="summary-text">
              {session.data.summary || "Chưa có nội dung tóm tắt."}
            </p>
          </article>
          <article className="panel">
            <h3>Các chương</h3>
            {session.data.chapters?.length ? (
              <ol className="chapters">
                {session.data.chapters.map((chapter, index) => (
                  <li key={`${chapter.start_s}-${index}`}>
                    <span className="timecode">
                      {timestamp(chapter.start_s)}
                    </span>
                    <span>{chapter.title}</span>
                  </li>
                ))}
              </ol>
            ) : (
              <p className="muted">Chưa có danh sách chương.</p>
            )}
          </article>
        </div>
      )}
      <article className="panel transcript">
        <h3>Bản ghi lời</h3>
        <ErrorNotice message={transcript.error} retry={transcript.retry} />
        {transcript.loading && <Loading>Đang tải bản ghi lời…</Loading>}
        {transcript.data &&
          (transcript.data.chunks.length ? (
            <div className="transcript-chunks">
              {transcript.data.chunks.map((chunk) => (
                <div className="transcript-chunk" key={chunk.no}>
                  <span className="timecode">{timestamp(chunk.start_s)}</span>
                  <p>{chunk.text}</p>
                </div>
              ))}
            </div>
          ) : (
            <p className="muted">Chưa có bản ghi lời.</p>
          ))}
      </article>
    </section>
  );
}
