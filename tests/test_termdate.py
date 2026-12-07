"""周次换算测试。"""

from __future__ import annotations

from datetime import date

from roomlens.termdate import (
    TERM_STARTS,
    describe,
    resolve_term_start,
    week_of,
    week_start,
)

TERM = "2026-2027-1"
START = date(2026, 9, 7)          # ECUST 2026-2027 秋季学期第一周周一


def test_term_starts_has_current_term():
    assert TERM_STARTS[TERM] == "2026-09-07"


def test_resolve_term_start():
    assert resolve_term_start(TERM) == START
    assert resolve_term_start("2099-2100-1") is None
    assert resolve_term_start("2099-2100-1", "2026-09-14") == date(2026, 9, 14)
    assert resolve_term_start(TERM, "坏数据") is None


def test_week_of():
    assert week_of(START, START) == 1
    assert week_of(START, date(2026, 9, 13)) == 1        # 周日仍算第 1 周
    assert week_of(START, date(2026, 9, 14)) == 2
    assert week_of(START, date(2026, 12, 7)) == 14
    assert week_of(START, date(2026, 9, 6)) == 0         # 开学前
    assert week_of(None, date(2026, 12, 7)) is None      # 不知道起点


def test_week_start():
    assert week_start(TERM, 1) == START
    assert week_start(TERM, 14) == date(2026, 12, 7)
    assert week_start(TERM, 0) is None
    assert week_start("2099-2100-1", 3) is None


def test_describe():
    info = describe(TERM, date(2026, 12, 7))
    assert info["week"] == 14
    assert info["weekday"] == 1
    assert info["term_start"] == "2026-09-07"
    assert info["week_monday"] == "2026-12-07"
    assert info["date"] == "2026-12-07"

    before = describe(TERM, date(2026, 9, 1))
    assert before["week"] == 0
    assert before["week_monday"] == ""                   # 没有"第 0 周周一"

    unknown = describe("2099-2100-1", date(2026, 12, 7))
    assert unknown["week"] is None
    assert unknown["term_start"] == ""
