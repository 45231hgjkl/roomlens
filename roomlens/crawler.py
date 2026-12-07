"""抓取编排：登录 -> 基础数据 -> 逐楼逐周抓占用 -> 落库。"""

from __future__ import annotations

import asyncio
import time

from .config import Settings, ensure_dirs, load_settings
from .models import Building, Campus, Classroom, CrawlReport, Occupancy
from .qz_client import QzClient
from .qz_login import build_client, load_saved_cookies, login
from .store import Store

FALLBACK_CAMPUSES = [
    {"value": "01", "text": "奉贤校区"},
    {"value": "02", "text": "徐汇校区"},
]


class RateLimiter:
    """全局最小请求间隔，避免把教务系统打成 502。"""

    def __init__(self, interval: float) -> None:
        self.interval = max(0.0, interval)
        self._lock = asyncio.Lock()
        self._last = 0.0

    async def wait(self) -> None:
        if self.interval <= 0:
            return
        async with self._lock:
            delta = time.monotonic() - self._last
            if delta < self.interval:
                await asyncio.sleep(self.interval - delta)
            self._last = time.monotonic()


def room_id(campus_id: str, building_id: str, name: str) -> str:
    return f"{building_id or campus_id or 'all'}::{name}"


def guess_room_no(name: str) -> str:
    import re

    m = re.search(r"(\d{3,4})", name or "")
    return m.group(1) if m else ""


async def crawl(
    settings: Settings | None = None,
    username: str = "",
    password: str = "",
    weeks: list[int] | None = None,
    term: str = "",
    campus_filter: list[str] | None = None,
    building_filter: list[str] | None = None,
    store: Store | None = None,
    use_ocr: bool = False,
    verbose: bool = True,
) -> CrawlReport:
    settings = settings or load_settings()
    ensure_dirs()
    store = store or Store()
    weeks = weeks or settings.weeks
    campus_filter = campus_filter or settings.campuses
    building_filter = building_filter or settings.buildings

    cookies = load_saved_cookies()
    if not cookies:
        if not (username and password):
            raise RuntimeError(
                "没有可用会话。先执行 `python -m roomlens login -u 学号`，"
                "或 `python -m roomlens crawl -u 学号 -p 密码`。"
            )
        cookies = await login(settings, username, password, use_ocr=use_ocr, verbose=verbose)

    report = CrawlReport(weeks=weeks)
    run_id = store.start_run(term or "auto", weeks)

    async with build_client(settings, cookies) as client:
        qz = QzClient(settings, client)
        if not await qz.ensure_login():
            run_id = run_id
            store.finish_run(run_id, 0, 0, "failed", "会话失效")
            raise RuntimeError("会话已失效，请重新登录（`python -m roomlens login`）。")

        boot = await qz.bootstrap()
        report.term = term or boot["term"]
        if not report.term:
            store.finish_run(run_id, 0, 0, "failed", "学期未知")
            raise RuntimeError("无法确定学年学期，请用 --term 2025-2026-1 指定。")

        campuses = boot["campuses"]
        if not campuses:
            store.finish_run(run_id, 0, 0, "failed", "校区未知")
            raise RuntimeError("查询页没有解析出校区下拉，页面结构可能变了。")
        if campus_filter:
            campuses = [
                c for c in campuses
                if c["value"] in campus_filter or c["text"] in campus_filter
            ] or campuses

        store.upsert_campus([Campus(id=c["value"], name=c["text"]) for c in campuses])
        report.campuses = len(campuses)

        all_buildings = boot["buildings"]
        if building_filter:
            all_buildings = [
                b for b in all_buildings
                if b["value"] in building_filter or b["text"] in building_filter
            ]
        report.buildings = len(all_buildings)

        if verbose:
            print(f"[抓取] 学期={report.term} 校区={len(campuses)} "
                  f"楼栋={len(all_buildings)} 周次={weeks}")

        semi = asyncio.Semaphore(max(1, settings.concurrency))
        limiter = RateLimiter(settings.request_interval)
        seen_rooms: dict[str, Classroom] = {}
        inserted = 0
        lock = asyncio.Lock()

        async def worker(campus_id: str, campus_name: str, b: dict, week: int) -> None:
            nonlocal inserted
            async with semi:
                await limiter.wait()
                try:
                    rows = await qz.occupancy(
                        term=report.term, week_start=week, week_end=week,
                        campus_id=campus_id, building_id=b["value"],
                    )
                except PermissionError:
                    report.errors.append("会话中途失效，抓取中止")
                    raise
                except Exception as exc:  # noqa: BLE001
                    report.errors.append(f"{campus_name}/{b.get('text')}/第{week}周: {exc}")
                    return

            batch: list[Occupancy] = []
            for row in rows:
                if not row.weekday or not row.period_start:
                    continue
                rid = room_id(campus_id, b["value"], row.room_name)
                async with lock:
                    if rid not in seen_rooms:
                        seen_rooms[rid] = Classroom(
                            id=rid, building_id=b["value"] or campus_id,
                            campus_id=campus_id, name=row.room_name,
                            room_no=guess_room_no(row.room_name), capacity=0,
                        )
                batch.append(Occupancy(
                    classroom_id=rid, term=report.term, week=week,
                    weekday=row.weekday, period_start=row.period_start,
                    period_end=row.period_end, course=row.course,
                    teacher=row.teacher, class_name=row.class_name, raw=row.raw,
                ))
            if batch:
                async with lock:
                    inserted += store.add_occupancy(batch)

        jobs: list[tuple[str, str, dict, int]] = []
        for campus in campuses:
            cid = campus["value"]
            own = [b for b in all_buildings if b.get("campus") == cid]
            if not own:
                # 该校区没拿到楼栋列表时退回按校区整体查
                own = [{"value": "", "text": f"{campus['text']}（整体）", "campus": cid}]
            for b in own:
                for w in weeks:
                    jobs.append((cid, campus["text"], b, w))

        try:
            await asyncio.gather(*(worker(*job) for job in jobs))
        except PermissionError:
            pass

        # 补楼栋名
        known: dict[str, Building] = {}
        for room in seen_rooms.values():
            if room.building_id and room.building_id not in known:
                label = next(
                    (b["text"] for b in all_buildings if b.get("value") == room.building_id),
                    room.building_id,
                )
                known[room.building_id] = Building(
                    id=room.building_id, campus_id=room.campus_id, name=label,
                )

    if known:
        store.upsert_building(known.values())
    if seen_rooms:
        store.upsert_classroom(seen_rooms.values())

    report.buildings = len(known) or report.buildings
    report.classrooms = len(seen_rooms)
    report.occupancy = inserted

    store.set_meta("last_crawl_at", time.strftime("%Y-%m-%d %H:%M:%S"))
    store.set_meta("last_term", report.term)
    store.set_meta("source", "ecust-jsxsd")
    store.finish_run(
        run_id, len(seen_rooms), inserted,
        "ok" if not report.errors else "partial",
        "; ".join(report.errors[:5]),
    )
    if verbose:
        print(f"[完成] 教室 {report.classrooms} 间，占用 {report.occupancy} 条，"
              f"错误 {len(report.errors)} 条")
        for err in report.errors[:5]:
            print(f"  ! {err}")
    return report
