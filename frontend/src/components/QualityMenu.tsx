import { useEffect, useState } from "react";
import type { MediaPlayer, Quality } from "amazon-ivs-player";

/**
 * Chọn chất lượng video (NFR-19, NFR-20). Mặc định "Tự động": trình phát IVS tự hạ hay nâng mức theo mạng của từng
 * học sinh. Chọn tay một mức thì giữ mức đó; lựa chọn nhớ trong trình duyệt cho lần mở sau. Kênh một mức (buổi cũ,
 * kênh BASIC) thì không hiện menu.
 */
export const QUALITY_KEY = "syncstream-quality";
export const AUTO = "auto";

export function qualityLabel(quality: Pick<Quality, "name" | "height">) {
  if (!quality.height || quality.name.toLowerCase().includes("audio"))
    return "Chỉ âm thanh";
  return `${quality.height}p`;
}

export function savedQuality(): string {
  try {
    return localStorage.getItem(QUALITY_KEY) || AUTO;
  } catch {
    return AUTO;
  }
}

function saveQuality(name: string) {
  try {
    localStorage.setItem(QUALITY_KEY, name);
  } catch {
    // Trình duyệt chặn lưu trữ: vẫn đổi chất lượng, chỉ không nhớ cho lần sau.
  }
}

/** Áp lựa chọn đã lưu khi trình phát vừa có danh sách mức (sự kiện READY). */
export function applySavedQuality(player: MediaPlayer) {
  const wanted = savedQuality();
  const match =
    wanted === AUTO
      ? undefined
      : player.getQualities().find((q) => q.name === wanted);
  if (match) player.setQuality(match);
  else player.setAutoQualityMode(true);
}

export function QualityMenu({
  player,
  revision,
}: {
  player?: MediaPlayer;
  /** Đổi khi trình phát nạp nguồn mới hoặc đổi mức, để đọc lại danh sách. */
  revision: number;
}) {
  const [qualities, setQualities] = useState<Quality[]>([]);
  const [selected, setSelected] = useState(savedQuality);
  const [current, setCurrent] = useState<Quality>();
  useEffect(() => {
    if (!player) return;
    try {
      const list = [...player.getQualities()].sort(
        (a, b) => b.height - a.height || b.bitrate - a.bitrate,
      );
      setQualities(list);
      setCurrent(player.getQuality());
      setSelected(player.isAutoQualityMode() ? AUTO : player.getQuality().name);
    } catch {
      setQualities([]);
    }
  }, [player, revision]);
  if (!player || qualities.length < 2) return null;
  function choose(name: string) {
    if (!player) return;
    setSelected(name);
    saveQuality(name);
    const quality = qualities.find((q) => q.name === name);
    if (name === AUTO || !quality) player.setAutoQualityMode(true);
    else player.setQuality(quality);
  }
  return (
    <label className="quality-menu">
      <span className="sr-only">Chất lượng video</span>
      <select
        value={selected}
        onChange={(event) => choose(event.target.value)}
        aria-label="Chất lượng video"
      >
        <option value={AUTO}>
          {selected === AUTO && current
            ? `Tự động (${qualityLabel(current)})`
            : "Tự động"}
        </option>
        {qualities.map((q) => (
          <option key={q.name} value={q.name}>
            {qualityLabel(q)}
          </option>
        ))}
      </select>
    </label>
  );
}
