import type { ChatMessage } from "amazon-ivs-chat-messaging";
import type { Model } from "../api/client";
import { AppError } from "../lib/errors";
import { modulesRequest, NOT_MATCHED } from "./modules";

// Unique marker used to check that production builds contain no fixtures.
export const fixtureMarker = "SYNCSTREAM_MOCK_FIXTURE_ONLY";
type Role = "teacher" | "student";
const requestedRole = new URLSearchParams(location.search).get("role");
if (requestedRole === "teacher" || requestedRole === "student") {
  sessionStorage.setItem("mock-role", requestedRole);
  sessionStorage.removeItem("mock-signed-out");
}
export function getRole(): Role {
  return sessionStorage.getItem("mock-role") === "student"
    ? "student"
    : "teacher";
}
export function getUser() {
  const role = getRole();
  return {
    id: role === "teacher" ? "teacher-1" : "student-1",
    name: role === "teacher" ? "Nguyễn Minh Anh" : "Trần Hoàng Nam",
    email: "preview@example.edu.vn",
    role,
  };
}
export function logout() {
  sessionStorage.setItem("mock-signed-out", "1");
}
export function isSignedOut() {
  return sessionStorage.getItem("mock-signed-out") === "1";
}
export function login() {
  sessionStorage.removeItem("mock-signed-out");
}
export function switchRole(role: Role) {
  sessionStorage.setItem("mock-role", role);
  const url = new URL(location.href);
  url.searchParams.set("role", role);
  location.assign(url);
}
const created_at = "2026-11-01T00:00:00Z";
const classes: Model<"ClassOut">[] = [
  {
    id: "cloud",
    name: "Điện toán đám mây — Nhóm 1",
    my_role: "teacher",
    join_code: "CLOUD6",
    created_at,
  },
  {
    id: "web",
    name: "Phát triển ứng dụng web",
    my_role: "teacher",
    join_code: "WEB202",
    created_at,
  },
  {
    id: "data",
    name: "Cơ sở dữ liệu",
    my_role: "teacher",
    join_code: "DATA26",
    created_at,
  },
];
const status = (
  session_status: Model<"Status">["session_status"],
  recording_status: Model<"Status">["recording_status"],
  processing_status: Model<"Status">["processing_status"],
): Model<"Status"> => ({
  session_status,
  recording_status,
  processing_status,
  updated_at: created_at,
  live_at:
    session_status === "SCHEDULED"
      ? null
      : new Date(Date.now() - 47 * 60_000).toISOString(),
  stream_online: session_status === "LIVE",
});
const sessions: Model<"SessionOut">[] = [
  {
    id: "live",
    class_id: "cloud",
    title: "Tuần 9: Mở rộng hệ thống và cân bằng tải",
    scheduled_at: new Date(Date.now() - 24 * 60000).toISOString(),
    status: status("LIVE", "RECORDING", "NOT_STARTED"),
    chapters: [],
  },
  {
    id: "scheduled",
    class_id: "cloud",
    title: "Tuần 10: Thiết kế hệ thống có tính sẵn sàng cao",
    scheduled_at: "2026-11-13T02:30:00Z",
    status: status("SCHEDULED", "NONE", "NOT_STARTED"),
    chapters: [],
  },
  {
    id: "processing",
    class_id: "web",
    title: "Tuần 8: Xác thực và quản lý phiên",
    scheduled_at: "2026-11-05T06:00:00Z",
    status: status("ENDED", "RECORDED", "PROCESSING"),
    chapters: [],
  },
  {
    id: "ready",
    class_id: "cloud",
    title: "Tuần 8: Kiến trúc ứng dụng trên đám mây",
    scheduled_at: "2026-11-04T02:30:00Z",
    status: status("ENDED", "RECORDED", "READY"),
    duration_s: 3200,
    summary:
      "Buổi học giới thiệu cách phân tách ứng dụng thành các tầng độc lập: giao diện, xử lý nghiệp vụ và lưu trữ. Cân bằng tải phân phối yêu cầu giữa các máy chủ, trong khi nhóm tự động mở rộng điều chỉnh tài nguyên theo lưu lượng. Khi thiết kế, cần xác định điểm lỗi đơn, chọn chỉ số theo dõi và kiểm tra khả năng phục hồi.",
    chapters: [
      { start_s: 0, title: "Mục tiêu và kiến trúc ba tầng" },
      { start_s: 420, title: "Cân bằng tải" },
      { start_s: 1080, title: "Tự động mở rộng" },
      { start_s: 2100, title: "Thảo luận và bài tập" },
    ],
  },
  {
    id: "data-next",
    class_id: "data",
    title: "Tuần 9: Chỉ mục và tối ưu truy vấn",
    scheduled_at: "2026-11-09T06:00:00Z",
    status: status("SCHEDULED", "NONE", "NOT_STARTED"),
    chapters: [],
  },
  // Thêm vài buổi rải theo tuần (tính từ hôm nay) để lịch và học phần có nội dung khi xem thử.
  ...(
    [
      ["cloud-w7", "cloud", "Tuần 7: Mạng riêng ảo và bảo mật", -14, "READY"],
      ["cloud-w6", "cloud", "Tuần 6: Lưu trữ đối tượng và CDN", -21, "READY"],
      ["cloud-w11", "cloud", "Tuần 11: Serverless và hàng đợi", 7, "SCHEDULED"],
      ["web-w7", "web", "Tuần 7: REST API và kiểm thử", -6, "READY"],
      ["web-w9", "web", "Tuần 9: Triển khai ứng dụng web", 2, "SCHEDULED"],
      ["data-w8", "data", "Tuần 8: Giao dịch và khóa", -3, "READY"],
      ["data-w10", "data", "Tuần 10: Sao lưu và phục hồi", 5, "SCHEDULED"],
    ] as const
  ).map(([id, class_id, title, days, kind]): Model<"SessionOut"> => ({
    id,
    class_id,
    title,
    scheduled_at: new Date(
      Math.floor((Date.now() + days * 86_400_000) / 3_600_000) * 3_600_000,
    ).toISOString(),
    status:
      kind === "READY"
        ? status("ENDED", "RECORDED", "READY")
        : status("SCHEDULED", "NONE", "NOT_STARTED"),
    duration_s: kind === "READY" ? 3000 : undefined,
    summary:
      kind === "READY"
        ? `Tóm tắt tự động của buổi "${title}": các khái niệm chính, ví dụ minh họa và bài tập cuối buổi.`
        : undefined,
    chapters:
      kind === "READY"
        ? [
            { start_s: 0, title: "Giới thiệu" },
            { start_s: 900, title: "Nội dung chính" },
            { start_s: 2400, title: "Bài tập" },
          ]
        : [],
  })),
];
const demoChunks = [
  {
    no: 1,
    start_s: 0,
    end_s: 420,
    text: "Hôm nay chúng ta tìm hiểu kiến trúc ba tầng. Tách biệt giao diện, nghiệp vụ và dữ liệu giúp mỗi phần có thể được triển khai và mở rộng độc lập.",
  },
  {
    no: 2,
    start_s: 420,
    end_s: 1080,
    text: "Bộ cân bằng tải tiếp nhận yêu cầu và phân phối đến các máy chủ đang hoạt động. Kiểm tra sức khỏe giúp loại bỏ máy chủ gặp sự cố khỏi nhóm nhận yêu cầu.",
  },
  {
    no: 3,
    start_s: 1080,
    end_s: 2100,
    text: "Tự động mở rộng dựa trên chỉ số sử dụng tài nguyên. Hãy chọn một chỉ số phù hợp với ứng dụng, đặt ngưỡng mục tiêu và theo dõi thời gian khởi động máy chủ.",
  },
  {
    no: 4,
    start_s: 2100,
    end_s: 3200,
    text: "Bài tập: vẽ kiến trúc ứng dụng ba tầng, xác định điểm lỗi đơn và đề xuất cách cải thiện khả năng phục hồi.",
  },
];

function fold(text: string) {
  return text
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .replace(/đ/gi, "d")
    .toLowerCase();
}

/** Giả lập /search: tìm không phân biệt dấu trong bản ghi lời mẫu của các buổi READY của lớp. */
function search(classId: string, q: string): Model<"SearchOut"> {
  const needle = fold(q.trim());
  const hits = sessions
    .filter(
      (s) => s.class_id === classId && s.status.processing_status === "READY",
    )
    .flatMap((s) =>
      demoChunks
        .filter((c) => fold(c.text).includes(needle))
        .map((c) => {
          const at = fold(c.text).indexOf(needle);
          const snippet = `${c.text.slice(0, at)}<b>${c.text.slice(at, at + needle.length)}</b>${c.text.slice(at + needle.length)}`;
          return {
            session_id: s.id,
            session_title: s.title,
            chunk_no: c.no,
            start_s: c.start_s,
            snippet,
            rank: 1,
          };
        }),
    );
  // Giả lập phần LLM: mỗi đoạn khớp thành một khoảng thời gian (tối đa 3) kèm lời giải thích mẫu.
  const moments = hits.slice(0, 3).map((hit) => {
    const chunk = demoChunks.find((c) => c.no === hit.chunk_no)!;
    return {
      session_id: hit.session_id,
      session_title: hit.session_title,
      start_s: chunk.start_s,
      end_s: chunk.end_s,
      title: chunk.text.split(/[,.]/)[0].slice(0, 60),
      explanation: `(mẫu) Bài giảng nhắc tới "${q.trim()}" ở đây: ${chunk.text}`,
      chunk_nos: [chunk.no],
    };
  });
  return { q, hits, moments, ai_status: moments.length ? "ok" : "not_found" };
}

export function request(url: string, method: string, body: unknown): unknown {
  const handled = modulesRequest(url, method, body, getRole() === "teacher");
  if (handled !== NOT_MATCHED) return handled;
  const input = (body ?? {}) as Record<string, string>;
  if (url === "/api/classes/join") {
    const found = classes.find((c) => c.join_code === input.join_code);
    if (!found) throw new AppError("Mã lớp không hợp lệ.", 404);
    return {
      ...found,
      my_role: getRole(),
      join_code: getRole() === "teacher" ? found.join_code : undefined,
    };
  }
  if (url === "/api/classes") {
    if (method === "post") {
      const c = {
        id: `class-${Date.now()}`,
        name: input.name,
        my_role: getRole(),
        join_code: "NEW202",
        created_at,
      };
      classes.push(c);
      return c;
    }
    return classes.map((c) => ({
      ...c,
      my_role: getRole(),
      join_code: getRole() === "teacher" ? c.join_code : undefined,
    }));
  }
  const searchMatch = url.match(/^\/api\/classes\/([^/]+)\/search\?(.*)$/);
  if (searchMatch)
    return search(
      searchMatch[1],
      new URLSearchParams(searchMatch[2]).get("q") ?? "",
    );
  const classMatch = url.match(/^\/api\/classes\/([^/]+)\/sessions$/);
  if (classMatch) {
    if (method === "post") {
      const s: Model<"SessionOut"> = {
        id: `session-${Date.now()}`,
        class_id: classMatch[1],
        title: input.title,
        scheduled_at: input.scheduled_at,
        status: status("SCHEDULED", "NONE", "NOT_STARTED"),
        chapters: [],
      };
      sessions.push(s);
      return s;
    }
    return sessions.filter((s) => s.class_id === classMatch[1]);
  }
  const match = url.match(/^\/api\/sessions\/([^/]+)(?:\/(.*))?$/);
  const session = sessions.find((s) => s.id === match?.[1]);
  if (!session) throw new AppError("Không tìm thấy buổi học.", 404);
  switch (match?.[2]) {
    case undefined:
      if (method === "patch") {
        const patch = (body ?? {}) as Model<"SessionUpdate">;
        if (patch.title) session.title = patch.title;
        if (patch.scheduled_at) session.scheduled_at = patch.scheduled_at;
        return session;
      }
      if (method === "delete") {
        if (session.status.session_status === "LIVE")
          throw new AppError("Buổi học đang phát.", 409);
        sessions.splice(sessions.indexOf(session), 1);
        return undefined;
      }
      return session;
    case "status":
      return session.status;
    case "end":
      if (session.status.session_status !== "ENDED")
        session.status = {
          ...session.status,
          session_status: "ENDED",
          stream_online: false,
          recording_status:
            session.status.recording_status === "NONE" ? "NONE" : "RECORDED",
        };
      return session.status;
    case "broadcast":
      return {
        ingest_endpoint: "rtmps://preview.invalid:443/app/",
        stream_key: `${fixtureMarker}-stream-key`,
      };
    case "playback":
      if (session.status.recording_status === "RECORDED")
        return {
          mode: "replay",
          url: "https://test-streams.mux.dev/x36xhzz/x36xhzz.m3u8",
          expires_at: new Date(Date.now() + 7200000).toISOString(),
        };
      return {
        mode: "live",
        url: "https://test-streams.mux.dev/x36xhzz/x36xhzz.m3u8",
        expires_at: new Date(Date.now() + 3600000).toISOString(),
      };
    case "ask": {
      // Giả lập trợ giảng: trả lời theo đoạn đang xem, hoặc đoạn đầu tiên có từ của câu hỏi.
      const ask = (body ?? {}) as Model<"AskIn">;
      const words = fold(ask.question)
        .split(/\W+/)
        .filter((w) => w.length > 3);
      const watching =
        ask.position_s == null
          ? undefined
          : demoChunks.find(
              (c) => c.start_s <= ask.position_s! && ask.position_s! < c.end_s,
            );
      const chunk =
        demoChunks.find((c) => words.some((w) => fold(c.text).includes(w))) ??
        watching;
      if (!chunk) return { grounded: false, answer: null, citations: [] };
      return {
        grounded: true,
        answer: `(mẫu) Ở đoạn này thầy giảng: ${chunk.text}`,
        citations: [{ chunk_no: chunk.no, start_s: chunk.start_s }],
      };
    }
    case "chat-token":
      return {
        token: fixtureMarker,
        session_expires_at: new Date(Date.now() + 3600000).toISOString(),
        capabilities:
          getRole() === "teacher"
            ? ["SEND_MESSAGE", "DELETE_MESSAGE", "DISCONNECT_USER"]
            : ["SEND_MESSAGE"],
      };
    case "transcript":
      return {
        session_id: session.id,
        duration_s: 3200,
        chunks: demoChunks,
      };
    default:
      throw new AppError("Chức năng chưa có dữ liệu xem trước.", 404);
  }
}
export function seededMessages(): ChatMessage[] {
  return [
    {
      id: "seed-1",
      sender: {
        userId: "teacher-1",
        attributes: { displayName: "Nguyễn Minh Anh", role: "teacher" },
      },
      content: "Các em mở tài liệu tuần 9, phần cân bằng tải nhé.",
      sendTime: new Date(Date.now() - 180000),
    },
    {
      id: "seed-2",
      sender: { userId: "student-2", attributes: { displayName: "Lê Thu Hà" } },
      content: "Thầy cho em hỏi khi nào hệ thống thêm máy chủ ạ?",
      sendTime: new Date(Date.now() - 120000),
    },
    {
      id: "seed-3",
      sender: {
        userId: "student-1",
        attributes: { displayName: "Trần Hoàng Nam" },
      },
      content: "Em đã mở tài liệu rồi ạ.",
      sendTime: new Date(Date.now() - 60000),
    },
  ] as ChatMessage[];
}
