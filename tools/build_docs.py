"""生成 GitHub Pages 静态站点所需的数据和样式。

从本地 SQLite 取真实排课数据，**去掉教师姓名和班级编号**，只保留
「教室 + 周次 + 星期 + 节次 + 课程名」，压成一个小 JSON 给展示页用。

用法：python tools/build_docs.py
"""

from __future__ import annotations

import json
import shutil
import sqlite3
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
DB = ROOT / "data" / "roomlens.db"
WEB_STYLE = ROOT / "roomlens" / "web" / "style.css"

TERM = "2026-2027-1"
WEEKS = (13, 14, 15)


def main() -> int:
    if not DB.exists():
        print(f"找不到数据库：{DB}")
        print("先跑 `python -m roomlens crawl --weeks 1-16`")
        return 1

    DOCS.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row

    campuses = [
        {"id": r["id"], "name": r["name"]}
        for r in conn.execute("SELECT id, name FROM campus ORDER BY id")
    ]

    buildings = [
        {"id": r["id"], "campus_id": r["campus_id"], "name": r["name"]}
        for r in conn.execute("SELECT id, campus_id, name FROM building ORDER BY campus_id, name")
        if r["id"]
    ]

    rows = conn.execute(
        "SELECT DISTINCT c.id, c.name, c.building_id, c.campus_id"
        " FROM classroom c JOIN occupancy o ON o.classroom_id = c.id"
        " WHERE o.term = ?"
        " ORDER BY c.campus_id, c.building_id, c.name",
        (TERM,),
    ).fetchall()
    rooms = [
        {
            "id": r["id"],
            "name": r["name"],
            "building_id": r["building_id"],
            "campus_id": r["campus_id"],
        }
        for r in rows
    ]
    room_index = {r["id"]: i for i, r in enumerate(rooms)}

    marks = ",".join("?" * len(WEEKS))
    occ_rows = conn.execute(
        f"SELECT classroom_id, week, weekday, period_start, period_end, course"
        f" FROM occupancy WHERE term = ? AND week IN ({marks})"
        f" AND course <> ''"
        f" ORDER BY week, weekday, period_start",
        (TERM, *WEEKS),
    ).fetchall()

    # 压缩成 [roomIdx, week, weekday, start, end, course]
    occ = []
    skipped = 0
    for o in occ_rows:
        idx = room_index.get(o["classroom_id"])
        if idx is None:
            skipped += 1
            continue
        occ.append([
            idx, o["week"], o["weekday"],
            o["period_start"], o["period_end"], o["course"],
        ])

    payload = {
        "term": TERM,
        "generated": date.today().isoformat(),
        "note": "真实排课数据切片，已移除教师姓名与班级编号",
        "weeks": list(WEEKS),
        "campuses": campuses,
        "buildings": buildings,
        "rooms": rooms,
        "occ": occ,
    }

    out = DOCS / "demo.json"
    out.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")), "utf-8")

    if WEB_STYLE.exists():
        shutil.copyfile(WEB_STYLE, DOCS / "style.css")

    size_kb = out.stat().st_size / 1024
    print(f"[docs] demo.json  {len(rooms)} 间教室 / {len(occ)} 条占用 / {size_kb:.1f} KB")
    if skipped:
        print(f"[docs] 跳过 {skipped} 条（教室未在列表里）")
    print(f"[docs] 周次 {WEEKS}，学期 {TERM}，输出目录 {DOCS}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
