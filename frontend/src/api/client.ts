import { fetchAuthSession } from "aws-amplify/auth";
import type { paths, components } from "./schema";
import { AppError } from "../lib/errors";

export type Model<K extends keyof components["schemas"]> =
  components["schemas"][K];
type Method = "get" | "post";
type JsonContent<T> = T extends { content: { "application/json": infer J } }
  ? J
  : never;
type Body<T> = T extends { requestBody: infer B } ? JsonContent<B> : never;
type Result<T> = T extends { responses: infer R }
  ? JsonContent<R[Extract<keyof R, 200 | 201>]>
  : never;

export const unauthorizedEvent = "syncstream:unauthorized";
function unauthorized(): never {
  window.dispatchEvent(new Event(unauthorizedEvent));
  throw new AppError(
    "Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại.",
    401,
  );
}

export async function accessToken(): Promise<string> {
  try {
    const session = await fetchAuthSession();
    if (!session.tokens?.accessToken) return unauthorized();
    return session.tokens.accessToken.toString();
  } catch (error) {
    if (error instanceof AppError) throw error;
    if (
      error instanceof Error &&
      [
        "UserUnAuthenticatedException",
        "NotAuthorizedException",
        "InitiateAuthException",
      ].includes(error.name)
    ) {
      return unauthorized();
    }
    throw error;
  }
}

export async function request<
  P extends keyof paths,
  M extends keyof paths[P] & Method,
>(
  path: P,
  method: M,
  options: {
    params?: Record<string, string>;
    query?: Record<string, string>;
    body?: Body<paths[P][M]>;
    signal?: AbortSignal;
  } = {},
): Promise<Result<paths[P][M]>> {
  let url: string = path;
  for (const [key, value] of Object.entries(options.params ?? {})) {
    url = url.replace(`{${key}}`, encodeURIComponent(value));
  }
  if (options.query) url += `?${new URLSearchParams(options.query)}`;
  if (import.meta.env.DEV && import.meta.env.VITE_MOCK === "1") {
    const mock = await import("../mock/fixtures");
    options.signal?.throwIfAborted();
    return mock.request(url, method, options.body) as Result<paths[P][M]>;
  }
  const token = await accessToken();
  const response = await fetch(url, {
    method: method.toUpperCase(),
    credentials: "same-origin",
    signal: options.signal,
    headers: {
      Authorization: `Bearer ${token}`,
      ...(options.body ? { "Content-Type": "application/json" } : {}),
    },
    body: options.body ? JSON.stringify(options.body) : undefined,
    cache: "no-store",
  });
  if (response.status === 401) return unauthorized();
  if (!response.ok) {
    const messages: Record<number, string> = {
      403: "Bạn không có quyền thực hiện thao tác này.",
      404: "Không tìm thấy nội dung hoặc bạn chưa tham gia lớp học này.",
      409: "Nội dung chưa sẵn sàng hoặc trạng thái vừa thay đổi. Vui lòng thử lại.",
      422: "Thông tin chưa hợp lệ. Vui lòng kiểm tra lại các trường.",
      429: "Có quá nhiều yêu cầu. Vui lòng thử lại sau ít phút.",
      503: "Dịch vụ đang bận, vui lòng thử lại sau ít giây.",
    };
    throw new AppError(
      messages[response.status] ??
        "Máy chủ chưa thể xử lý yêu cầu. Vui lòng thử lại.",
      response.status,
    );
  }
  return response.json() as Promise<Result<paths[P][M]>>;
}

export const api = {
  classes: (signal?: AbortSignal) => request("/api/classes", "get", { signal }),
  createClass: (body: Model<"ClassCreate">) =>
    request("/api/classes", "post", { body }),
  joinClass: (body: Model<"ClassJoin">) =>
    request("/api/classes/join", "post", { body }),
  sessions: (id: string, signal?: AbortSignal) =>
    request("/api/classes/{class_id}/sessions", "get", {
      params: { class_id: id },
      signal,
    }),
  createSession: (id: string, body: Model<"SessionCreate">) =>
    request("/api/classes/{class_id}/sessions", "post", {
      params: { class_id: id },
      body,
    }),
  session: (id: string, signal?: AbortSignal) =>
    request("/api/sessions/{session_id}", "get", {
      params: { session_id: id },
      signal,
    }),
  status: (id: string, signal?: AbortSignal) =>
    request("/api/sessions/{session_id}/status", "get", {
      params: { session_id: id },
      signal,
    }),
  broadcast: (id: string, signal?: AbortSignal) =>
    request("/api/sessions/{session_id}/broadcast", "get", {
      params: { session_id: id },
      signal,
    }),
  endSession: (id: string) =>
    request("/api/sessions/{session_id}/end", "post", {
      params: { session_id: id },
    }),
  playback: (id: string, signal?: AbortSignal) =>
    request("/api/sessions/{session_id}/playback", "get", {
      params: { session_id: id },
      signal,
    }),
  chatToken: (id: string, signal?: AbortSignal) =>
    request("/api/sessions/{session_id}/chat-token", "post", {
      params: { session_id: id },
      signal,
    }),
  search: (classId: string, q: string, signal?: AbortSignal) =>
    request("/api/classes/{class_id}/search", "get", {
      params: { class_id: classId },
      query: { q },
      signal,
    }),
  ask: (id: string, body: Model<"AskIn">, signal?: AbortSignal) =>
    request("/api/sessions/{session_id}/ask", "post", {
      params: { session_id: id },
      body,
      signal,
    }),
  transcript: (id: string, signal?: AbortSignal) =>
    request("/api/sessions/{session_id}/transcript", "get", {
      params: { session_id: id },
      signal,
    }),
};
