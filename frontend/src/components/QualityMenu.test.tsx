// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { MediaPlayer, Quality } from "amazon-ivs-player";
import {
  AUTO,
  QUALITY_KEY,
  QualityMenu,
  applySavedQuality,
  qualityLabel,
} from "./QualityMenu";

// Các mức của kênh ADVANCED_HD, preset tiết kiệm băng thông (FAQ IVS), kèm chỉ âm thanh.
const q = (name: string, height: number, bitrate: number) =>
  ({ name, height, width: (height * 16) / 9, bitrate, codecs: "" }) as Quality;
const LADDER = [
  q("160p30", 160, 220_000),
  q("720p30", 720, 1_900_000),
  q("audio_only", 0, 80_000),
  q("480p30", 480, 800_000),
  q("360p30", 360, 400_000),
];

function fakePlayer(qualities = LADDER) {
  let auto = true;
  let current = qualities[0];
  return {
    getQualities: vi.fn(() => qualities),
    getQuality: vi.fn(() => current),
    isAutoQualityMode: vi.fn(() => auto),
    setAutoQualityMode: vi.fn((on: boolean) => {
      auto = on;
    }),
    setQuality: vi.fn((quality: Quality) => {
      auto = false;
      current = quality;
    }),
  } as unknown as MediaPlayer & {
    setQuality: ReturnType<typeof vi.fn>;
    setAutoQualityMode: ReturnType<typeof vi.fn>;
  };
}

beforeEach(() => localStorage.clear());
afterEach(cleanup);

describe("QualityMenu (NFR-19, NFR-20)", () => {
  it("lists Auto first, then qualities from highest to audio only", () => {
    render(<QualityMenu player={fakePlayer()} revision={0} />);
    const options = Array.from(
      screen.getByLabelText("Chất lượng video").querySelectorAll("option"),
    ).map((o) => o.textContent);
    expect(options).toEqual([
      "Tự động (160p)",
      "720p",
      "480p",
      "360p",
      "160p",
      "Chỉ âm thanh",
    ]);
  });

  it("switches quality without reloading and remembers the choice", () => {
    const player = fakePlayer();
    render(<QualityMenu player={player} revision={0} />);
    fireEvent.change(screen.getByLabelText("Chất lượng video"), {
      target: { value: "480p30" },
    });
    expect(player.setQuality).toHaveBeenCalledWith(
      expect.objectContaining({ name: "480p30" }),
    );
    expect(localStorage.getItem(QUALITY_KEY)).toBe("480p30");
    fireEvent.change(screen.getByLabelText("Chất lượng video"), {
      target: { value: AUTO },
    });
    expect(player.setAutoQualityMode).toHaveBeenLastCalledWith(true);
    expect(localStorage.getItem(QUALITY_KEY)).toBe(AUTO);
  });

  it("applies the saved choice when a new player is ready, or falls back to auto", () => {
    localStorage.setItem(QUALITY_KEY, "audio_only");
    const player = fakePlayer();
    applySavedQuality(player);
    expect(player.setQuality).toHaveBeenCalledWith(
      expect.objectContaining({ name: "audio_only" }),
    );
    // Buổi cũ một mức (kênh BASIC) không có mức đã lưu: về tự động.
    const basic = fakePlayer([q("720p30", 720, 2_500_000)]);
    applySavedQuality(basic);
    expect(basic.setQuality).not.toHaveBeenCalled();
    expect(basic.setAutoQualityMode).toHaveBeenCalledWith(true);
  });

  it("hides the menu for single-quality (BASIC) streams", () => {
    render(
      <QualityMenu
        player={fakePlayer([q("720p30", 720, 2_500_000)])}
        revision={0}
      />,
    );
    expect(screen.queryByLabelText("Chất lượng video")).toBeNull();
  });

  it("labels audio-only renditions in Vietnamese", () => {
    expect(qualityLabel({ name: "audio_only", height: 0 })).toBe(
      "Chỉ âm thanh",
    );
    expect(qualityLabel({ name: "480p30", height: 480 })).toBe("480p");
  });
});
