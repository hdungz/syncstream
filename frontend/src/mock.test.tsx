// @vitest-environment jsdom
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import * as cognito from "aws-amplify/auth";
import { App } from "./App";

vi.mock("./config", () => ({ config: { region: "unused-in-mock" } }));
vi.mock("aws-amplify/auth", () => ({
  getCurrentUser: vi.fn(),
  fetchAuthSession: vi.fn(),
  fetchUserAttributes: vi.fn(),
  signOut: vi.fn(),
  signIn: vi.fn(),
  signUp: vi.fn(),
  confirmSignUp: vi.fn(),
  resendSignUpCode: vi.fn(),
}));
vi.mock("amazon-ivs-player", () => ({ isPlayerSupported: false }));
const { roomConstructor } = vi.hoisted(() => ({ roomConstructor: vi.fn() }));
vi.mock("amazon-ivs-chat-messaging", () => ({
  ChatRoom: class {
    constructor() {
      roomConstructor();
      throw new Error("Mock must never open IVS Chat");
    }
  },
  SendMessageRequest: class {},
  DeleteMessageRequest: class {},
  DisconnectUserRequest: class {},
}));

beforeEach(() => {
  vi.stubEnv("VITE_MOCK", "1");
  vi.stubEnv("DEV", true);
  sessionStorage.clear();
  sessionStorage.setItem("mock-role", "teacher");
  vi.stubGlobal(
    "fetch",
    vi.fn(() => {
      throw new Error("Mock must never fetch the API");
    }),
  );
  HTMLDialogElement.prototype.showModal = function () {
    this.setAttribute("open", "");
  };
  HTMLDialogElement.prototype.close = function () {
    this.removeAttribute("open");
  };
  HTMLElement.prototype.scrollIntoView = vi.fn();
  vi.clearAllMocks();
});
afterEach(() => {
  cleanup();
  expect(fetch).not.toHaveBeenCalled();
  expect(roomConstructor).not.toHaveBeenCalled();
  for (const fn of Object.values(cognito)) expect(fn).not.toHaveBeenCalled();
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
});
function open(path: string) {
  window.history.replaceState(null, "", path);
  render(<App />);
}

describe("isolated mock preview", () => {
  it("loads all three classes and creates a class through the dialog without a backend", async () => {
    open("/");
    await screen.findByRole("heading", { name: "Điện toán đám mây — Nhóm 1" });
    await screen.findByRole("heading", { name: "Phát triển ứng dụng web" });
    await screen.findByRole("heading", { name: "Cơ sở dữ liệu" });
    fireEvent.click(screen.getByRole("button", { name: "Tạo lớp" }));
    fireEvent.change(screen.getByLabelText("Tên lớp học"), {
      target: { value: "Lớp kiểm thử cục bộ" },
    });
    fireEvent.submit(screen.getByLabelText("Tên lớp học").closest("form")!);
    await screen.findByRole("heading", { name: "Lớp kiểm thử cục bộ" });
    expect(window.location.pathname).toMatch(/^\/classes\/class-/);
  });
  it("echoes student chat locally and hides broadcast and moderation controls", async () => {
    sessionStorage.setItem("mock-role", "student");
    open("/sessions/live");
    await screen.findByText(
      "Các em mở tài liệu tuần 9, phần cân bằng tải nhé.",
    );
    expect(screen.queryByText("Thiết lập phát (OBS)")).toBeNull();
    expect(screen.queryByRole("button", { name: "Xóa" })).toBeNull();
    fireEvent.change(screen.getByLabelText("Tin nhắn cho lớp"), {
      target: { value: "Em đã hiểu phần cân bằng tải." },
    });
    fireEvent.click(screen.getByRole("button", { name: "Gửi" }));
    await screen.findByText("Em đã hiểu phần cân bằng tải.");
    expect(
      (screen.getByLabelText("Tin nhắn cho lớp") as HTMLTextAreaElement).value,
    ).toBe("");
    expect(
      screen.getByText("Giáo viên", { selector: ".role-tag" }),
    ).toBeDefined();
  });
  it("loads masked broadcast settings and applies teacher moderation locally", async () => {
    open("/sessions/live");
    await screen.findByText(
      "Các em mở tài liệu tuần 9, phần cân bằng tải nhé.",
    );
    const summary = screen.getByText("Thiết lập phát (OBS)");
    const details = summary.closest("details")!;
    details.open = true;
    fireEvent(details, new Event("toggle"));
    await screen.findByLabelText("Khóa luồng");
    expect(screen.getByLabelText("Khóa luồng").getAttribute("type")).toBe(
      "password",
    );
    fireEvent.click(screen.getByRole("button", { name: "Hiện" }));
    expect(screen.getByLabelText("Khóa luồng").getAttribute("type")).toBe(
      "text",
    );
    const message = screen
      .getByText("Thầy cho em hỏi khi nào hệ thống thêm máy chủ ạ?")
      .closest("article")!;
    fireEvent.click(message.querySelector("button")!);
    await waitFor(() =>
      expect(
        screen.queryByText("Thầy cho em hỏi khi nào hệ thống thêm máy chủ ạ?"),
      ).toBeNull(),
    );
  });
  it("does not offer the end button to students", async () => {
    sessionStorage.setItem("mock-role", "student");
    open("/sessions/live");
    await screen.findByText("TRỰC TIẾP");
    expect(
      screen.queryByRole("button", { name: "Kết thúc buổi học" }),
    ).toBeNull();
  });

  // Kết thúc buổi sửa dữ liệu mẫu dùng chung của module, nên test này phải chạy sau cùng trong các test dùng /sessions/live.
  it("lets the teacher end the session and hides broadcast settings afterwards", async () => {
    open("/sessions/live");
    expect(await screen.findByText("TRỰC TIẾP")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Kết thúc buổi học" }));
    const dialog = await screen.findByRole("dialog");
    expect(dialog.textContent).toContain("không thể phát tiếp");
    fireEvent.click(dialog.querySelector("button.danger") as HTMLButtonElement);
    expect(await screen.findByText("Buổi học đã kết thúc")).toBeTruthy();
    expect(screen.queryByText("Thiết lập phát (OBS)")).toBeNull();
    expect(
      screen.queryByRole("button", { name: "Kết thúc buổi học" }),
    ).toBeNull();
  });

  it("shows READY materials with the replay player and jumps by chapter", async () => {
    open("/sessions/ready");
    await screen.findByRole("heading", { name: "Tóm tắt bài giảng" });
    await screen.findByText(/Hôm nay chúng ta tìm hiểu kiến trúc ba tầng/);
    await screen.findByLabelText("Bản ghi buổi học");
    const chapter = screen.getByRole("button", { name: /07:00 Cân bằng tải/ });
    fireEvent.click(chapter);
    expect(chapter.getAttribute("aria-current")).toBe("true");
    // Đoạn bản ghi lời bắt đầu ở 07:00 trở thành đoạn đang xem.
    expect(
      screen
        .getByRole("button", { name: /Bộ cân bằng tải tiếp nhận yêu cầu/ })
        .getAttribute("aria-current"),
    ).toBe("true");
    expect(screen.queryByText(/giai đoạn 2/)).toBeNull();
    // S2.09: phòng chat bị xóa sau khi ghi hình xong, trang xem lại không mở chat.
    expect(screen.queryByLabelText("Tin nhắn cho lớp")).toBeNull();
  });

  it("asks the AI assistant about the part being watched and jumps to the cited time", async () => {
    open("/sessions/ready");
    await screen.findByLabelText("Bản ghi buổi học");
    fireEvent.click(screen.getByRole("button", { name: /07:00 Cân bằng tải/ }));
    const assistant = screen.getByRole("region", { name: "Trợ giảng AI" });
    expect(assistant.textContent).toContain("Đang xem 07:00");
    fireEvent.click(
      screen.getByRole("button", { name: "Đoạn này đang giảng gì?" }),
    );
    const log = screen.getByRole("log", { name: "Hội thoại với trợ giảng" });
    await waitFor(() =>
      expect(log.textContent).toContain("Bộ cân bằng tải tiếp nhận yêu cầu"),
    );
    expect(log.textContent).toContain("tại 07:00");
    // Mặc định gửi kèm khung hình; video trong jsdom chưa có hình nên báo chưa chụp được.
    expect(
      screen
        .getByRole("button", { name: "Gửi kèm khung hình đang xem" })
        .getAttribute("aria-pressed"),
    ).toBe("true");
    expect(log.textContent).toContain("chưa chụp được khung hình");
    // Tua về đầu rồi bấm dẫn nguồn: video và bản ghi lời quay lại 07:00.
    fireEvent.click(
      screen.getByRole("button", { name: /00:00 Mục tiêu và kiến trúc/ }),
    );
    fireEvent.click(screen.getByRole("button", { name: "Xem tại 07:00" }));
    expect(
      screen
        .getByRole("button", { name: /^07:00 Bộ cân bằng tải/ })
        .getAttribute("aria-current"),
    ).toBe("true");
  });

  it("class catalog filters by chip and by the header search", async () => {
    open("/");
    await screen.findByRole("heading", { name: "Lớp học", level: 1 });
    await screen.findAllByRole("list", { name: "Tổng quan lớp" });
    expect(screen.queryByText("Việc cần làm")).toBeNull();
    // Test đầu file đã tạo thêm một lớp trong bộ nhớ mock, nên đếm "ít nhất 3".
    const cards = () => screen.getAllByRole("list", { name: "Tổng quan lớp" });
    expect(cards().length).toBeGreaterThanOrEqual(3);
    const all = cards().length;
    fireEvent.click(screen.getByRole("button", { name: "Có bản ghi" }));
    expect(
      screen
        .getByRole("button", { name: "Có bản ghi" })
        .getAttribute("aria-pressed"),
    ).toBe("true");
    expect(cards().length).toBeLessThan(all);
    fireEvent.click(screen.getByRole("button", { name: "Tất cả" }));
    fireEvent.change(screen.getByRole("searchbox", { name: "Tìm lớp học" }), {
      target: { value: "co so du lieu" },
    });
    await waitFor(() => expect(cards().length).toBe(1));
    expect(
      screen.getByRole("heading", { name: "Cơ sở dữ liệu" }),
    ).toBeDefined();
    expect(
      screen.getByRole("navigation", { name: "Điều hướng chính" }).textContent,
    ).toContain("Lịch");
    expect(document.body.textContent).not.toContain("·");
  });

  it("class home groups sessions into weekly modules with a course menu", async () => {
    open("/classes/cloud");
    await screen.findByRole("heading", { name: "Học phần theo tuần" });
    const menu = screen.getByRole("navigation", { name: "Mục của lớp" });
    expect(menu.textContent).toContain("Trang chủ");
    expect(menu.textContent).toContain("Buổi học");
    expect(
      screen.getByRole("heading", { name: /Tuần 8: Kiến trúc ứng dụng/ }),
    ).toBeDefined();
    expect(
      screen.getAllByText(/^Tuần \d{2}\/\d{2} – \d{2}\/\d{2}/).length,
    ).toBeGreaterThan(1);
    fireEvent.click(screen.getByRole("link", { name: /^Buổi học/ }));
    await screen.findByRole("table", { name: "Danh sách buổi học" });
  });

  it("calendar shows a month grid with sessions from every class", async () => {
    open("/calendar");
    await screen.findByRole("heading", { name: "Lịch học" });
    const grid = await screen.findByRole("grid");
    expect(grid.querySelectorAll(".calendar-event").length).toBeGreaterThan(0);
    expect(
      screen.getByRole("list", { name: "Chú thích màu lớp" }).textContent,
    ).toContain("Cơ sở dữ liệu");
    const title = screen.getByRole("grid").getAttribute("aria-label");
    fireEvent.click(screen.getByRole("button", { name: "Tháng sau" }));
    expect(screen.getByRole("grid").getAttribute("aria-label")).not.toBe(title);
  });
  it("class search finds transcript text without accents and links to the timestamp", async () => {
    open("/classes/cloud/search");
    await screen.findByRole("heading", { name: "Tìm trong bản ghi lời" });
    fireEvent.change(screen.getByLabelText("Từ khóa"), {
      target: { value: "can bang tai" },
    });
    fireEvent.submit(
      screen.getByRole("search", { name: "Tìm trong bản ghi lời" }),
    );
    const moments = await screen.findByRole("list", {
      name: "Đoạn bài giảng liên quan",
    });
    expect(moments.textContent).toContain("07:00 – ");
    expect(moments.textContent).toContain('nhắc tới "can bang tai"');
    const results = screen.getByRole("list", { name: "Kết quả tìm kiếm" });
    expect(results.querySelector("mark")?.textContent).toBe("cân bằng tải");
    const link = moments.querySelector("a")!;
    expect(link.getAttribute("href")).toMatch(/^\/sessions\/ready\?t=420$/);
    fireEvent.click(link);
    await screen.findByRole("heading", { name: "Tóm tắt bài giảng" });
    await waitFor(() =>
      expect(
        screen
          .getByRole("button", { name: /Bộ cân bằng tải tiếp nhận yêu cầu/ })
          .getAttribute("aria-current"),
      ).toBe("true"),
    );
  });
});
