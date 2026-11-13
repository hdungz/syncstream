import { describe, expect, it } from "vitest";
import {
  addDays,
  dayKey,
  hourMinute,
  monthGrid,
  relativeDay,
  shiftMonth,
  weekLabel,
  weekStart,
} from "./calendar";

describe("calendar theo giờ Việt Nam", () => {
  it("đổi thời điểm UTC sang ngày Việt Nam", () => {
    // 18:30 UTC ngày 12/11 là 01:30 sáng 13/11 ở Việt Nam.
    expect(dayKey("2026-11-12T18:30:00Z")).toBe("2026-11-13");
    expect(dayKey("2026-11-12T16:59:00Z")).toBe("2026-11-12");
    expect(hourMinute("2026-11-12T18:30:00Z")).toBe("01:30");
  });

  it("tuần bắt đầu từ thứ Hai", () => {
    // 13/11/2026 là thứ Sáu; thứ Hai của tuần là 09/11.
    expect(weekStart("2026-11-13T03:00:00Z")).toBe("2026-11-09");
    // Chủ nhật 15/11 vẫn thuộc tuần bắt đầu 09/11.
    expect(weekStart("2026-11-15T10:00:00Z")).toBe("2026-11-09");
    expect(weekLabel("2026-11-09")).toBe("09/11 – 15/11");
  });

  it("lưới tháng đủ tuần, bắt đầu thứ Hai", () => {
    const weeks = monthGrid(2026, 10); // tháng 11/2026
    expect(weeks[0][0]).toBe("2026-10-26");
    expect(weeks.every((w) => w.length === 7)).toBe(true);
    expect(weeks.flat()).toContain("2026-11-30");
    expect(weeks.at(-1)!.at(-1)).toBe("2026-12-06");
  });

  it("cộng ngày và chuyển tháng qua năm", () => {
    expect(addDays("2026-12-31", 1)).toBe("2027-01-01");
    expect(shiftMonth(2026, 11, 1)).toEqual({ year: 2027, month: 0 });
    expect(shiftMonth(2026, 0, -1)).toEqual({ year: 2025, month: 11 });
  });

  it("nhãn ngày tương đối", () => {
    const now = new Date("2026-11-13T03:00:00Z");
    expect(relativeDay("2026-11-13T10:00:00Z", now)).toBe("Hôm nay");
    expect(relativeDay("2026-11-14T02:00:00Z", now)).toBe("Ngày mai");
    expect(relativeDay("2026-11-12T02:00:00Z", now)).toBe("Hôm qua");
    expect(relativeDay("2026-11-19T02:00:00Z", now)).toBe("Thứ 5, 19/11");
    expect(relativeDay("2026-11-15T02:00:00Z", now)).toBe("Chủ nhật, 15/11");
  });
});
