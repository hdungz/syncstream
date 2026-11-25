// @vitest-environment jsdom
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { api } from "../api/client";
import { AppError } from "../lib/errors";
import { AskPanel } from "./AskPanel";

vi.mock("../api/client", () => ({ api: { ask: vi.fn() } }));

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

function ask(question: string) {
  fireEvent.change(
    screen.getByPlaceholderText("Hỏi về đoạn đang xem hoặc cả buổi…"),
    { target: { value: question } },
  );
  fireEvent.click(screen.getByRole("button", { name: "Gửi" }));
}

describe("AskPanel", () => {
  it("explains that the assistant could not answer on 503, then retries the same question", async () => {
    vi.mocked(api.ask)
      .mockRejectedValueOnce(new AppError("Dịch vụ đang bận", 503))
      .mockResolvedValueOnce({
        grounded: true,
        answer: "Sứ mệnh lịch sử của giai cấp công nhân.",
        citations: [{ chunk_no: 1, start_s: 26 }],
      });
    render(<AskPanel sessionId="s1" position={16} onJump={vi.fn()} />);
    ask("đoạn này nói gì");
    await screen.findByText(
      "Trợ giảng chưa trả lời được câu này. Bạn bấm Hỏi lại nhé.",
    );
    expect(screen.queryByText(/Dịch vụ đang bận/)).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Hỏi lại" }));
    await screen.findByText("Sứ mệnh lịch sử của giai cấp công nhân.");
    await waitFor(() => expect(api.ask).toHaveBeenCalledTimes(2));
    expect(vi.mocked(api.ask).mock.calls[1][1]).toMatchObject({
      question: "đoạn này nói gì",
      position_s: 16,
    });
  });
});
