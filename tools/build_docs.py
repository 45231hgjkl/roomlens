"""生成 GitHub Pages 静态站点所需的数据和样式。

- 导出**当前学期全量**排课（周次从库里读，不写死）
- 教师姓名脱敏成「姓**」
- 占用按周拆成 occ/w{N}.json，前端选到哪周才拉哪周
- 给 index.html 里的资源引用打上版本号，根治 GitHub Pages 的静态缓存

用法：
    python tools/build_docs.py                 # 自动识别学期
    python tools/build_docs.py --term 2027-2028-1
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import sqlite3
import sys
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
OCC_DIR = DOCS / "occ"
DB = ROOT / "data" / "roomlens.db"
WEB_STYLE = ROOT / "roomlens" / "web" / "style.css"
INDEX = DOCS / "index.html"

_SPLIT = re.compile(r"[,，、/]\s*")


def mask_teacher(raw: str) -> str:
    """教师姓名脱敏：保留姓，名字统一两个星号，不暴露字数。"""
    parts = [p for p in _SPLIT.split((raw or "").strip()) if p]
    return ",".join(p[0] + "**" for p in parts)


def resolve_term(conn: sqlite3.Connection, explicit: str = "") -> str:
    """确定要导出的学期：显式参数 > meta.last_term > 数据里最新抓到的学期。"""
    if explicit:
        return explicit
    row = conn.execute("SELECT value FROM meta WHERE key = 'last_term'").fetchone()
    if row and row[0]:
        return row[0]
    row = conn.execute(
        "SELECT term FROM occupancy GROUP BY term"
        " ORDER BY MAX(fetched_at) DESC LIMIT 1"
    ).fetchone()
    return row[0] if row else ""


def build_version() -> str:
    """每次构建都换一个版本号，让浏览器必然重新拉静态资源。"""
    return datetime.now().strftime("%Y%m%d%H%M%S")


def stamp_index(version: str) -> None:
    """把 index.html 里的 ./xxx.css / ./demo.js 引用打上 ?v=version。"""
    if not INDEX.exists():
        return
    html = INDEX.read_text("utf-8")
    for asset in ("style.css", "landing.css", "demo.js"):
        html = re.sub(
            rf'\./{re.escape(asset)}(\?v=[^"\']*)?',
            f"./{asset}?v={version}",
            html,
        )
    INDEX.write_text(html, "utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="生成 GitHub Pages 静态站点")
    parser.add_argument("--term", default="", help="学年学期，默认取库里的最新学期")
    args = parser.parse_args(argv)

    if not DB.exists():
        print(f"找不到数据库：{DB}")
        print("先跑 `python -m roomlens crawl --weeks 1-20`")
        return 1

    DOCS.mkdir(parents=True, exist_ok=True)
    OCC_DIR.mkdir(parents=True, exist_ok=True)
    for old in OCC_DIR.glob("w*.json"):
        old.unlink()

    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row

    term = resolve_term(conn, args.term)
    if not term:
        print("库里没有排课数据，先抓取一次。")
        return 1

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
            (term,),
        )
    ]
    room_index = {r["id"]: i for i, r in enumerate(rooms)}

    weeks = [
        r["week"] for r in conn.execute(
            "SELECT DISTINCT week FROM occupancy WHERE term = ? ORDER BY week", (term,)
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
            (term, week),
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

        (OCC_DIR / f"w{week}.json").write_text(
            json.dumps(packed, ensure_ascii=False, separators=(",", ":")), "utf-8"
        )
        per_week[str(week)] = len(packed)
        total += len(packed)

    version = build_version()
    meta = {
        "term": term,
        "version": version,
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
    stamp_index(version)

    occ_bytes = sum(p.stat().st_size for p in OCC_DIR.glob("w*.json"))
    print(f"[docs] 学期 {term} · 版本 {version}")
    print(f"[docs] 教室 {len(rooms)} 间 / 周次 {len(weeks)} ({weeks[0]}-{weeks[-1]}) / 记录 {total}")
    print(f"[docs] demo.json {meta_path.stat().st_size / 1024:.1f} KB")
    print(f"[docs] occ/ 共 {len(per_week)} 个文件，合计 {occ_bytes / 1024:.1f} KB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
