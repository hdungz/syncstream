import { expect, test } from "@playwright/test";
import type { Page } from "@playwright/test";

const status = {
  session_status: "SCHEDULED",
  recording_status: "NONE",
  processing_status: "NOT_STARTED",
  updated_at: "2026-11-06T00:00:00Z",
};
const session = {
  id: "s1",
  class_id: "c1",
  title: "Tuần 9: Auto Scaling",
  scheduled_at: "2026-11-06T02:30:00Z",
  status,
};

async function setup(page: Page, role: "teacher" | "student" | null) {
  const external: string[] = [];
  await page.route("**/*", async (route) => {
    if (!route.request().url().startsWith("http://127.0.0.1:4173")) {
      external.push(route.request().url());
      return route.abort();
    }
    return route.fallback();
  });
  await page.route("**/src/hooks/useAuth.ts*", (route) =>
    route.fulfill({
      contentType: "text/javascript",
      body: `export function useAuth() { return { user: ${role ? JSON.stringify({ id: "u1", name: "Nguyễn Minh Anh", email: "anh@example.edu.vn", role }) : "null"}, loading: false, error: '', refresh: async () => {}, logout: async () => {} }; }`,
    }),
  );
  await page.route("**/src/api/client.ts*", async (route) => {
    const response = await route.fetch();
    const body = await response.text();
    // Keep the real typed fetch wrapper; replace only its auth-session boundary.
    const modified = body.replace(
      /import \{ fetchAuthSession \} from [^;]+;/,
      'const fetchAuthSession = async () => ({ tokens: { accessToken: { toString: () => "mock-access-token" } } });',
    );
    await route.fulfill({ response, body: modified });
  });
  await page.route("**/src/hooks/useChatRoom.ts*", (route) =>
    route.fulfill({
      contentType: "text/javascript",
      body: `export function useChatRoom() { return { messages: [{ id:'m1', sender:{userId:'u2',attributes:{displayName:'Trần Hoàng'}},content:'Thầy giải thích lại giúp em phần này nhé.', sendTime:new Date('2026-11-06T02:35:00Z')}], state:'connected', error:'', capabilities:['SEND_MESSAGE','DELETE_MESSAGE','DISCONNECT_USER'], moderated:false, reconnect(){}, async send(){}, async deleteMessage(){}, async disconnectUser(){} }; }`,
    }),
  );
  await page.route("**/api/**", (route) => {
    const url = new URL(route.request().url());
    const classroom = {
      id: "c1",
      name: "Điện toán đám mây — Nhóm 1",
      join_code: role === "teacher" ? "K7Q2XM" : null,
      my_role: role,
      created_at: "2026-11-01T00:00:00Z",
    };
    const values: Record<string, unknown> = {
      "/api/classes": [classroom],
      "/api/classes/c1/sessions": [session],
      "/api/sessions/s1": session,
      "/api/sessions/s1/status": status,
      "/api/sessions/s1/broadcast": {
        ingest_endpoint: "rtmps://example.invalid:443/app/",
        stream_key: "demo-stream-key",
      },
    };
    return route.fulfill({ json: values[url.pathname] ?? {} });
  });
  return external;
}

async function noOverflow(page: Page) {
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth,
    ),
  ).toBe(true);
}

test("student can navigate classes and sessions at 375 px without teacher controls", async ({
  page,
}) => {
  await page.setViewportSize({ width: 375, height: 812 });
  const external = await setup(page, "student");
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Lớp học" })).toBeVisible();
  await page.getByRole("button", { name: "Tham gia lớp", exact: true }).click();
  await expect(
    page.getByRole("dialog", { name: "Tham gia lớp" }),
  ).toBeVisible();
  await page.keyboard.press("Escape");
  await noOverflow(page);
  await page.getByRole("link", { name: /Vào lớp học/ }).click();
  await expect(
    page.getByRole("heading", { name: "Điện toán đám mây — Nhóm 1" }),
  ).toBeVisible();
  await expect(page.getByRole("heading", { name: "Tạo buổi học" })).toHaveCount(
    0,
  );
  await noOverflow(page);
  await page.getByRole("link", { name: /Vào phòng/ }).click();
  await expect(
    page.getByRole("heading", { name: "Buổi học chưa bắt đầu" }),
  ).toBeVisible();
  await expect(page.getByText("Trần Hoàng", { exact: true })).toBeVisible();
  await expect(
    page.getByRole("button", { name: "Xóa", exact: true }),
  ).toHaveCount(0);
  await page
    .getByRole("textbox", { name: "Tin nhắn cho lớp" })
    .fill("Chào cả lớp");
  await expect(page.getByRole("button", { name: "Gửi" })).toBeEnabled();
  await noOverflow(page);
  expect(external).toEqual([]);
});

test("teacher sees join code and session form, and reveals broadcast details explicitly", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1440, height: 1000 });
  const external = await setup(page, "teacher");
  await page.goto("/classes/c1");
  await expect(
    page.getByRole("textbox", { name: "Mã lớp", exact: true }),
  ).toHaveValue("K7Q2XM");
  await page.getByRole("button", { name: "Tạo buổi học", exact: true }).click();
  await expect(
    page.getByRole("dialog", { name: "Tạo buổi học" }),
  ).toBeVisible();
  await page.keyboard.press("Escape");
  await noOverflow(page);
  await page.getByRole("link", { name: /Vào phòng/ }).click();
  await page.locator("summary").click();
  const streamKey = page.getByLabel("Khóa luồng", { exact: true });
  await expect(streamKey).toHaveAttribute("type", "password");
  await page.getByRole("button", { name: "Hiện" }).click();
  await expect(streamKey).toHaveAttribute("type", "text");
  await expect(streamKey).toHaveValue("demo-stream-key");
  await page.locator(".chat-message").hover();
  await expect(
    page.getByRole("button", { name: "Xóa", exact: true }),
  ).toBeVisible();
  await expect(
    page.getByRole("button", { name: "Ngắt kết nối", exact: true }),
  ).toBeVisible();
  await noOverflow(page);
  expect(external).toEqual([]);
});

test("public auth and 404 pages fit mobile", async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 812 });
  await setup(page, null);
  await page.goto("/login");
  await expect(
    page.getByRole("heading", { name: "Đăng nhập", exact: true }),
  ).toBeVisible();
  await noOverflow(page);
  await page.getByRole("link", { name: "Đăng ký", exact: true }).click();
  await expect(page.getByLabel("Họ tên", { exact: true })).toBeVisible();
  await noOverflow(page);
  await page.goto("/confirm");
  await expect(page.getByRole("button", { name: "Gửi lại mã" })).toBeVisible();
  await noOverflow(page);
  await page.goto("/khong-co-trang-nay");
  await expect(page.getByText("404", { exact: true })).toBeVisible();
  await noOverflow(page);
});
