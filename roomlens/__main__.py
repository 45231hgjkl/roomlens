"""命令行入口：login / crawl / seed / serve / stat。"""

from __future__ import annotations

import argparse
import asyncio
import sys

from . import __version__
from .config import ensure_dirs, load_settings
from .store import Store


def _parse_weeks(raw: str) -> list[int]:
    out: list[int] = []
    for part in (raw or "").split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            a, _, b = part.partition("-")
            try:
                lo, hi = int(a), int(b)
            except ValueError:
                continue
            out.extend(range(min(lo, hi), max(lo, hi) + 1))
        elif part.isdigit():
            out.append(int(part))
    return sorted(set(p for p in out if 1 <= p <= 30))


def _split(raw: str) -> list[str]:
    return [x.strip() for x in (raw or "").split(",") if x.strip()]


# ---------------------------------------------------------------- 命令


def cmd_login(args: argparse.Namespace) -> int:
    from .qz_login import login, parse_cookie_header, save_cookies, verify_cookie

    settings = load_settings()

    if args.cookie:
        jar = parse_cookie_header(args.cookie)
        ok = asyncio.run(verify_cookie(settings, jar))
        if ok:
            save_cookies(jar)
            print(f"[登录] 手工 cookie 有效，已保存到会话文件（{len(jar)} 项）。")
            return 0
        print("[登录] 这组 cookie 访问教室查询页仍被弹回登录，未保存。")
        return 1

    if not args.username:
        print("需要 -u 学号（或 --cookie \"JSESSIONID=...\"）。", file=sys.stderr)
        return 2

    try:
        asyncio.run(login(
            settings, args.username, args.password or "",
            captcha=args.captcha, max_attempts=args.attempts,
            use_ocr=getattr(args, "ocr", False),
        ))
    except Exception as exc:  # noqa: BLE001
        print(f"[登录] 失败：{exc}", file=sys.stderr)
        return 1
    return 0


def cmd_crawl(args: argparse.Namespace) -> int:
    from .crawler import crawl

    settings = load_settings()
    weeks = _parse_weeks(args.weeks) if args.weeks else settings.weeks
    try:
        report = asyncio.run(crawl(
            settings=settings,
            username=args.username or "",
            password=args.password or "",
            weeks=weeks,
            term=args.term or settings.term,
            campus_filter=_split(args.campus) or settings.campuses,
            building_filter=_split(args.building) or settings.buildings,
            use_ocr=getattr(args, "ocr", False),
        ))
    except Exception as exc:  # noqa: BLE001
        print(f"[抓取] 失败：{exc}", file=sys.stderr)
        return 1

    print(f"[结果] 学期 {report.term} | 教室 {report.classrooms} 间 | "
          f"占用 {report.occupancy} 条 | 错误 {len(report.errors)}")
    for err in report.errors[:10]:
        print(f"  ! {err}")
    return 0 if report.occupancy else 3


def cmd_seed(args: argparse.Namespace) -> int:
    from . import mockdata

    ensure_dirs()
    store = Store()
    if args.reset:
        store.conn.execute("DELETE FROM occupancy")
        store.conn.execute("DELETE FROM classroom")
        store.conn.execute("DELETE FROM building")
        store.conn.execute("DELETE FROM campus")
        store.conn.commit()
    info = mockdata.seed(store, weeks=args.weeks)
    print(f"[演示] 学期 {info['term']} | 教室 {info['classrooms']} 间 | "
          f"占用 {info['occupancy']} 条 | 周次 {info['weeks']}")
    print("[提示] 这是合成数据，只用于验证链路和看界面。")
    return 0


def cmd_serve(args: argparse.Namespace) -> int:
    import uvicorn

    settings = load_settings()
    host = args.host or settings.host
    port = args.port or settings.port
    print(f"[服务] RoomLens → http://{host}:{port}")
    uvicorn.run("roomlens.api:app", host=host, port=port, log_level=args.log_level)
    return 0


def cmd_reset(args: argparse.Namespace) -> int:
    store = Store()
    tables = ("occupancy", "classroom", "building", "campus", "crawl_run", "meta")
    if not args.yes:
        print("这会清空本地库里的所有教室/占用/抓取记录（会话文件不受影响）。")
        ans = input("确认清空？输入 yes 继续：").strip().lower()
        if ans != "yes":
            print("已取消。")
            return 1
    for t in tables:
        store.conn.execute(f"DELETE FROM {t}")
    store.conn.commit()
    print(f"[重置] 已清空 {', '.join(tables)}")
    return 0


def cmd_stat(args: argparse.Namespace) -> int:
    store = Store()
    st = store.stats()
    print(f"RoomLens {__version__}")
    print(f"  数据源      {st['source'] or '空'}")
    print(f"  校区        {st['campuses']}")
    print(f"  教学楼      {st['buildings']}")
    print(f"  教室        {st['classrooms']}")
    print(f"  占用记录    {st['occupancy']}")
    print(f"  学期        {', '.join(st['terms']) or '—'}")
    print(f"  最近抓取    {st['last_crawl'] or '—'}")
    runs = store.recent_runs(5)
    if runs:
        print("  抓取历史：")
        for r in runs:
            print(f"    #{r['id']} {r['started_at']} term={r['term']} "
                  f"weeks={r['weeks']} rooms={r['classrooms']} occ={r['occupancy']} "
                  f"status={r['status']}")
    return 0


def cmd_export(args: argparse.Namespace) -> int:
    import csv

    store = Store()
    st = store.stats()
    term = args.term or st["last_term"]
    if not term:
        print("库里没有数据。", file=sys.stderr)
        return 1
    week = args.week
    weekday = args.weekday
    periods = _parse_weeks(args.periods) or list(range(1, 13))
    rows = store.free_rooms(term=term, week=week, weekday=weekday, periods=periods, limit=5000)
    with open(args.out, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh)
        w.writerow(["校区", "教学楼", "教室", "容量", "周次", "星期", "空闲节次"])
        for r in rows:
            w.writerow([
                r["campus_name"], r["building_name"], r["classroom_name"],
                r["capacity"], week, weekday, ",".join(map(str, periods)),
            ])
    print(f"[导出] {len(rows)} 行 -> {args.out}")
    return 0


# ---------------------------------------------------------------- 参数


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="roomlens",
        description="ECUST 教室信息采集与查询（强智 jsxsd）",
    )
    p.add_argument("--version", action="version", version=f"roomlens {__version__}")
    sub = p.add_subparsers(dest="cmd", required=True)

    pl = sub.add_parser("login", help="登录教务系统并保存会话")
    pl.add_argument("-u", "--username", help="学号 / 工号")
    pl.add_argument("-p", "--password", help="密码（不填则从环境变量 ROOMLENS_PASSWORD 读）")
    pl.add_argument("-c", "--captcha", help="直接给出验证码，跳过交互")
    pl.add_argument("--ocr", action="store_true", help="用 ddddocr 自动识别验证码")
    pl.add_argument("--cookie", help="浏览器复制的 cookie 串，绕过登录")
    pl.add_argument("--attempts", type=int, default=4)
    pl.set_defaults(func=cmd_login)

    pc = sub.add_parser("crawl", help="抓取教室占用")
    pc.add_argument("-u", "--username")
    pc.add_argument("-p", "--password")
    pc.add_argument("--term", help="学年学期，如 2025-2026-1")
    pc.add_argument("--weeks", help="周次，如 1-16 或 1,3,5")
    pc.add_argument("--campus", help="校区 id，逗号分隔")
    pc.add_argument("--building", help="教学楼 id，逗号分隔")
    pc.add_argument("--ocr", action="store_true", help="用 ddddocr 自动识别验证码")
    pc.set_defaults(func=cmd_crawl)

    ps = sub.add_parser("seed", help="写入演示数据")
    ps.add_argument("--weeks", type=int, default=20)
    ps.add_argument("--reset", action="store_true", help="先清空教室与占用")
    ps.set_defaults(func=cmd_seed)

    pv = sub.add_parser("serve", help="启动 WebUI")
    pv.add_argument("--host")
    pv.add_argument("--port", type=int)
    pv.add_argument("--log-level", default="info")
    pv.set_defaults(func=cmd_serve)

    pt = sub.add_parser("stat", help="查看本地库状态")
    pt.set_defaults(func=cmd_stat)

    pr = sub.add_parser("reset", help="清空本地库（保留会话）")
    pr.add_argument("-y", "--yes", action="store_true", help="跳过确认")
    pr.set_defaults(func=cmd_reset)

    pe = sub.add_parser("export", help="导出某个时段的空闲教室 CSV")
    pe.add_argument("--term")
    pe.add_argument("--week", type=int, default=1)
    pe.add_argument("--weekday", type=int, default=1)
    pe.add_argument("--periods", default="1-4")
    pe.add_argument("--out", default="free_rooms.csv")
    pe.set_defaults(func=cmd_export)

    return p


def main(argv: list[str] | None = None) -> int:
    import os

    args = build_parser().parse_args(argv)
    if getattr(args, "password", None) is None:
        args.password = os.getenv("ROOMLENS_PASSWORD", "")
    try:
        return args.func(args)
    except KeyboardInterrupt:
        print("\n[中断]")
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
