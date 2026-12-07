"""学期周次换算：日期 -> 第几周星期几。

周次起点来自教务处校历（第一周周一）。ECUST 2026-2027 秋季学期老生
2026-09-07 正式上课，所以第 1 周周一是 9 月 7 日。
换学年时只要在这张表里补一行，或者用 data/config.json 的 term_start 覆盖。
"""

from __future__ import annotations

from datetime import date, timedelta

#: 已知学期的第一周周一（来源：教务处校历通知）
TERM_STARTS: dict[str, str] = {
    "2026-2027-1": "2026-09-07",
    "2026-2027-2": "2027-02-22",
}


def resolve_term_start(term: str, override: str = "") -> date | None:
    """学期第一周周一。override 为空则查内置表。"""
    raw = (override or "").strip() or TERM_STARTS.get(term, "")
    if not raw:
        return None
    try:
        return date.fromisoformat(raw)
    except ValueError:
        return None


def week_of(start: date | None, day: date) -> int | None:
    """day 属于第几周。

    返回 None 表示不知道起点，0 表示学期还没开始。
    """
    if start is None:
        return None
    delta = (day - start).days
    if delta < 0:
        return 0
    return delta // 7 + 1


def week_start(term: str, week: int, override: str = "") -> date | None:
    """第 week 周的周一。"""
    start = resolve_term_start(term, override)
    if start is None or week < 1:
        return None
    return start + timedelta(weeks=week - 1)


def describe(term: str, day: date, override: str = "") -> dict:
    """给 WebUI 用的一站式换算结果。"""
    start = resolve_term_start(term, override)
    week = week_of(start, day)
    monday = (start + timedelta(weeks=week - 1)) if (start and week and week >= 1) else None
    return {
        "date": day.isoformat(),
        "weekday": day.isoweekday(),
        "term": term,
        "week": week,
        "term_start": start.isoformat() if start else "",
        "week_monday": monday.isoformat() if monday else "",
    }
