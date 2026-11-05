// @vitest-environment jsdom
import { act, cleanup, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { ChatRoomConfig, ChatMessage } from "amazon-ivs-chat-messaging";
import { ChatRoom } from "amazon-ivs-chat-messaging";
import { api } from "../api/client";
import { useChatRoom } from "./useChatRoom";

const { room, listeners } = vi.hoisted(() => {
  const listeners = new Map<string, (event: unknown) => void>();
  return {
    listeners,
    room: {
      state: "connected",
      logLevel: "debug",
      logger: {},
      connect: vi.fn(),
      disconnect: vi.fn(),
      sendMessage: vi.fn(),
      deleteMessage: vi.fn(),
      disconnectUser: vi.fn(),
      addListener: vi.fn((name: string, callback: (event: unknown) => void) => {
        listeners.set(name, callback);
        return () => listeners.delete(name);
      }),
    },
  };
});
vi.mock("amazon-ivs-chat-messaging", async (importOriginal) => {
  const original =
    await importOriginal<typeof import("amazon-ivs-chat-messaging")>();
  return {
    ...original,
    ChatRoom: vi.fn(function () {
      return room;
    }),
  };
});
vi.mock("../config", () => ({ config: { region: "ap-south-1" } }));
vi.mock("../api/client", () => ({ api: { chatToken: vi.fn() } }));

beforeEach(() => {
  vi.clearAllMocks();
  listeners.clear();
  vi.mocked(api.chatToken).mockResolvedValue({
    token: "one-use-token",
    session_expires_at: "2026-11-06T03:30:00Z",
    capabilities: ["SEND_MESSAGE", "DELETE_MESSAGE", "DISCONNECT_USER"],
  });
});
afterEach(cleanup);
function tokenProvider() {
  return (vi.mocked(ChatRoom).mock.calls[0][0] as ChatRoomConfig).tokenProvider;
}
const message: ChatMessage = {
  id: "m1",
  sender: { userId: "other", attributes: { displayName: "Trần Hoàng" } },
  content: "Xin chào",
  sendTime: new Date(),
};

describe("IVS chat integration", () => {
  it("fetches a fresh one-use token for every connection and maps SDK expiration dates", async () => {
    renderHook(() => useChatRoom("s1", "me"));
    let token;
    await act(async () => {
      token = await tokenProvider()();
    });
    expect(token).toEqual({
      token: "one-use-token",
      sessionExpirationTime: new Date("2026-11-06T03:30:00Z"),
      tokenExpirationTime: new Date("2026-11-06T03:30:00Z"),
    });
    await act(async () => {
      await tokenProvider()();
    });
    expect(api.chatToken).toHaveBeenCalledTimes(2);
    expect(vi.mocked(ChatRoom).mock.calls[0][0].regionOrUrl).toBe("ap-south-1");
  });
  it("deduplicates incoming messages, applies remote deletion, and cleans up listeners", () => {
    const hook = renderHook(() => useChatRoom("s1", "me"));
    act(() => {
      listeners.get("message")?.(message);
      listeners.get("message")?.(message);
    });
    expect(hook.result.current.messages).toHaveLength(1);
    expect(hook.result.current.messages[0].sender.attributes?.displayName).toBe(
      "Trần Hoàng",
    );
    act(() => {
      listeners.get("messageDelete")?.({ messageId: "m1" });
    });
    expect(hook.result.current.messages).toHaveLength(0);
    hook.unmount();
    expect(room.disconnect).toHaveBeenCalledOnce();
    expect(listeners.size).toBe(0);
  });
  it("sends moderation requests only with capabilities and caps messages at 500 characters", async () => {
    const hook = renderHook(() => useChatRoom("s1", "me"));
    await expect(hook.result.current.deleteMessage("m1")).rejects.toThrow(
      "quyền",
    );
    await act(async () => {
      await tokenProvider()();
    });
    await expect(hook.result.current.send("x".repeat(501))).rejects.toThrow(
      "500",
    );
    await act(async () => {
      await hook.result.current.send("Xin chào");
      await hook.result.current.deleteMessage("m1");
      await hook.result.current.disconnectUser("other");
    });
    expect(room.sendMessage).toHaveBeenCalledWith(
      expect.objectContaining({ content: "Xin chào" }),
    );
    expect(room.deleteMessage).toHaveBeenCalledWith(
      expect.objectContaining({ id: "m1" }),
    );
    expect(room.disconnectUser).toHaveBeenCalledWith(
      expect.objectContaining({ userId: "other" }),
    );
  });
  it("marks server moderation so the UI does not reconnect automatically", () => {
    const hook = renderHook(() => useChatRoom("s1", "me"));
    act(() => {
      listeners.get("disconnect")?.("serverDisconnect");
    });
    expect(hook.result.current.moderated).toBe(true);
    expect(hook.result.current.state).toBe("disconnected");
  });
});
