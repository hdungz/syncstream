// Ngày tháng theo giờ Việt Nam (UTC+7, không đổi giờ mùa hè) cho lịch, nhóm theo tuần và "Việc cần làm".
// Khóa ngày dạng "YYYY-MM-DD" theo giờ Việt Nam để so sánh và nhóm, không phụ thuộc múi giờ máy người dùng.

const VN_OFFSET_MS = 7 * 60 * 60 * 1000;
const DAY_MS = 24 * 60 * 60 * 1000;

export const WEEKDAYS = ["T2", "T3", "T4", "T5", "T6", "T7", "CN"];

function vnParts(date: Date) {
  const shifted = new Date(date.getTime() + VN_OFFSET_MS);
  return {
    year: shifted.getUTCFullYear(),
    month: shifted.getUTCMonth(),
    day: shifted.getUTCDate(),
    weekday: (shifted.getUTCDay() + 6) % 7, // 0 = thứ Hai
  };
}

function pad(n: number) {
  return n.toString().padStart(2, "0");
}

export function dayKey(value: string | Date) {
  const { year, month, day } = vnParts(
    typeof value === "string" ? new Date(value) : value,
  );
  return `${year}-${pad(month + 1)}-${pad(day)}`;
}

/** Nửa đêm (giờ Việt Nam) của khóa ngày, dạng Date UTC. */
function keyToDate(key: string) {
  const [y, m, d] = key.split("-").map(Number);
  return new Date(Date.UTC(y, m - 1, d) - VN_OFFSET_MS);
}

export function addDays(key: string, days: number) {
  return dayKey(new Date(keyToDate(key).getTime() + days * DAY_MS));
}

/** Khóa ngày thứ Hai của tuần chứa thời điểm này (giờ Việt Nam). */
export function weekStart(value: string | Date) {
  const key = dayKey(value);
  return addDays(key, -vnParts(keyToDate(key)).weekday);
}

/** "10/11 – 16/11" */
export function weekLabel(startKey: string) {
  const end = addDays(startKey, 6);
  const short = (k: string) => `${k.slice(8, 10)}/${k.slice(5, 7)}`;
  return `${short(startKey)} – ${short(end)}`;
}

export function monthLabel(year: number, month: number) {
  return `Tháng ${month + 1}, ${year}`;
}

export function currentMonth(now = new Date()) {
  const { year, month } = vnParts(now);
  return { year, month };
}

export function shiftMonth(year: number, month: number, delta: number) {
  const total = year * 12 + month + delta;
  return { year: Math.floor(total / 12), month: ((total % 12) + 12) % 12 };
}

/** Lưới tháng bắt đầu từ thứ Hai: 5 hoặc 6 tuần, mỗi tuần 7 khóa ngày. */
export function monthGrid(year: number, month: number) {
  const first = `${year}-${pad(month + 1)}-01`;
  const start = addDays(first, -vnParts(keyToDate(first)).weekday);
  const weeks: string[][] = [];
  let cursor = start;
  do {
    const week: string[] = [];
    for (let i = 0; i < 7; i++) {
      week.push(cursor);
      cursor = addDays(cursor, 1);
    }
    weeks.push(week);
  } while (Number(cursor.slice(5, 7)) === month + 1);
  return weeks;
}

export function inMonth(key: string, year: number, month: number) {
  return key.startsWith(`${year}-${pad(month + 1)}-`);
}

/** "09:30" theo giờ Việt Nam. */
export function hourMinute(value: string) {
  return new Intl.DateTimeFormat("vi-VN", {
    timeZone: "Asia/Ho_Chi_Minh",
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  }).format(new Date(value));
}

/** "Hôm nay", "Ngày mai", "Hôm qua" hoặc "Thứ 5, 14/11". */
export function relativeDay(value: string, now = new Date()) {
  const key = dayKey(value);
  const today = dayKey(now);
  if (key === today) return "Hôm nay";
  if (key === addDays(today, 1)) return "Ngày mai";
  if (key === addDays(today, -1)) return "Hôm qua";
  const weekday = vnParts(keyToDate(key)).weekday;
  const name = weekday === 6 ? "Chủ nhật" : `Thứ ${weekday + 2}`;
  return `${name}, ${key.slice(8, 10)}/${key.slice(5, 7)}`;
}
