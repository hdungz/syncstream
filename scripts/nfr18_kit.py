"""NFR-18: soạn bảng chấm chất lượng nội dung AI cho 2 người chấm độc lập (SRS 4, 8.2 D3).

  uv run --with "boto3[crt]" python scripts/nfr18_kit.py [--sessions id1,id2,...] [--count 5]

Lấy --count buổi READY mới nhất (hoặc đúng các buổi trong --sessions, không tính buổi thử E1/E2) từ RDS bằng
ECS task tạm, rồi ghi scripts/out/nfr18/:
  bang-cham.md     mỗi buổi: tóm tắt, chương kèm mốc, 3 đoạn bản ghi lời 2 phút (đầu, giữa, cuối) để người chấm
                   nghe lại video đúng đoạn đó và đếm từ sai; bảng điểm tóm tắt 1–5 cho người chấm A và B; cột
                   ranh giới chương người chấm đặt.
  cau-hoi.csv      khung 20 câu có đáp án + 5 câu không có trong bài (FR-15) để điền câu hỏi, câu trả lời của trợ
                   giảng, dẫn nguồn, đúng/sai.
Tiêu chí (SRS NFR-18): lỗi từ ≤ 25%; tóm tắt ≥ 3/5 từ cả 2 người; ≥ 80% chương lệch ≤ 60 giây; trợ giảng ≥ 70% đúng
có dẫn nguồn, 5/5 câu ngoài bài trả lời không tìm thấy.
"""

import argparse
import csv
import json

from exp_common import OUT, Env


def mmss(s):
    s = int(s or 0)
    return f"{s // 3600}:{s // 60 % 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60:02d}:{s % 60:02d}"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sessions", help="danh sách id buổi, phân cách bằng dấu phẩy")
    ap.add_argument("--count", type=int, default=5)
    args = ap.parse_args()
    env = Env()
    if args.sessions:
        where, params = "s.id = ANY(CAST(:ids AS uuid[]))", {"ids": "{" + args.sessions + "}"}
    else:
        where, params = ("s.processing_status = 'READY' AND c.created_by_sub NOT IN ('e1-experiment', 'e2-experiment')", {})
    sql = f"""
        SELECT s.id, s.title, c.name AS class_name, s.summary, s.ready_at,
               (SELECT json_agg(json_build_object('ord', h.ord, 'title', h.title, 'start_s', h.start_s)
                                ORDER BY h.ord) FROM chapters h WHERE h.session_id = s.id) AS chapters,
               (SELECT max(t.end_s) FROM transcript_chunks t WHERE t.session_id = s.id) AS duration_s
        FROM sessions s JOIN classes c ON c.id = s.class_id
        WHERE {where} ORDER BY s.ready_at DESC NULLS LAST LIMIT :n"""
    sessions = env.run_sql([(sql, {**params, "n": args.count})])[0]
    if not sessions:
        raise SystemExit("Không có buổi READY nào")
    # 3 cửa sổ 2 phút: đầu (sau 1 phút), giữa, gần cuối
    stmts = []
    for s in sessions:
        dur = float(s["duration_s"] or 0)
        for start in (min(60, dur / 4), dur / 2 - 60, max(0, dur - 240)):
            stmts.append(("""SELECT CAST(:sid AS text) AS session_id, CAST(:w AS float) AS window_start,
                                    string_agg(text, ' ' ORDER BY start_s) AS text
                             FROM transcript_chunks WHERE session_id = CAST(:sid AS uuid)
                               AND start_s >= CAST(:a AS float) AND start_s < CAST(:a AS float) + 120""",
                          {"sid": str(s["id"]), "w": max(0, start), "a": max(0, start)}))
    windows = [r[0] for r in env.run_sql(stmts)]
    out = OUT / "nfr18"
    out.mkdir(parents=True, exist_ok=True)
    md = ["# Bảng chấm NFR-18", "",
          "Hai người chấm làm độc lập, không xem điểm của nhau. Mỗi đoạn 2 phút: mở video ở đúng mốc, đọc theo, "
          "đếm số từ sai, thiếu, thừa so với lời giảng (ước lượng tỉ lệ lỗi từ = số lỗi / số từ của đoạn).", ""]
    for i, s in enumerate(sessions, 1):
        md += [f"## Bài {i}: {s['title']} ({s['class_name']})", "", f"- Mã buổi: `{s['id']}`",
               f"- Độ dài bản ghi lời: {mmss(s['duration_s'])}", "", "### Tóm tắt", "", s["summary"] or "(trống)", "",
               "| Người chấm | Điểm 1–5 | Nhận xét |", "|---|---|---|", "| A |  |  |", "| B |  |  |", "",
               "### Chương", "", "| # | Tiêu đề | Mốc của hệ thống | Mốc người chấm A | Mốc người chấm B | Lệch ≤ 60 s? |",
               "|---|---|---|---|---|---|"]
        md += [f"| {c['ord']} | {c['title']} | {mmss(c['start_s'])} |  |  |  |" for c in (s["chapters"] or [])]
        md += ["", "### Bản ghi lời (3 đoạn 2 phút)", ""]
        for w in [w for w in windows if w["session_id"] == str(s["id"])]:
            text = w["text"] or "(không có lời trong đoạn này)"
            md += [f"**Từ {mmss(w['window_start'])} tới {mmss(float(w['window_start']) + 120)}** "
                   f"({len(text.split())} từ)", "", f"> {text}", "",
                   "| Người chấm | Số lỗi từ | Tỉ lệ |", "|---|---|---|", "| A |  |  |", "| B |  |  |", ""]
    (out / "bang-cham.md").write_text("\n".join(md) + "\n")
    with (out / "cau-hoi.csv").open("w", newline="") as f:
        wr = csv.writer(f)
        wr.writerow(["#", "loại", "mã buổi", "câu hỏi", "đáp án đúng (mốc trong bài)", "trợ giảng trả lời",
                     "dẫn nguồn (mốc)", "đúng? (C/K)", "dẫn nguồn hợp lệ? (C/K)"])
        for n in range(1, 26):
            sid = str(sessions[(n - 1) % len(sessions)]["id"])
            wr.writerow([n, "có trong bài" if n <= 20 else "KHÔNG có trong bài", sid, "", "", "", "", "", ""])
    (out / "sessions.json").write_text(json.dumps(sessions, ensure_ascii=False, indent=1, default=str))
    print(f"Đã soạn {len(sessions)} bài: {out / 'bang-cham.md'}, {out / 'cau-hoi.csv'}")


if __name__ == "__main__":
    main()
