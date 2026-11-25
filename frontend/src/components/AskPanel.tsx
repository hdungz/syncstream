import { useEffect, useRef, useState } from "react";
import { api } from "../api/client";
import type { Model } from "../api/client";
import { AppError } from "../lib/errors";
import { timestamp } from "../lib/format";
import { Icon } from "./Icon";

type Message =
  | { role: "student"; text: string; at: number; frame?: string | null }
  | { role: "assistant"; answer: Model<"AskOut"> };

const SUGGESTIONS = [
  "Đoạn này đang giảng gì?",
  "Giải thích lại ý vừa nói cho dễ hiểu hơn",
  "Cho mình một ví dụ về nội dung này",
];

/**
 * Trợ giảng AI (FR-15) ở cột phải trang xem lại. Mỗi câu hỏi gửi kèm vị trí đang xem để hỏi được "đoạn này",
 * và 4 lượt hỏi đáp gần nhất cho câu hỏi nối tiếp. Dẫn nguồn là mốc thời gian, bấm vào thì video nhảy tới đó.
 */
export function AskPanel({
  sessionId,
  position,
  onJump,
  captureFrame,
}: {
  sessionId: string;
  position: number;
  onJump: (seconds: number) => void;
  /** Chụp khung hình video đang hiện (JPEG base64) để trợ giảng đọc bảng, slide; null nếu chưa có hình. */
  captureFrame?: () => string | null;
}) {
  const [messages, setMessages] = useState<Message[]>([]);
  const [draft, setDraft] = useState("");
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  const [failed, setFailed] = useState<{
    text: string;
    at: number;
    frame: string | null;
  }>();
  const [withFrame, setWithFrame] = useState(true);
  const log = useRef<HTMLDivElement>(null);
  const abort = useRef<AbortController>();

  useEffect(() => () => abort.current?.abort(), []);
  useEffect(() => {
    const box = log.current;
    if (box) box.scrollTop = box.scrollHeight;
  }, [messages, pending]);

  function history(): Model<"AskTurn">[] {
    const turns: Model<"AskTurn">[] = [];
    messages.forEach((message, index) => {
      const next = messages[index + 1];
      if (message.role === "student" && next?.role === "assistant")
        turns.push({ question: message.text, answer: next.answer.answer });
    });
    return turns.slice(-4);
  }

  async function send(
    text: string,
    at = position,
    frame: string | null | undefined = undefined,
  ) {
    const question = text.trim();
    if (question.length < 3 || pending) return;
    // Chụp đúng lúc bấm gửi; "Hỏi lại" dùng lại ảnh của lần trước.
    const image =
      frame !== undefined
        ? frame
        : withFrame
          ? (captureFrame?.() ?? null)
          : null;
    const turns = history();
    setMessages((list) => [
      ...list,
      {
        role: "student",
        text: question,
        at,
        frame: withFrame || frame ? image : undefined,
      },
    ]);
    setDraft("");
    setError("");
    setFailed(undefined);
    setPending(true);
    abort.current = new AbortController();
    try {
      const answer = await api.ask(
        sessionId,
        {
          question,
          position_s: at,
          history: turns,
          ...(image ? { frame: { format: "jpeg" as const, data: image } } : {}),
        },
        abort.current.signal,
      );
      setMessages((list) => [...list, { role: "assistant", answer }]);
    } catch (reason) {
      if (abort.current.signal.aborted) return;
      // Bỏ câu hỏi vừa thêm để "Hỏi lại" không lặp tin nhắn.
      setMessages((list) => list.slice(0, -1));
      setFailed({ text: question, at, frame: image });
      setError(
        // 503 ở đây là trợ giảng chưa trả lời được câu này (LLM lỗi hoặc trả kết quả hỏng), không phải hệ thống bận.
        reason instanceof AppError && reason.status === 503
          ? "Trợ giảng chưa trả lời được câu này. Bạn bấm Hỏi lại nhé."
          : reason instanceof Error
            ? reason.message
            : "Chưa hỏi được, vui lòng thử lại.",
      );
    } finally {
      setPending(false);
    }
  }

  return (
    <section className="assistant" aria-labelledby="assistant-heading">
      <header className="assistant-head">
        <h2 id="assistant-heading">Trợ giảng AI</h2>
        <span className="assistant-position" title="Vị trí đang xem">
          <Icon name="clock" size={14} />
          Đang xem {timestamp(position)}
        </span>
      </header>
      <div
        className="assistant-log"
        ref={log}
        role="log"
        aria-live="polite"
        aria-label="Hội thoại với trợ giảng"
      >
        {messages.length === 0 && !pending && (
          <div className="assistant-intro">
            <p>
              Hỏi về nội dung buổi học. Trợ giảng biết bạn đang xem tới đâu và
              chỉ trả lời theo bài giảng, kèm mốc thời gian để xem lại.
            </p>
            <div className="assistant-suggestions">
              {SUGGESTIONS.map((text) => (
                <button
                  type="button"
                  key={text}
                  className="chip"
                  onClick={() => void send(text)}
                >
                  {text}
                </button>
              ))}
            </div>
          </div>
        )}
        {messages.map((message, index) =>
          message.role === "student" ? (
            <div className="bubble student" key={index}>
              {message.frame && (
                <img
                  className="bubble-frame"
                  src={`data:image/jpeg;base64,${message.frame}`}
                  alt={`Khung hình tại ${timestamp(message.at)}`}
                />
              )}
              <p>{message.text}</p>
              <span className="bubble-meta">
                tại {timestamp(message.at)}
                {message.frame === null && " · chưa chụp được khung hình"}
              </span>
            </div>
          ) : (
            <div
              className={`bubble assistant-reply${message.answer.grounded ? "" : " not-found"}`}
              key={index}
            >
              <p>
                {message.answer.grounded
                  ? message.answer.answer
                  : "Không tìm thấy nội dung này trong bài giảng. Bạn thử hỏi cách khác hoặc tua tới đoạn liên quan rồi hỏi lại."}
              </p>
              {message.answer.citations.length > 0 && (
                <div className="citations" aria-label="Dẫn nguồn">
                  {message.answer.citations.map((citation) => (
                    <button
                      type="button"
                      className="citation"
                      key={citation.chunk_no}
                      onClick={() => onJump(citation.start_s)}
                      aria-label={`Xem tại ${timestamp(citation.start_s)}`}
                    >
                      <Icon name="play" size={12} />
                      {timestamp(citation.start_s)}
                    </button>
                  ))}
                </div>
              )}
            </div>
          ),
        )}
        {pending && (
          <div
            className="bubble assistant-reply typing"
            aria-label="Đang trả lời"
          >
            <p>Đang đọc bài giảng…</p>
          </div>
        )}
      </div>
      {error && (
        <div className="assistant-error" role="alert">
          <span>{error}</span>
          {failed && (
            <button
              type="button"
              className="link-button"
              onClick={() => void send(failed.text, failed.at, failed.frame)}
            >
              Hỏi lại
            </button>
          )}
        </div>
      )}
      {captureFrame && (
        <div className="assistant-options">
          <button
            type="button"
            className="chip frame-toggle"
            aria-pressed={withFrame}
            onClick={() => setWithFrame((on) => !on)}
            title="Trợ giảng xem được bảng, slide, công thức đang hiện trên video"
          >
            <Icon name="image" size={14} />
            Gửi kèm khung hình đang xem
          </button>
        </div>
      )}
      <form
        className="assistant-compose"
        onSubmit={(event) => {
          event.preventDefault();
          void send(draft);
        }}
      >
        <label className="sr-only" htmlFor="assistant-question">
          Câu hỏi cho trợ giảng
        </label>
        <textarea
          id="assistant-question"
          rows={2}
          maxLength={500}
          value={draft}
          placeholder="Hỏi về đoạn đang xem hoặc cả buổi…"
          onChange={(event) => setDraft(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === "Enter" && !event.shiftKey) {
              event.preventDefault();
              void send(draft);
            }
          }}
        />
        <button
          className="button"
          disabled={pending || draft.trim().length < 3}
        >
          Gửi
        </button>
      </form>
    </section>
  );
}
