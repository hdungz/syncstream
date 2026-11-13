// @vitest-environment jsdom
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { signUp, confirmSignUp, resendSignUpCode } from "aws-amplify/auth";
import { api } from "./api/client";
import { useAuth } from "./hooks/useAuth";
import { App } from "./App";

vi.mock("./config", () => ({ config: { region: "ap-south-1" } }));
vi.mock("./hooks/useAuth", () => ({ useAuth: vi.fn() }));
vi.mock("aws-amplify/auth", () => ({
  fetchAuthSession: vi.fn(async () => ({})),
  getCurrentUser: vi.fn(async () => ({})),
  fetchUserAttributes: vi.fn(async () => ({})),
  signOut: vi.fn(),
  signUp: vi.fn(),
  confirmSignUp: vi.fn(),
  resendSignUpCode: vi.fn(),
  signIn: vi.fn(),
}));
vi.mock("./api/client", () => ({
  unauthorizedEvent: "syncstream:unauthorized",
  api: {
    classes: vi.fn(),
    session: vi.fn(),
    sessions: vi.fn(),
    status: vi.fn(),
    transcript: vi.fn(),
    playback: vi.fn(),
    broadcast: vi.fn(),
    modules: vi.fn().mockResolvedValue([]),
  },
}));
vi.mock("./hooks/useChatRoom", () => ({
  useChatRoom: () => ({
    messages: [],
    state: "connected",
    capabilities: ["SEND_MESSAGE", "DELETE_MESSAGE", "DISCONNECT_USER"],
    error: "",
    moderated: false,
    reconnect: vi.fn(),
    send: vi.fn(),
    deleteMessage: vi.fn(),
    disconnectUser: vi.fn(),
  }),
}));
vi.mock("amazon-ivs-player", () => ({ isPlayerSupported: false }));
const final = {
  session_status: "ENDED" as const,
  recording_status: "RECORDED" as const,
  processing_status: "READY" as const,
  updated_at: "2026-11-06T00:00:00Z",
  stream_online: false,
};
const session = {
  id: "s1",
  class_id: "c1",
  title: "Auto Scaling",
  scheduled_at: "2026-11-06T02:30:00Z",
  status: final,
  summary: "Tự động điều chỉnh số lượng máy chủ.",
  chapters: [{ title: "Target tracking", start_s: 90 }],
};
const user = {
  id: "u1",
  name: "Nguyễn Minh Anh",
  email: "anh@example.edu.vn",
  role: "student" as const,
};
const auth = {
  user,
  loading: false,
  error: "",
  refresh: vi.fn(),
  logout: vi.fn(),
};

function open(path: string) {
  window.history.replaceState(null, "", path);
  render(<App />);
}
beforeEach(() => {
  vi.clearAllMocks();
  HTMLDialogElement.prototype.showModal = function () {
    this.setAttribute("open", "");
  };
  HTMLDialogElement.prototype.close = function () {
    this.removeAttribute("open");
  };
  vi.mocked(useAuth).mockReturnValue(auth);
  vi.mocked(api.classes).mockResolvedValue([
    {
      id: "c1",
      name: "Điện toán đám mây",
      my_role: "student",
      created_at: "2026-11-01T00:00:00Z",
    },
  ]);
  vi.mocked(api.session).mockResolvedValue(session);
  vi.mocked(api.sessions).mockResolvedValue([session]);
  vi.mocked(api.status).mockResolvedValue(final);
  vi.mocked(api.transcript).mockResolvedValue({
    session_id: "s1",
    duration_s: 180,
    chunks: [
      { no: 1, start_s: 0, end_s: 10, text: "Chào mừng đến với bài giảng." },
    ],
  });
});
afterEach(cleanup);

describe("Vietnamese app flows", () => {
  it("redirects a signed-out student to login and retains the requested route", async () => {
    vi.mocked(useAuth).mockReturnValue({ ...auth, user: null });
    open("/sessions/s1");
    await screen.findByRole("heading", { name: "Đăng nhập" });
    expect(window.location.pathname).toBe("/login");
    expect(window.history.state.usr.from).toBe("/sessions/s1");
    expect(api.session).not.toHaveBeenCalled();
  });
  it("displays student classes with join form and hides class creation", async () => {
    open("/");
    await screen.findByRole("heading", { name: "Điện toán đám mây" });
    fireEvent.click(screen.getByRole("button", { name: "Tham gia lớp" }));
    expect(screen.getByRole("dialog", { name: "Tham gia lớp" })).toBeDefined();
    expect(screen.getByLabelText("Mã tham gia")).toBeDefined();
    expect(screen.queryByRole("heading", { name: "Tạo lớp" })).toBeNull();
  });
  it("does not show teacher controls in a class where a teacher is only enrolled as a student", async () => {
    vi.mocked(useAuth).mockReturnValue({
      ...auth,
      user: { ...user, role: "teacher" },
    });
    open("/classes/c1");
    await screen.findByRole("heading", { name: "Điện toán đám mây" });
    expect(screen.queryByRole("heading", { name: "Tạo buổi học" })).toBeNull();
    expect(screen.queryByLabelText("Mã lớp")).toBeNull();
  });
  it("loads READY summary, chapters and transcript with the replay player", async () => {
    vi.mocked(api.playback).mockResolvedValue({
      mode: "replay",
      url: "https://example.invalid/ivs/v1/1/c/master.m3u8",
      expires_at: "2099-01-01T00:00:00Z",
    });
    open("/sessions/s1");
    await screen.findByText("Tự động điều chỉnh số lượng máy chủ.");
    await screen.findByText("Chào mừng đến với bài giảng.");
    expect(screen.getByText("Target tracking")).toBeDefined();
    expect(screen.getByText("01:30")).toBeDefined();
    await waitFor(() =>
      expect(api.playback).toHaveBeenCalledWith("s1", expect.anything()),
    );
    await waitFor(() =>
      expect(screen.getByLabelText("Bản ghi buổi học").tagName).toBe("VIDEO"),
    );
    // Bấm một đoạn bản ghi lời thì đoạn đó thành vị trí đang xem.
    const chunk = screen.getByRole("button", {
      name: /Chào mừng đến với bài giảng/,
    });
    fireEvent.click(chunk);
    expect(chunk.getAttribute("aria-current")).toBe("true");
  });
  it("shows an ended notice without a video if playback reports replay during a live transition", async () => {
    const live = {
      ...final,
      session_status: "LIVE" as const,
      processing_status: "NOT_STARTED" as const,
    };
    vi.mocked(api.session).mockResolvedValue({ ...session, status: live });
    vi.mocked(api.status).mockResolvedValue(live);
    vi.mocked(api.playback).mockResolvedValue({
      mode: "replay",
      url: "https://example.invalid/replay.m3u8",
      expires_at: "2099-01-01T00:00:00Z",
    });
    open("/sessions/s1");
    await screen.findByRole("heading", {
      name: "Buổi học vừa kết thúc",
    });
    expect(document.querySelector("video")).toBeNull();
  });
  it("registers required email and name attributes, then confirms the emailed code", async () => {
    vi.mocked(useAuth).mockReturnValue({ ...auth, user: null });
    vi.mocked(signUp).mockResolvedValue({
      isSignUpComplete: false,
      nextStep: {
        signUpStep: "CONFIRM_SIGN_UP",
        codeDeliveryDetails: { deliveryMedium: "EMAIL" },
      },
    });
    vi.mocked(confirmSignUp).mockResolvedValue({
      isSignUpComplete: true,
      nextStep: { signUpStep: "DONE" },
    });
    vi.mocked(resendSignUpCode).mockResolvedValue({ deliveryMedium: "EMAIL" });
    open("/signup");
    fireEvent.change(screen.getByLabelText("Họ tên"), {
      target: { value: "Nguyễn Minh Anh" },
    });
    fireEvent.change(screen.getByLabelText("Email"), {
      target: { value: "anh@example.edu.vn" },
    });
    fireEvent.change(screen.getByLabelText("Mật khẩu"), {
      target: { value: "matkhau123" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Tạo tài khoản" }));
    await screen.findByRole("heading", { name: "Xác nhận email" });
    expect(signUp).toHaveBeenCalledWith({
      username: "anh@example.edu.vn",
      password: "matkhau123",
      options: {
        userAttributes: {
          name: "Nguyễn Minh Anh",
          email: "anh@example.edu.vn",
        },
      },
    });
    fireEvent.click(screen.getByRole("button", { name: "Gửi lại mã" }));
    await waitFor(() =>
      expect(resendSignUpCode).toHaveBeenCalledWith({
        username: "anh@example.edu.vn",
      }),
    );
    await screen.findByText("Đã gửi mã mới. Hãy kiểm tra hộp thư và thư rác.");
    fireEvent.change(screen.getByLabelText("Mã xác nhận"), {
      target: { value: "123456" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Xác nhận email" }));
    await screen.findByRole("heading", { name: "Email đã được xác nhận" });
    expect(confirmSignUp).toHaveBeenCalledWith({
      username: "anh@example.edu.vn",
      confirmationCode: "123456",
    });
  });
});
