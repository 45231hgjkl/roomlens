"""离线演示数据：没有教务账号也能把 WebUI 跑起来看效果。

生成的是合成数据（不是真实排课），字段结构与线上抓取完全一致，
用来验证解析、存储、查询、前端渲染整条链路。
"""

from __future__ import annotations

import random

from .models import Campus, Building, Classroom, Occupancy
from .store import Store

TERM = "2025-2026-1"

CAMPUSES = [
    {"id": "01", "name": "奉贤校区"},
    {"id": "02", "name": "徐汇校区"},
]

BUILDINGS = [
    {"id": "F-A", "campus": "01", "name": "A教"},
    {"id": "F-B", "campus": "01", "name": "B教"},
    {"id": "F-C", "campus": "01", "name": "C教"},
    {"id": "F-D", "campus": "01", "name": "D教"},
    {"id": "F-XX", "campus": "01", "name": "信息楼"},
    {"id": "X-8", "campus": "02", "name": "八教"},
]

COURSES = [
    "高等数学", "大学英语", "线性代数", "概率论与数理统计", "大学物理",
    "数据结构", "操作系统", "计算机网络", "有机化学", "物理化学",
    "马克思主义基本原理", "中国近现代史纲要", "工程制图", "化工原理",
    "程序设计基础", "数字逻辑", "材料科学基础", "生物化学",
]

TEACHERS = ["张伟", "李娜", "王强", "刘洋", "陈静", "杨帆", "赵磊", "周敏", "吴涛", "徐莉"]
CLASSES = [
    "化工2301", "化工2302", "计科2301", "计科2302", "材料2301",
    "生工2301", "机械2301", "应化2302", "信管2301", "药学2301",
]

PERIOD_PAIRS = [(1, 2), (3, 4), (5, 6), (7, 8), (9, 10), (11, 12)]


def _rooms_for(building: dict) -> list[dict]:
    floors = {"F-A": 4, "F-B": 4, "F-C": 3, "F-D": 3, "F-XX": 5, "X-8": 3}
    caps = [60, 90, 120, 180]
    out = []
    prefix = building["name"].replace("教", "").replace("楼", "")
    for floor in range(1, floors.get(building["id"], 3) + 1):
        for idx in range(1, 9):
            no = f"{floor}{idx:02d}"
            out.append({
                "name": f"{prefix}{no}",
                "room_no": no,
                "capacity": caps[(floor + idx) % len(caps)],
            })
    return out


def seed(store: Store, weeks: int = 20, density: float = 0.55, seed_value: int = 20251207) -> dict:
    rng = random.Random(seed_value)

    store.upsert_campus([Campus(id=c["id"], name=c["name"]) for c in CAMPUSES])
    store.upsert_building([
        Building(id=b["id"], campus_id=b["campus"], name=b["name"]) for b in BUILDINGS
    ])

    rooms: list[Classroom] = []
    for b in BUILDINGS:
        for r in _rooms_for(b):
            rooms.append(Classroom(
                id=f"{b['id']}::{r['name']}",
                building_id=b["id"],
                campus_id=b["campus"],
                name=r["name"],
                room_no=r["room_no"],
                capacity=r["capacity"],
            ))
    store.upsert_classroom(rooms)

    occupancy: list[Occupancy] = []
    for week in range(1, weeks + 1):
        # 单双周课：一半课程隔周上，让不同周次结果有差异
        for room in rooms:
            for weekday in range(1, 8):
                if weekday >= 6:
                    if rng.random() > 0.18:
                        continue
                elif rng.random() > min(0.95, density + 0.33):
                    continue

                # 教室一天排 1-3 段；晚上概率更低
                pool = PERIOD_PAIRS[:4] if rng.random() > 0.3 else PERIOD_PAIRS
                take = min(len(pool), rng.choices([1, 2, 3], weights=[45, 40, 15])[0])
                for start, end in rng.sample(pool, take):
                    if (week % 2 == 0) and rng.random() < 0.12:
                        continue  # 隔周课
                    occupancy.append(Occupancy(
                        classroom_id=room.id,
                        term=TERM,
                        week=week,
                        weekday=weekday,
                        period_start=start,
                        period_end=end,
                        course=rng.choice(COURSES),
                        teacher=rng.choice(TEACHERS),
                        class_name=rng.choice(CLASSES),
                        raw="",
                    ))

    inserted = store.add_occupancy(occupancy)
    store.set_meta("last_crawl_at", "演示数据 · 未连接教务系统")
    store.set_meta("last_term", TERM)
    store.set_meta("source", "mock")
    store.set_meta("mock", "1")
    return {
        "term": TERM,
        "classrooms": len(rooms),
        "occupancy": inserted,
        "weeks": weeks,
        "source": "mock",
    }
