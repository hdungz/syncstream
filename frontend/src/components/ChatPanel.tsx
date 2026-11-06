import { useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";
import { useChatRoom } from "../hooks/useChatRoom";
import { errorMessage } from "../lib/errors";
import { clockTime } from "../lib/format";
import { ErrorNotice } from "./Feedback";

export function ChatPanel({
  sessionId,
  userId,
  teacher,
}: {
  sessionId: string;
  userId: string;
  teacher: boolean;
}) {
  const chat = useChatRoom(sessionId, userId);
  const [content, setContent] = useState("");
  const [busy, setBusy] = useState(false);
  const [actionId, setActionId] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const scrollRef = useRef<HTMLDivElement>(null);
  const nearBottom = useRef(true);
  useEffect(() => {
    const node = scrollRef.current;
    if (node && nearBottom.current) node.scrollTop = node.scrollHeight;
  }, [chat.messages]);
  async function submit(event: FormEvent) {
    event.preventDefault();
    setError("");
    setBusy(true);
    try {
      await chat.send(content);
      setContent("");
    } catch (error) {
      setError(errorMessage(error));
    } finally {
      setBusy(false);
    }
  }
  async function moderate(
    id: string,
    action: () => Promise<void>,
    success: string,
  ) {
    setActionId(id);
    setError("");
    setNotice("");
    try {
      await action();
      setNotice(success);
    } catch (error) {
      setError(errorMessage(error));
    } finally {
      setActionId("");
    }
  }
  const connected = chat.state === "connected" && !chat.moderated;
  return (
    <section className="chat-panel" aria-labelledby="chat-heading">
      <div className="chat-heading">
        <h2 id="chat-heading">Trò chuyện</h2>
        <span
          className={`connection ${connected ? "online" : ""}`}
          role="status"
        >
          <span aria-hidden="true">●</span>{" "}
          {chat.state === "connecting"
            ? "Đang kết nối"
            : connected
              ? "Đã kết nối"
              : "Mất kết nối"}
        </span>
      </div>

      <ErrorNotice message={chat.error || error} />
      {notice && (
        <p className="small notice success" role="status">
          {notice}
        </p>
      )}
      {chat.state === "disconnected" && !chat.moderated && (
        <button className="text-button reconnect" onClick={chat.reconnect}>
          Kết nối lại
        </button>
      )}
      <div
        className="chat-messages"
        ref={scrollRef}
        role="log"
        aria-label="Tin nhắn trong lớp"
        aria-live="polite"
        aria-relevant="additions removals"
        onScroll={() => {
          const node = scrollRef.current;
          if (node)
            nearBottom.current =
              node.scrollHeight - node.scrollTop - node.clientHeight < 80;
        }}
      >
        {chat.messages.length === 0 && (
          <div className="chat-empty">
            <p>Chưa có tin nhắn. Gửi tin nhắn để trao đổi với lớp.</p>
          </div>
        )}
        {chat.messages.map((message) => (
          <article
            className={`chat-message ${message.sender.userId === userId ? "own-message" : ""}`}
            key={message.id}
          >
            <div className="message-meta">
              <strong>
                {message.sender.attributes?.displayName || "Thành viên"}
              </strong>
              {(message.sender.attributes?.role === "teacher" ||
                (teacher && message.sender.userId === userId)) && (
                <span className="role-tag">Giáo viên</span>
              )}
              <time dateTime={message.sendTime.toISOString()}>
                {clockTime(message.sendTime)}
              </time>
            </div>
            <p>{message.content}</p>
            {teacher && connected && (
              <div className="message-actions">
                {chat.capabilities.includes("DELETE_MESSAGE") && (
                  <button
                    disabled={!!actionId}
                    onClick={() =>
                      void moderate(
                        message.id,
                        () => chat.deleteMessage(message.id),
                        "Đã xóa tin nhắn.",
                      )
                    }
                  >
                    Xóa
                  </button>
                )}
                {message.sender.userId !== userId &&
                  chat.capabilities.includes("DISCONNECT_USER") && (
                    <button
                      disabled={!!actionId}
                      onClick={() =>
                        void moderate(
                          message.id,
                          () => chat.disconnectUser(message.sender.userId),
                          "Đã ngắt kết nối thành viên.",
                        )
                      }
                    >
                      Ngắt kết nối
                    </button>
                  )}
              </div>
            )}
          </article>
        ))}
      </div>
      <form className="chat-compose" onSubmit={(event) => void submit(event)}>
        <label className="sr-only" htmlFor="chat-message">
          Tin nhắn cho lớp
        </label>
        <textarea
          id="chat-message"
          value={content}
          onChange={(event) => setContent(event.target.value)}
          maxLength={500}
          rows={2}
          placeholder={connected ? "Nhập tin nhắn…" : "Đang chờ kết nối…"}
          disabled={
            !connected || busy || !chat.capabilities.includes("SEND_MESSAGE")
          }
        />
        <div className="compose-footer">
          <span className="muted small" aria-live="off">
            {content.length}/500 ký tự
          </span>
          <button
            className="button compact"
            disabled={
              !connected ||
              busy ||
              !content.trim() ||
              !chat.capabilities.includes("SEND_MESSAGE")
            }
          >
            {busy ? "Đang gửi…" : "Gửi"}
          </button>
        </div>
      </form>
    </section>
  );
}
