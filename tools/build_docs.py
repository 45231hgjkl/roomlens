"""生成 GitHub Pages 静态站点所需的数据和样式。

导出**全量**排课数据，但把教师姓名脱敏成「姓**」，去掉可定位到个人的信息。
为了不让首屏背一个 1.5MB 的 JSON，占用数据按周拆成 occ/w{N}.json，
前端选到哪周才去拉哪周。

用法：python tools/build_docs.py
"""

from __future__ import annotations

import json
import re
import shutil
import sqlite3
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
OCC_DIR = DOCS / "occ"
DB = ROOT / "data" / "roomlens.db"
WEB_STYLE = ROOT / "roomlens" / "web" / "style.css"

TERM = "2026-2027-1"
_SPLIT = re.compile(r"[,，、/]\s*")


def mask_teacher(raw: str) -> str:
    """教师姓名脱敏：保留姓，名字统一用两个星号，不暴露字数。"""
    parts = [p for p in _SPLIT.split((raw or "").strip()) if p]
    return ",".join(p[0] + "**" for p in parts)


def main() -> int:
    if not DB.exists():
        print(f"找不到数据库：{DB}")
        print("先跑 `python -m roomlens crawl --weeks 1-16`")
        return 1

    DOCS.mkdir(parents=True, exist_ok=True)
    OCC_DIR.mkdir(parents=True, exist_ok=True)
    for old in OCC_DIR.glob("w*.json"):
        old.unlink()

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

    rooms = [
        {
            "id": r["id"],
            "name": r["name"],
            "building_id": r["building_id"],
            "campus_id": r["campus_id"],
        }
        for r in conn.execute(
            "SELECT DISTINCT c.id, c.name, c.building_id, c.campus_id"
            " FROM classroom c JOIN occupancy o ON o.classroom_id = c.id"
            " WHERE o.term = ?"
            " ORDER BY c.campus_id, c.building_id, c.name",
            (TERM,),
        )
    ]
    room_index = {r["id"]: i for i, r in enumerate(rooms)}

    weeks = [
        r["week"] for r in conn.execute(
            "SELECT DISTINCT week FROM occupancy WHERE term = ? ORDER BY week", (TERM,)
        )
    ]

    total = 0
    per_week: dict[str, int] = {}
    for week in weeks:
        rows = conn.execute(
            "SELECT classroom_id, weekday, period_start, period_end,"
            "       course, teacher, class_name"
            " FROM occupancy"
            " WHERE term = ? AND week = ? AND course <> ''"
            " ORDER BY weekday, period_start, classroom_id",
            (TERM, week),
        ).fetchall()

        packed = []
        for o in rows:
            idx = room_index.get(o["classroom_id"])
            if idx is None:
                continue
            packed.append([
                idx,
                o["weekday"],
                o["period_start"],
                o["period_end"],
                o["course"],
                mask_teacher(o["teacher"]),
                (o["class_name"] or "").strip(),
            ])

        out = OCC_DIR / f"w{week}.json"
        out.write_text(json.dumps(packed, ensure_ascii=False, separators=(",", ":")), "utf-8")
        per_week[week] = len(packed)
        total += len(packed)

    meta = {
        "term": TERM,
        "generated": date.today().isoformat(),
        "note": "全量排课数据，教师姓名已脱敏（保留姓氏）",
        "teachers_masked": True,
        "weeks": weeks,
        "occBase": "./occ/",
        "total": total,
        "perWeek": per_week,
        "campuses": campuses,
        "buildings": buildings,
        "rooms": rooms,
    }
    meta_path = DOCS / "demo.json"
    meta_path.write_text(json.dumps(meta, ensure_ascii=False, separators=(",", ":")), "utf-8")

    if WEB_STYLE.exists():
        shutil.copyfile(WEB_STYLE, DOCS / "style.css")

    occ_bytes = sum(p.stat().st_size for p in OCC_DIR.glob("w*.json"))
    print(f"[docs] 教室 {len(rooms)} 间 / 周次 {len(weeks)} ({weeks[0]}-{weeks[-1]}) / 记录 {total}")
    print(f"[docs] demo.json {meta_path.stat().st_size / 1024:.1f} KB")
    print(f"[docs] occ/ 共 {len(per_week)} 个文件，合计 {occ_bytes / 1024:.1f} KB")
    sizes = sorted(per_week.items())
    print("[docs] 每周条数:", ", ".join(f"w{w}:{n}" for w, n in sizes[:6]), "...")
    print(f"[docs] 输出目录 {DOCS}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
