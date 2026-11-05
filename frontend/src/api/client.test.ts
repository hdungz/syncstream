// @vitest-environment jsdom
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fetchAuthSession } from "aws-amplify/auth";
import { api, unauthorizedEvent } from "./client";

vi.mock("aws-amplify/auth", () => ({ fetchAuthSession: vi.fn() }));
const fetchMock = vi.fn<typeof fetch>();

beforeEach(() => {
  vi.resetAllMocks();
  vi.stubGlobal("fetch", fetchMock);
  vi.mocked(fetchAuthSession).mockResolvedValue({
    tokens: { accessToken: { toString: () => "access-token", payload: {} } },
  });
});

describe("API contract", () => {
  it("uses same-origin API and the access token for GET and JSON mutations", async () => {
    fetchMock.mockResolvedValue(
      new Response(JSON.stringify({ id: "class-1" }), { status: 201 }),
    );
    await api.createClass({ name: "Điện toán đám mây" });
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/classes",
      expect.objectContaining({
        method: "POST",
        credentials: "same-origin",
        headers: {
          Authorization: "Bearer access-token",
          "Content-Type": "application/json",
        },
        body: JSON.stringify({ name: "Điện toán đám mây" }),
      }),
    );
  });
  it("signals auth expiry on 401 so protected routes redirect to login", async () => {
    const expire = vi.fn();
    window.addEventListener(unauthorizedEvent, expire);
    fetchMock.mockResolvedValue(new Response("{}", { status: 401 }));
    await expect(api.classes()).rejects.toMatchObject({ status: 401 });
    expect(expire).toHaveBeenCalledOnce();
    window.removeEventListener(unauthorizedEvent, expire);
  });
  it.each([403, 404, 409, 422, 500])(
    "surfaces Vietnamese error for %i without leaking server details",
    async (status) => {
      fetchMock.mockResolvedValue(
        new Response('{"detail":"internal service address"}', { status }),
      );
      await expect(api.playback("session-1")).rejects.toMatchObject({
        status,
        message: expect.not.stringContaining("internal"),
      });
    },
  );
  it("does not call the API without an access token", async () => {
    vi.mocked(fetchAuthSession).mockResolvedValue({});
    await expect(api.classes()).rejects.toMatchObject({ status: 401 });
    expect(fetchMock).not.toHaveBeenCalled();
  });
});
