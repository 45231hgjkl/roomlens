"""强智教务客户端：教室查询页、基础数据、占用网格抓取。"""

from __future__ import annotations

import re

import httpx

from .config import Settings
from .parser import (
    RoomOccupancyRow,
    parse_occupancy_grid,
    parse_room_list,
    parse_selects,
    pick_term,
)
from .qz_login import is_authenticated


# 语义 -> 可能的表单字段名（强智各版本命名略有差异）
FIELD_ALIASES = {
    "term":      ("xnxqh", "xnxqid", "xnxq", "xnxqh_id"),
    "campus":    ("xqid", "xq", "xqId"),
    "building":  ("jzwid", "jzw", "jxlid", "jzwId"),
    "week1":     ("zc1", "zc", "zcstart", "qsZc"),
    "week2":     ("zc2", "zzZc"),
    "period1":   ("jc1", "jc", "qsJc"),
    "period2":   ("jc2", "zzJc"),
    "classroom": ("classroomID", "jsid", "classroomid"),
    "dept":      ("skyx", "yxid"),
}


def decode(resp: httpx.Response) -> str:
    raw = resp.content
    for enc in ("utf-8", "gb18030"):
        try:
            text = raw.decode(enc)
        except UnicodeDecodeError:
            continue
        if text.count("\ufffd") < 5:
            return text
    return raw.decode("gb18030", errors="replace")


class QzClient:
    def __init__(self, settings: Settings, client: httpx.AsyncClient) -> None:
        self.s = settings
        self.c = client
        self._fields: dict[str, str] = {}
        self._page_html: str = ""

    # ---------- 页面 ----------

    async def classroom_page(self) -> str:
        r = await self.c.get(self.s.url("/jsxsd/kbcx/kbxx_classroom"))
        r.raise_for_status()
        html = decode(r)
        self._page_html = html
        self._fields = self._discover_fields(html)
        return html

    @staticmethod
    def _discover_fields(html: str) -> dict[str, str]:
        names = set(re.findall(r'name=["\']([A-Za-z0-9_]+)["\']', html or ""))
        found: dict[str, str] = {}
        for semantic, aliases in FIELD_ALIASES.items():
            for alias in aliases:
                if alias in names:
                    found[semantic] = alias
                    break
        return found

    def _field(self, semantic: str, default: str) -> str:
        return self._fields.get(semantic, default)

    async def ensure_login(self) -> bool:
        return await is_authenticated(self.c, self.s)

    # ---------- 基础数据 ----------

    async def bootstrap(self) -> dict:
        """返回 {'term': str, 'captcha_free': bool, 'campuses': [...], 'buildings': [...], 'selects': {...}}"""
        html = await self.classroom_page()
        selects = parse_selects(html)
        term = pick_term(selects, self.s.term)

        campuses = _options(selects, ("xqid", "xq", "xqId"))
        buildings = _options(selects, ("jzwid", "jzw", "jxlid", "jzwId"))
        return {
            "term": term,
            "campuses": campuses,
            "buildings": buildings,
            "selects": {k: v for k, v in selects.items()},
        }

    # ---------- 占用抓取 ----------

    async def occupancy(
        self,
        term: str,
        week_start: int,
        week_end: int,
        campus_id: str = "",
        building_id: str = "",
        weekday: int = 0,
    ) -> list[RoomOccupancyRow]:
        """抓一次教室占用网格。weekday=0 表示整周。"""
        data = {
            self._field("term", "xnxqh"): term,
            self._field("campus", "xqid"): campus_id,
            self._field("building", "jzwid"): building_id,
            self._field("dept", "skyx"): "",
            self._field("classroom", "classroomID"): "",
            "jx0601id": "",
            "jx0601mc": "",
            self._field("week1", "zc1"): str(week_start),
            self._field("week2", "zc2"): str(week_end),
            self._field("period1", "jc1"): "",
            self._field("period2", "jc2"): "",
        }
        if weekday:
            data["skxq"] = str(weekday)
            data["skxq1"] = str(weekday)

        r = await self.c.post(self.s.url("/jsxsd/kbcx/kbxx_classroom_ifr"), data=data)
        r.raise_for_status()
        html = decode(r)
        if "LoginToXk" in html and "kbxx_classroom" not in html:
            raise PermissionError("会话失效，需要重新登录")
        return parse_occupancy_grid(html, fallback_weekday=weekday, fallback_week=week_start)

    async def room_directory(self, campus_id: str = "", building_id: str = "") -> list[dict]:
        """教室清单（部分学校在查询页表格里给出）。"""
        html = await self.classroom_page()
        rooms = parse_room_list(html)
        return rooms

    async def query_first_day(self, term: str, week: int, building_id: str) -> list[RoomOccupancyRow]:
        return await self.occupancy(term, week, week, building_id=building_id, weekday=1)


def _options(selects: dict[str, list[dict]], names: tuple[str, ...]) -> list[dict]:
    for name in names:
        opts = selects.get(name)
        if opts:
            return [o for o in opts if o["value"] not in ("", "0", "全部", "请选择")]
    return []
