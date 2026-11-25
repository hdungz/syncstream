/**
 * Nối các mảnh ghi hình của một buổi thành một playlist HLS (SRS 5.5).
 *
 * IVS ghi một thư mục mới mỗi khi giáo viên mất kết nối quá 60 giây. Pipeline đã nối âm thanh các mảnh theo
 * đúng thứ tự `fragment_urls`, nên bản ghi lời và chương tính trên dòng thời gian đã nối. Ở đây nối video theo
 * cùng thứ tự: lấy rendition chất lượng cao nhất của mỗi mảnh, đổi đường dẫn đoạn video thành tuyệt đối và đặt
 * `#EXT-X-DISCONTINUITY` ở chỗ nối. Playlist của mảnh đọc qua CloudFront bằng signed cookie đã có (cùng domain).
 */

export type StitchedPlaylist = {
  text: string;
  /** Mốc bắt đầu của từng mảnh trên dòng thời gian đã nối, giây. */
  offsets: number[];
  duration: number;
};

type Fetcher = (url: string, signal?: AbortSignal) => Promise<string>;

/**
 * Thẻ gắn với từng đoạn video được giữ lại. Mọi thẻ khác bỏ: thẻ đầu playlist do playlist nối tự viết, còn
 * thẻ riêng của IVS (`#EXT-X-TWITCH-ELAPSED-SECS`, `#EXT-X-TWITCH-TOTAL-SECS`, `#ID3-EQUIV-TDTG`) và
 * `#EXT-X-PROGRAM-DATE-TIME` mang mốc thời gian của từng mảnh, chép vào giữa playlist nối sẽ làm lệch dòng thời gian.
 */
const SEGMENT_TAGS = [
  "#EXTINF",
  "#EXT-X-BYTERANGE",
  "#EXT-X-DISCONTINUITY",
  "#EXT-X-MAP",
  "#EXT-X-KEY",
  "#EXT-X-GAP",
];

function tagName(line: string): string {
  const colon = line.indexOf(":");
  return colon < 0 ? line : line.slice(0, colon);
}

function lines(text: string): string[] {
  return text
    .split(/\r?\n/)
    .map((line) => line.trim())
    .filter(Boolean);
}

/** Playlist media có chất lượng cao nhất trong master; master không có biến thể thì chính nó là playlist media. */
export function pickVariant(master: string, masterUrl: string): string | null {
  const rows = lines(master);
  let best: { url: string; bandwidth: number } | null = null;
  for (let i = 0; i < rows.length; i++) {
    if (!rows[i].startsWith("#EXT-X-STREAM-INF:")) continue;
    const uri = rows.slice(i + 1).find((row) => !row.startsWith("#"));
    if (!uri) continue;
    const bandwidth = Number(/BANDWIDTH=(\d+)/.exec(rows[i])?.[1] ?? 0);
    if (!best || bandwidth > best.bandwidth)
      best = { url: new URL(uri, masterUrl).href, bandwidth };
  }
  return best?.url ?? null;
}

type MediaPlaylist = {
  version: number;
  targetDuration: number;
  duration: number;
  body: string[];
};

export function parseMedia(text: string, playlistUrl: string): MediaPlaylist {
  const rows = lines(text);
  if (rows[0] !== "#EXTM3U") throw new Error("Không phải playlist HLS");
  let version = 3;
  let targetDuration = 0;
  let duration = 0;
  const body: string[] = [];
  for (const row of rows) {
    const name = tagName(row);
    if (name === "#EXT-X-VERSION")
      version = Number(row.slice(name.length + 1)) || version;
    else if (name === "#EXT-X-TARGETDURATION")
      targetDuration = Number(row.slice(name.length + 1)) || targetDuration;
    if (!row.startsWith("#")) {
      body.push(new URL(row, playlistUrl).href);
      continue;
    }
    if (!SEGMENT_TAGS.includes(name)) continue;
    if (name === "#EXTINF")
      duration += Number.parseFloat(row.slice(name.length + 1)) || 0;
    // EXT-X-MAP, EXT-X-KEY có URI tương đối theo playlist của mảnh.
    body.push(
      row.replace(
        /URI="([^"]+)"/,
        (_, uri: string) => `URI="${new URL(uri, playlistUrl).href}"`,
      ),
    );
  }
  if (!body.some((row) => !row.startsWith("#")))
    throw new Error("Playlist không có đoạn video");
  return { version, targetDuration, duration, body };
}

export async function stitchFragments(
  masterUrls: string[],
  fetchText: Fetcher,
  signal?: AbortSignal,
): Promise<StitchedPlaylist> {
  const media = await Promise.all(
    masterUrls.map(async (masterUrl) => {
      const master = await fetchText(masterUrl, signal);
      const variant = pickVariant(master, masterUrl);
      return variant
        ? parseMedia(await fetchText(variant, signal), variant)
        : parseMedia(master, masterUrl);
    }),
  );
  const offsets: number[] = [];
  let duration = 0;
  const body: string[] = [];
  media.forEach((fragment, index) => {
    if (index > 0) body.push("#EXT-X-DISCONTINUITY");
    offsets.push(duration);
    duration += fragment.duration;
    body.push(...fragment.body);
  });
  const text = [
    "#EXTM3U",
    `#EXT-X-VERSION:${Math.max(...media.map((m) => m.version))}`,
    `#EXT-X-TARGETDURATION:${Math.ceil(Math.max(...media.map((m) => m.targetDuration)))}`,
    "#EXT-X-MEDIA-SEQUENCE:0",
    "#EXT-X-PLAYLIST-TYPE:VOD",
    ...body,
    "#EXT-X-ENDLIST",
    "",
  ].join("\n");
  return { text, offsets, duration };
}

/** Đọc playlist qua CloudFront; trình duyệt tự gửi signed cookie vì cùng domain với web. */
export async function fetchPlaylist(
  url: string,
  signal?: AbortSignal,
): Promise<string> {
  const response = await fetch(url, { credentials: "same-origin", signal });
  if (!response.ok) throw new Error(`HTTP ${response.status}`);
  return response.text();
}
