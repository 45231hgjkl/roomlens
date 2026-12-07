"""数据模型。"""

from __future__ import annotations

from dataclasses import dataclass, field


#: 一天最多 12 节（上午 1-4、下午 5-8、晚上 9-12）
MAX_PERIOD = 12

PERIOD_LABELS = {
    1: "第1节", 2: "第2节", 3: "第3节", 4: "第4节",
    5: "第5节", 6: "第6节", 7: "第7节", 8: "第8节",
    9: "第9节", 10: "第10节", 11: "第11节", 12: "第12节",
}

WEEKDAY_LABELS = {1: "周一", 2: "周二", 3: "周三", 4: "周四", 5: "周五", 6: "周六", 7: "周日"}

_PERIOD_WORDS = {
    "一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8,
    "九": 9, "十": 10, "十一": 11, "十二": 12,
}


@dataclass
class Campus:
    id: str
    name: str


@dataclass
class Building:
    id: str
    campus_id: str
    name: str


@dataclass
class Classroom:
    id: str
    building_id: str
    campus_id: str
    name: str
    capacity: int = 0
    room_no: str = ""


@dataclass
class Occupancy:
    """某教室在某学期 / 周 / 星期 / 节次区间被占用。"""

    classroom_id: str
    term: str
    week: int
    weekday: int
    period_start: int
    period_end: int
    course: str = ""
    teacher: str = ""
    class_name: str = ""
    raw: str = ""

    def key(self) -> tuple:
        return (
            self.classroom_id, self.term, self.week,
            self.weekday, self.period_start, self.period_end, self.course,
        )


@dataclass
class RoomSlot:
    """WebUI 用的展平记录：教室 + 一条占用。"""

    classroom_id: str
    classroom_name: str
    building_name: str
    campus_name: str
    capacity: int
    weekday: int
    period_start: int
    period_end: int
    course: str
    teacher: str
    class_name: str


@dataclass
class CrawlReport:
    term: str = ""
    campuses: int = 0
    buildings: int = 0
    classrooms: int = 0
    occupancy: int = 0
    weeks: list[int] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {
            "term": self.term,
            "campuses": self.campuses,
            "buildings": self.buildings,
            "classrooms": self.classrooms,
            "occupancy": self.occupancy,
            "weeks": self.weeks,
            "errors": self.errors,
        }


def parse_period_token(text: str) -> tuple[int, int]:
    """把 '第1-2节' / '1-2' / '3' / '第五节' 解析成 (start, end)。"""
    import re

    t = (text or "").strip()
    if not t:
        return (0, 0)

    def num(tok: str) -> int:
        tok = tok.strip()
        if tok.isdigit():
            return int(tok)
        return _PERIOD_WORDS.get(tok, 0)

    m = re.search(r"(\d{1,2})\s*[-~－—]\s*(\d{1,2})", t)
    if m:
        a, b = int(m.group(1)), int(m.group(2))
        return (min(a, b), max(a, b))

    m = re.search(r"[（(]?\s*(\d{1,2})\s*[）)]?\s*节", t)
    if m:
        return (int(m.group(1)), int(m.group(1)))

    m = re.search(r"第\s*([一二三四五六七八九十]{1,2})\s*节", t)
    if m:
        n = num(m.group(1))
        return (n, n)

    m = re.fullmatch(r"(\d{1,2})", t)
    if m:
        return (int(m.group(1)), int(m.group(1)))

    return (0, 0)


def parse_weekday_token(text: str) -> int:
    """'星期一' / '周一' / '周一(1)' / '1' -> 1..7，解析不出返回 0。"""
    import re

    t = (text or "").strip()
    if not t:
        return 0
    for i, label in WEEKDAY_LABELS.items():
        if label in t or label.replace("周", "星期") in t:
            return i
    names = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "日": 7, "天": 7}
    m = re.search(r"(?:星期|周)\s*([一二三四五六日天])", t)
    if m:
        return names[m.group(1)]
    m = re.fullmatch(r"[（(]?\s*([1-7])\s*[）)]?", t)
    if m:
        return int(m.group(1))
    return 0
