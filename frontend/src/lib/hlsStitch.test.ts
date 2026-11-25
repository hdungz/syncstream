import { describe, expect, it } from "vitest";
import { parseMedia, pickVariant, stitchFragments } from "./hlsStitch";

const CDN = "https://cdn.example.test/ivs/v1/123456789012/ch1/2026/11/24/10";

// Dạng playlist IVS ghi lên S3: master trỏ tới rendition, rendition liệt kê đoạn .ts tương đối.
const master = (rendition = "720p30") =>
  [
    "#EXTM3U",
    '#EXT-X-STREAM-INF:BANDWIDTH=480000,RESOLUTION=640x360,CODECS="avc1.4D401E,mp4a.40.2"',
    "360p30/playlist.m3u8",
    '#EXT-X-STREAM-INF:BANDWIDTH=2600000,RESOLUTION=1280x720,CODECS="avc1.4D401F,mp4a.40.2"',
    `${rendition}/playlist.m3u8`,
  ].join("\n");

// Đúng dạng playlist IVS ghi lên S3 (buổi thử 24/11): thẻ riêng của IVS và mốc giờ trước mỗi đoạn.
const media = (durations: number[], target = 6) =>
  [
    "#EXTM3U",
    "#EXT-X-VERSION:3",
    `#EXT-X-TARGETDURATION:${target}`,
    "#ID3-EQUIV-TDTG:2026-11-24T06:13:59",
    "#EXT-X-PLAYLIST-TYPE:EVENT",
    "#EXT-X-MEDIA-SEQUENCE:0",
    "#EXT-X-TWITCH-ELAPSED-SECS:0.000",
    `#EXT-X-TWITCH-TOTAL-SECS:${durations.reduce((a, b) => a + b, 0).toFixed(3)}`,
    ...durations.flatMap((d, i) => [
      `#EXT-X-PROGRAM-DATE-TIME:2026-11-24T06:11:${String(10 + i).padStart(2, "0")}.982Z`,
      `#EXTINF:${d.toFixed(3)},`,
      `${i}.ts`,
    ]),
    "#EXT-X-ENDLIST",
  ].join("\n");

function fakeFetch(files: Record<string, string>) {
  const calls: string[] = [];
  const fetchText = async (url: string) => {
    calls.push(url);
    if (!(url in files)) throw new Error(`404 ${url}`);
    return files[url];
  };
  return { calls, fetchText };
}

describe("hlsStitch", () => {
  it("picks the highest-bandwidth rendition of an IVS master playlist", () => {
    expect(pickVariant(master(), `${CDN}/0/rec1/media/hls/master.m3u8`)).toBe(
      `${CDN}/0/rec1/media/hls/720p30/playlist.m3u8`,
    );
    expect(pickVariant(media([6]), `${CDN}/x.m3u8`)).toBeNull();
  });

  it("resolves segment and map URIs against the fragment playlist", () => {
    const parsed = parseMedia(
      [
        "#EXTM3U",
        "#EXT-X-VERSION:7",
        "#EXT-X-TARGETDURATION:4",
        '#EXT-X-MAP:URI="init.mp4"',
        "#EXTINF:4.0,",
        "0.mp4",
        "#EXT-X-ENDLIST",
      ].join("\n"),
      `${CDN}/0/rec1/media/hls/720p30/playlist.m3u8`,
    );
    expect(parsed.version).toBe(7);
    expect(parsed.duration).toBe(4);
    expect(parsed.body).toEqual([
      `#EXT-X-MAP:URI="${CDN}/0/rec1/media/hls/720p30/init.mp4"`,
      "#EXTINF:4.0,",
      `${CDN}/0/rec1/media/hls/720p30/0.mp4`,
    ]);
  });

  it("joins fragments in order with a discontinuity and one continuous timeline", async () => {
    const first = `${CDN}/0/rec1/media/hls/master.m3u8`;
    const second = `${CDN}/5/rec2/media/hls/master.m3u8`;
    const { fetchText } = fakeFetch({
      [first]: master(),
      [`${CDN}/0/rec1/media/hls/720p30/playlist.m3u8`]: media([6, 6, 3.5]),
      [second]: master(),
      [`${CDN}/5/rec2/media/hls/720p30/playlist.m3u8`]: media([6, 2], 8),
    });
    const playlist = await stitchFragments([first, second], fetchText);
    expect(playlist.offsets).toEqual([0, 15.5]);
    expect(playlist.duration).toBe(23.5);
    expect(playlist.text.split("\n")).toEqual([
      "#EXTM3U",
      "#EXT-X-VERSION:3",
      "#EXT-X-TARGETDURATION:8",
      "#EXT-X-MEDIA-SEQUENCE:0",
      "#EXT-X-PLAYLIST-TYPE:VOD",
      "#EXTINF:6.000,",
      `${CDN}/0/rec1/media/hls/720p30/0.ts`,
      "#EXTINF:6.000,",
      `${CDN}/0/rec1/media/hls/720p30/1.ts`,
      "#EXTINF:3.500,",
      `${CDN}/0/rec1/media/hls/720p30/2.ts`,
      "#EXT-X-DISCONTINUITY",
      "#EXTINF:6.000,",
      `${CDN}/5/rec2/media/hls/720p30/0.ts`,
      "#EXTINF:2.000,",
      `${CDN}/5/rec2/media/hls/720p30/1.ts`,
      "#EXT-X-ENDLIST",
      "",
    ]);
  });

  it("fails when any fragment cannot be read, so the player can fall back", async () => {
    const first = `${CDN}/0/rec1/media/hls/master.m3u8`;
    const { fetchText } = fakeFetch({
      [first]: master(),
      [`${CDN}/0/rec1/media/hls/720p30/playlist.m3u8`]: media([6]),
    });
    await expect(
      stitchFragments(
        [first, `${CDN}/5/rec2/media/hls/master.m3u8`],
        fetchText,
      ),
    ).rejects.toThrow("404");
  });

  it("rejects a response that is not an HLS playlist", () => {
    expect(() => parseMedia("<html>403</html>", `${CDN}/x.m3u8`)).toThrow();
  });
});
