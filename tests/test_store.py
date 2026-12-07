"""存储层与查询逻辑测试。"""

from __future__ import annotations

import pytest

from roomlens.models import Building, Campus, Classroom, Occupancy
from roomlens.store import Store

TERM = "2025-2026-1"


@pytest.fixture()
def store(tmp_path):
    s = Store(tmp_path / "t.db")
    s.upsert_campus([
        Campus("01", "奉贤校区"),
        Campus("02", "徐汇校区"),
    ])
    s.upsert_building([
        Building("F-A", "01", "A教"),
        Building("X-8", "02", "八教"),
    ])
    s.upsert_classroom([
        Classroom(id="F-A::A101", building_id="F-A", campus_id="01", name="A101",
                  room_no="101", capacity=120),
        Classroom(id="F-A::A102", building_id="F-A", campus_id="01", name="A102",
                  room_no="102", capacity=60),
        Classroom(id="X-8::801", building_id="X-8", campus_id="02", name="801",
                  room_no="801", capacity=180),
    ])
    yield s
    s.close()


def _occ(room, weekday, a, b, course="课"):
    return Occupancy(room, TERM, 1, weekday, a, b, course)


def test_free_rooms_excludes_busy(store):
    store.add_occupancy([
        _occ("F-A::A101", 1, 1, 2),          # A101 周一 1-2 节有课
        _occ("F-A::A102", 1, 3, 4, "英语"),   # A102 周一 3-4 节有课
    ])
    free = store.free_rooms(TERM, week=1, weekday=1, periods=[1, 2])
    names = {r["classroom_name"] for r in free}
    assert "A101" not in names
    assert "A102" in names
    assert "801" in names


def test_multi_period_requires_all_free(store):
    store.add_occupancy([
        _occ("F-A::A101", 2, 1, 2),
        _occ("F-A::A102", 2, 5, 6),
    ])
    # 1-4 节：A102 只有 5-6 节有课 → 空闲
    free = store.free_rooms(TERM, week=1, weekday=2, periods=[1, 2, 3, 4])
    names = {r["classroom_name"] for r in free}
    assert names == {"A102", "801"}

    # 1-6 节：两个都有占用 → 只剩 801
    free = store.free_rooms(TERM, week=1, weekday=2, periods=list(range(1, 7)))
    assert [r["classroom_name"] for r in free] == ["801"]


def test_week_isolation(store):
    store.add_occupancy([_occ("F-A::A101", 1, 1, 2)])
    free_w1 = store.free_rooms(TERM, week=1, weekday=1, periods=[1, 2])
    free_w2 = store.free_rooms(TERM, week=2, weekday=1, periods=[1, 2])
    assert "A101" not in {r["classroom_name"] for r in free_w1}
    assert "A101" in {r["classroom_name"] for r in free_w2}


def test_filters(store):
    store.add_occupancy([])
    big = store.free_rooms(TERM, 1, 1, [1], min_capacity=100)
    assert {r["classroom_name"] for r in big} == {"A101", "801"}

    only_xh = store.free_rooms(TERM, 1, 1, [1], campus_id="02")
    assert {r["classroom_name"] for r in only_xh} == {"801"}

    kw = store.free_rooms(TERM, 1, 1, [1], keyword="A1")
    assert {r["classroom_name"] for r in kw} == {"A101", "A102"}


def test_occupancy_is_idempotent(store):
    batch = [_occ("F-A::A101", 1, 1, 2, "高数")]
    first = store.add_occupancy(batch)
    second = store.add_occupancy(batch)
    assert first == 1
    assert second == 0                      # 唯一索引挡住重复
    assert store.stats()["occupancy"] == 1


def test_busy_rooms_and_week_grid(store):
    store.add_occupancy([
        _occ("F-A::A101", 1, 1, 2, "高数"),
        _occ("F-A::A102", 1, 3, 4, "英语"),
    ])
    busy = store.busy_rooms(TERM, 1, 1, 2)
    assert [r["classroom_name"] for r in busy] == ["A101"]
    assert busy[0]["course"] == "高数"

    grid = store.grid(TERM, 1, campus_id="01", limit_rooms=10)
    room = next(r for r in grid["rooms"] if r["classroom_name"] == "A101")
    busy_slots = [(s["weekday"], s["period"]) for s in room["slots"] if s["busy"]]
    assert busy_slots == [(1, 1), (1, 2)]


def test_stats(store):
    st = store.stats()
    assert st["campuses"] == 2
    assert st["buildings"] == 2
    assert st["classrooms"] == 3
    assert st["source"] == ""
