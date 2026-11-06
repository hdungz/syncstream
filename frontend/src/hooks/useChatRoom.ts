import { useCallback, useEffect, useRef, useState } from "react";
import {
  ChatRoom,
  DeleteMessageRequest,
  DisconnectUserRequest,
  SendMessageRequest,
} from "amazon-ivs-chat-messaging";
import type { ChatMessage, ConnectionState } from "amazon-ivs-chat-messaging";
import { api } from "../api/client";
import type { Model } from "../api/client";
import { config } from "../config";
import { AppError, errorMessage } from "../lib/errors";

type Capability = Model<"ChatTokenOut">["capabilities"][number];

export function useChatRoom(sessionId: string, userId: string) {
  const roomRef = useRef<ChatRoom>();
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [state, setState] = useState<ConnectionState>("connecting");
  const [error, setError] = useState("");
  const [capabilities, setCapabilities] = useState<Capability[]>([]);
  const [revision, setRevision] = useState(0);
  const [moderated, setModerated] = useState(false);

  useEffect(() => {
    let disposed = false;
    const controller = new AbortController();
    setMessages([]);
    setCapabilities([]);
    setError("");
    setModerated(false);
    setState("connecting");
    if (import.meta.env.DEV && import.meta.env.VITE_MOCK === "1") {
      void import("../mock/fixtures")
        .then(async (mock) => {
          const token = await api.chatToken(sessionId, controller.signal);
          if (disposed) return;
          setMessages(mock.seededMessages());
          setCapabilities(token.capabilities);
          setState("connected");
        })
        .catch((error) => {
          if (!disposed) setError(errorMessage(error));
        });
      return () => {
        disposed = true;
        controller.abort();
      };
    }
    const room = new ChatRoom({
      regionOrUrl: config.region,
      maxReconnectAttempts: 3,
      tokenProvider: async () => {
        try {
          const result = await api.chatToken(sessionId, controller.signal);
          if (disposed) throw new AppError("Kết nối đã đóng.");
          setCapabilities(result.capabilities);
          // The SDK schedules reconnects from tokenExpirationTime. With fresh one-use tokens,
          // use the session deadline until the API exposes the token deadline separately.
          const expiration = new Date(result.session_expires_at);
          return {
            token: result.token,
            sessionExpirationTime: expiration,
            tokenExpirationTime: expiration,
          };
        } catch (error) {
          if (!disposed) setError(errorMessage(error));
          throw error;
        }
      },
    });
    room.logLevel = "error";
    // Avoid the SDK logging connection tokens in its default debug logger.
    room.logger = { debug() {}, info() {}, error() {} };
    roomRef.current = room;
    const removeListeners = [
      room.addListener("connecting", () => setState("connecting")),
      room.addListener("connect", () => {
        setState("connected");
        setError("");
      }),
      room.addListener("disconnect", (reason) => {
        setState("disconnected");
        if (reason === "serverDisconnect") {
          setModerated(true);
          setError("Bạn đã được ngắt kết nối khỏi phòng chat.");
        } else if (reason !== "clientDisconnect")
          setError("Mất kết nối trò chuyện. Vui lòng thử kết nối lại.");
      }),
      room.addListener("message", (message) =>
        setMessages((previous) =>
          previous.some((item) => item.id === message.id)
            ? previous
            : [...previous, message].slice(-300),
        ),
      ),
      room.addListener("messageDelete", (event) =>
        setMessages((previous) =>
          previous.filter((item) => item.id !== event.messageId),
        ),
      ),
      room.addListener("userDisconnect", (event) => {
        if (event.userId === userId) {
          setModerated(true);
          setError("Bạn đã được ngắt kết nối khỏi phòng chat.");
        }
      }),
    ];
    try {
      room.connect();
    } catch (error) {
      setState("disconnected");
      setError(errorMessage(error));
    }
    return () => {
      disposed = true;
      controller.abort();
      removeListeners.forEach((remove) => remove());
      room.disconnect();
      roomRef.current = undefined;
    };
  }, [sessionId, userId, revision]);

  const reconnect = useCallback(() => setRevision((n) => n + 1), []);
  async function send(content: string) {
    if (import.meta.env.DEV && import.meta.env.VITE_MOCK === "1") {
      if (
        !content.trim() ||
        content.length > 500 ||
        !capabilities.includes("SEND_MESSAGE")
      )
        throw new AppError(
          "Tin nhắn cần từ 1 đến 500 ký tự và quyền gửi tin nhắn.",
        );
      const mock = await import("../mock/fixtures");
      const user = mock.getUser();
      const message = {
        id: crypto.randomUUID(),
        sender: {
          userId,
          attributes: { displayName: user.name, role: user.role },
        },
        content: content.trim(),
        sendTime: new Date(),
      } as ChatMessage;
      setMessages((previous) => [...previous, message].slice(-300));
      return;
    }
    const room = roomRef.current;
    if (!room || room.state !== "connected")
      throw new AppError("Trò chuyện chưa kết nối. Vui lòng thử lại.");
    if (!content.trim() || content.length > 500)
      throw new AppError("Tin nhắn cần từ 1 đến 500 ký tự.");
    if (!capabilities.includes("SEND_MESSAGE"))
      throw new AppError("Bạn chưa có quyền gửi tin nhắn.");
    await room.sendMessage(new SendMessageRequest(content.trim()));
  }
  async function deleteMessage(id: string) {
    if (import.meta.env.DEV && import.meta.env.VITE_MOCK === "1") {
      if (!capabilities.includes("DELETE_MESSAGE"))
        throw new AppError("Bạn không có quyền xóa tin nhắn.");
      setMessages((previous) =>
        previous.filter((message) => message.id !== id),
      );
      return;
    }
    if (!roomRef.current || !capabilities.includes("DELETE_MESSAGE"))
      throw new AppError("Bạn không có quyền xóa tin nhắn.");
    await roomRef.current.deleteMessage(
      new DeleteMessageRequest(id, "Vi phạm nội quy lớp học"),
    );
    setMessages((previous) => previous.filter((item) => item.id !== id));
  }
  async function disconnectUser(id: string) {
    if (import.meta.env.DEV && import.meta.env.VITE_MOCK === "1") {
      if (!capabilities.includes("DISCONNECT_USER"))
        throw new AppError("Bạn không có quyền ngắt kết nối thành viên.");
      setMessages((previous) =>
        previous.filter((message) => message.sender.userId !== id),
      );
      return;
    }
    if (!roomRef.current || !capabilities.includes("DISCONNECT_USER"))
      throw new AppError("Bạn không có quyền ngắt kết nối thành viên.");
    await roomRef.current.disconnectUser(
      new DisconnectUserRequest(id, "Vi phạm nội quy lớp học"),
    );
  }
  return {
    messages,
    state,
    error,
    capabilities,
    moderated,
    reconnect,
    send,
    deleteMessage,
    disconnectUser,
  };
}
