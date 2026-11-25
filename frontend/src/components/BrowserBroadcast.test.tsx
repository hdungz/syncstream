// @vitest-environment jsdom
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  BROWSER_STREAM_CONFIG,
  BrowserBroadcast,
  CAMERA_CORNER,
} from "./BrowserBroadcast";

const sdk = vi.hoisted(() => {
  const handlers: Record<string, (payload: unknown) => void> = {};
  const client = {
    on: vi.fn((event: string, cb: (payload: unknown) => void) => {
      handlers[event] = cb;
    }),
    addAudioInputDevice: vi.fn(async () => {}),
    addVideoInputDevice: vi.fn(async () => {}),
    removeVideoInputDevice: vi.fn(),
    attachPreview: vi.fn(),
    startBroadcast: vi.fn(async () => {}),
    stopBroadcast: vi.fn(),
    delete: vi.fn(),
    getAudioInputDevice: vi.fn(),
  };
  return {
    client,
    handlers,
    create: vi.fn(() => client),
    isSupported: vi.fn(() => true),
  };
});

vi.mock("amazon-ivs-web-broadcast", () => ({
  default: {
    create: sdk.create,
    isSupported: sdk.isSupported,
    BroadcastClientEvents: {
      CONNECTION_STATE_CHANGE: "connectionStateChange",
      ERROR: "clientError",
      ACTIVE_STATE_CHANGE: "activeStateChange",
    },
  },
}));

function fakeStream(kind: "audio" | "video") {
  const track = {
    kind,
    enabled: true,
    stop: vi.fn(),
    addEventListener: vi.fn(),
  };
  return {
    track,
    stream: {
      getTracks: () => [track],
      getAudioTracks: () => (kind === "audio" ? [track] : []),
      getVideoTracks: () => (kind === "video" ? [track] : []),
    } as unknown as MediaStream,
  };
}

const mic = fakeStream("audio");
const camera = fakeStream("video");
const display = fakeStream("video");
const getUserMedia = vi.fn(async (constraints: MediaStreamConstraints) =>
  constraints.audio ? mic.stream : camera.stream,
);
const getDisplayMedia = vi.fn(async () => display.stream);

beforeEach(() => {
  vi.clearAllMocks();
  sdk.isSupported.mockReturnValue(true);
  Object.defineProperty(navigator, "mediaDevices", {
    configurable: true,
    value: { getUserMedia, getDisplayMedia },
  });
  HTMLCanvasElement.prototype.getContext = vi.fn(() => null);
});
afterEach(cleanup);

const INGEST = "rtmps://abc123.global-contribute.live-video.net:443/app/";

describe("BrowserBroadcast (FR-16)", () => {
  it("shares the screen with a corner camera and broadcasts with the session stream key at 720p", async () => {
    render(<BrowserBroadcast ingestEndpoint={INGEST} streamKey="sk_test" />);
    const prepare = await screen.findByRole("button", { name: "Chuẩn bị" });
    await waitFor(() => expect(prepare).toHaveProperty("disabled", false));
    fireEvent.click(prepare);
    const start = await screen.findByRole("button", { name: "Bắt đầu phát" });
    expect(sdk.create).toHaveBeenCalledWith({
      streamConfig: BROWSER_STREAM_CONFIG,
      ingestEndpoint: INGEST,
    });
    expect(BROWSER_STREAM_CONFIG.maxBitrate).toBeLessThanOrEqual(2500);
    expect(sdk.client.addAudioInputDevice).toHaveBeenCalledWith(
      mic.stream,
      "mic",
    );
    expect(sdk.client.addVideoInputDevice).toHaveBeenCalledWith(
      display.stream,
      "screen",
      { index: 0 },
    );
    expect(sdk.client.addVideoInputDevice).toHaveBeenCalledWith(
      camera.stream,
      "camera",
      CAMERA_CORNER,
    );
    expect(sdk.client.attachPreview).toHaveBeenCalled();
    fireEvent.click(start);
    await screen.findByText("Đang phát");
    expect(sdk.client.startBroadcast).toHaveBeenCalledWith("sk_test");

    sdk.client.getAudioInputDevice.mockReturnValue(mic.stream);
    fireEvent.click(screen.getByRole("button", { name: "Tắt micro" }));
    expect(mic.track.enabled).toBe(false);

    fireEvent.click(screen.getByRole("button", { name: "Dừng phát" }));
    expect(sdk.client.stopBroadcast).toHaveBeenCalled();
    await screen.findByRole("button", { name: "Bắt đầu phát" });
  });

  it("uses only the camera when chosen and releases devices on unmount", async () => {
    const view = render(
      <BrowserBroadcast ingestEndpoint={INGEST} streamKey="sk_test" />,
    );
    fireEvent.change(screen.getByLabelText("Nguồn hình"), {
      target: { value: "camera" },
    });
    const prepare = screen.getByRole("button", { name: "Chuẩn bị" });
    await waitFor(() => expect(prepare).toHaveProperty("disabled", false));
    fireEvent.click(prepare);
    await screen.findByRole("button", { name: "Bắt đầu phát" });
    expect(getDisplayMedia).not.toHaveBeenCalled();
    expect(sdk.client.addVideoInputDevice).toHaveBeenCalledWith(
      camera.stream,
      "camera",
      { index: 0 },
    );
    view.unmount();
    expect(sdk.client.delete).toHaveBeenCalled();
    expect(camera.track.stop).toHaveBeenCalled();
    expect(mic.track.stop).toHaveBeenCalled();
  });

  it("explains a denied permission in Vietnamese", async () => {
    getDisplayMedia.mockRejectedValueOnce(
      Object.assign(new Error("denied"), { name: "NotAllowedError" }),
    );
    render(<BrowserBroadcast ingestEndpoint={INGEST} streamKey="sk_test" />);
    const prepare = screen.getByRole("button", { name: "Chuẩn bị" });
    await waitFor(() => expect(prepare).toHaveProperty("disabled", false));
    fireEvent.click(prepare);
    await screen.findByText(/chưa được cấp quyền/);
    expect(sdk.client.startBroadcast).not.toHaveBeenCalled();
  });

  it("points to OBS when the browser cannot broadcast", async () => {
    sdk.isSupported.mockReturnValue(false);
    render(<BrowserBroadcast ingestEndpoint={INGEST} streamKey="sk_test" />);
    await screen.findByText(/chưa hỗ trợ phát trực tiếp/);
  });
});
