"""强智（QZ）页面解析：下拉选项、教室占用网格、教室清单。

强智 ``kbxx_classroom_ifr`` 的典型返回是两行表头的大表：

    行0:  (空)  星期一(colspan=6)  星期二(colspan=6) ... 星期日
    行1:  教室\\节次  01~02节  03~04节 ... 11~12节  (每天重复 6 段)
    行2+: 教室名 + 42 个占用格

一门连上 4 节的课会以 colspan=2 横跨两个时段列，因此要把 origin 单元格
覆盖的列合并成一个 ``[period_start, period_end]`` 区间。

同时兼容两种紧凑布局：
    A) 行 = 教室，列 = 星期，节次写在单元格文本里
    B) 行 = 教室，列 = 节次，星期由调用方传入
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from bs4 import BeautifulSoup, Tag

from .models import parse_period_token, parse_weekday_token

_WS = re.compile(r"[ \t\u3000]+")
_BR = re.compile(r"(?i)<br\s*/?>")
_BLOCK = re.compile(r"(?i)</(?:div|p|li|tr|td)>")


def clean_text(node: Tag | str) -> str:
    if isinstance(node, str):
        html = node
    else:
        html = node.decode_contents()
    html = _BR.sub("\n", html)
    html = _BLOCK.sub("\n", html)
    soup = BeautifulSoup(html, "lxml")
    text = soup.get_text("\n")
    lines = [_WS.sub(" ", ln).strip() for ln in text.splitlines()]
    return "\n".join(ln for ln in lines if ln)


def one_line(text: str) -> str:
    return " ".join(part for part in text.splitlines() if part.strip()).strip()


# ---------------------------------------------------------------- 下拉选项


def parse_selects(html: str) -> dict[str, list[dict]]:
    """返回 {select_name: [{'value':..., 'text':..., 'selected':bool}]}。"""
    soup = BeautifulSoup(html or "", "lxml")
    out: dict[str, list[dict]] = {}
    for sel in soup.find_all("select"):
        name = sel.get("name") or sel.get("id")
        if not name:
            continue
        opts = []
        for opt in sel.find_all("option"):
            opts.append({
                "value": (opt.get("value") or "").strip(),
                "text": one_line(opt.get_text()),
                "selected": opt.has_attr("selected"),
            })
        out[name] = opts
    return out


def pick_term(selects: dict[str, list[dict]], preferred: str = "") -> str:
    """从下拉里挑学年学期，优先当前默认选中项。"""
    for key in ("xnxqh", "xnxqid", "xnxq", "xq"):
        opts = selects.get(key)
        if not opts:
            continue
        for opt in opts:
            if opt["value"] == preferred:
                return preferred
        for opt in opts:
            if opt["selected"] and opt["value"]:
                return opt["value"]
        for opt in opts:
            if re.fullmatch(r"\d{4}-\d{4}-[12]", opt["value"]):
                return opt["value"]
    return preferred


def pick_options(selects: dict[str, list[dict]], *names: str) -> list[dict]:
    for name in names:
        if name in selects:
            return selects[name]
    return []


# ---------------------------------------------------------------- 表格展开


@dataclass
class Cell:
    row: int
    col: int
    text: str
    origin: bool = True       # 是否为合并单元格的左上角
    tag: str = "td"
    rowspan: int = 1
    colspan: int = 1


@dataclass
class Grid:
    rows: int
    cols: int
    cells: dict[tuple[int, int], Cell] = field(default_factory=dict)

    def get(self, r: int, c: int) -> str:
        cell = self.cells.get((r, c))
        return cell.text if cell else ""

    def row_values(self, r: int) -> list[str]:
        return [self.get(r, c) for c in range(self.cols)]


def expand_table(table: Tag) -> Grid:
    grid = Grid(rows=0, cols=0)
    trs = table.find_all("tr")
    r = 0
    for tr in trs:
        c = 0
        for cell in tr.find_all(["td", "th"], recursive=False) or tr.find_all(["td", "th"]):
            while (r, c) in grid.cells:
                c += 1
            try:
                rs = max(1, int(cell.get("rowspan") or 1))
                cs = max(1, int(cell.get("colspan") or 1))
            except (TypeError, ValueError):
                rs = cs = 1
            text = clean_text(cell)
            for dr in range(rs):
                for dc in range(cs):
                    grid.cells[(r + dr, c + dc)] = Cell(
                        row=r + dr, col=c + dc, text=text,
                        origin=(dr == 0 and dc == 0), tag=cell.name or "td",
                        rowspan=rs, colspan=cs,
                    )
            c += cs
        r += 1
        grid.rows = max(grid.rows, r)
        grid.cols = max(grid.cols, c)
    return grid


def biggest_table(html: str) -> Tag | None:
    soup = BeautifulSoup(html or "", "lxml")
    best, best_score = None, -1
    for table in soup.find_all("table"):
        grid = expand_table(table)
        score = grid.rows * grid.cols
        if score > best_score:
            best, best_score = table, score
    return best


# ---------------------------------------------------------------- 占用网格

_WEEK_HEADER = re.compile(r"星期|周[一二三四五六日天]")
_PERIOD_HEADER = re.compile(r"节|第\s*\d+\s*[-~]\s*\d+")

_SKIP_CELLS = {"-", "—", "/", "无", "空", "　"}


@dataclass
class RoomOccupancyRow:
    room_name: str
    weekday: int
    period_start: int
    period_end: int
    raw: str
    course: str = ""
    teacher: str = ""
    class_name: str = ""


def _split_cell(text: str) -> tuple[str, str, str]:
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if not lines:
        return ("", "", "")
    course = lines[0]
    teacher = lines[1] if len(lines) > 1 else ""
    klass = " ".join(lines[2:]) if len(lines) > 2 else (lines[2] if len(lines) > 2 else "")
    return (course, teacher, klass)


def _locate_headers(grid: Grid) -> tuple[int, int]:
    """返回 (星期行, 节次行)，找不到为 -1。

    判定用列占比而不是绝对数量：真实表格是 43 列（1 列教室 + 42 列时段），
    表头行里几乎每一列都是「星期一」或「01~02节」；数据行只有零星几列含
    节次字样，占比一卡就区分开了。
    """
    weekday_row = period_row = -1
    cols = max(1, grid.cols)
    wd_min = max(2, int(cols * 0.5))
    pd_min = max(2, int(cols * 0.6) + 1)

    for r in range(min(5, grid.rows)):
        row = grid.row_values(r)
        wd_hits = sum(1 for v in row if parse_weekday_token(v))
        pd_hits = sum(1 for v in row if parse_period_token(v)[0])
        if weekday_row < 0 and wd_hits >= wd_min:
            weekday_row = r
            continue
        if period_row < 0 and pd_hits >= pd_min and wd_hits == 0:
            if weekday_row < 0 or r <= weekday_row + 1:
                period_row = r
    return weekday_row, period_row


def parse_occupancy_grid(
    html: str, fallback_weekday: int = 0, fallback_week: int = 0,
) -> list[RoomOccupancyRow]:
    """解析教室占用表格，返回「教室 × 星期 × 节次区间」记录。"""
    table = biggest_table(html)
    if table is None:
        return []

    grid = expand_table(table)
    if grid.rows < 2 or grid.cols < 2:
        return []

    weekday_row, period_row = _locate_headers(grid)
    header_end = max(weekday_row, period_row, 0)

    # 列语义：星期取 weekday_row，节次取 period_row
    cols: dict[int, tuple[int, int, int]] = {}
    for c in range(grid.cols):
        wd = parse_weekday_token(grid.get(weekday_row, c)) if weekday_row >= 0 else 0
        ps = pe = 0
        if period_row >= 0:
            ps, pe = parse_period_token(grid.get(period_row, c))
        if not wd:
            wd = fallback_weekday
        cols[c] = (wd, ps, pe)

    has_period_header = any(ps for (_, ps, _) in cols.values())

    rows_out: list[RoomOccupancyRow] = []
    for r in range(header_end + 1, grid.rows):
        # 行首教室名：最左侧不是星期/节次的非空格
        name_col = -1
        room_name = ""
        for c in range(grid.cols):
            cell = grid.cells.get((r, c))
            if cell is None or not cell.text.strip():
                continue
            txt = cell.text.strip()
            if parse_weekday_token(txt) or parse_period_token(txt)[0]:
                continue
            name_col, room_name = c, one_line(txt)
            break
        if name_col < 0 or not room_name:
            continue

        for c in range(name_col + 1, grid.cols):
            cell = grid.cells.get((r, c))
            if cell is None or not cell.origin:
                continue
            text = cell.text.strip()
            if not text or text in _SKIP_CELLS:
                continue

            span = [
                cc for cc in range(c, min(c + max(1, cell.colspan), grid.cols))
                if cc in cols
            ]
            if not span:
                continue
            wd = cols[span[0]][0]
            if not wd:
                continue

            if has_period_header:
                # 列位置为准 —— 单元格里的 "(1-8周)" 是周次，不是节次
                ps = min(cols[cc][1] for cc in span)
                pe = max(cols[cc][2] for cc in span)
            else:
                ps, pe = parse_period_token(text)
                if not ps:
                    ps, pe = cols[span[0]][1], cols[span[0]][2]
            if not ps:
                continue

            course, teacher, klass = _split_cell(text)
            rows_out.append(RoomOccupancyRow(
                room_name=room_name, weekday=wd, period_start=ps,
                period_end=pe, raw=one_line(text),
                course=course, teacher=teacher, class_name=klass,
            ))

    return _merge_adjacent(rows_out)


def _merge_adjacent(rows: list[RoomOccupancyRow]) -> list[RoomOccupancyRow]:
    """同一教室 + 星期 + 课程 + 教师 + 班级的相邻节次合并成一段。

    强智会把连上 4 节的课在 01~02 和 03~04 两个格子里各写一遍，
    不合并的话 WebUI 里同一门课会显示成两条。
    """
    if not rows:
        return rows

    buckets: dict[tuple, list[RoomOccupancyRow]] = {}
    for row in rows:
        key = (row.room_name, row.weekday, row.course, row.teacher, row.class_name)
        buckets.setdefault(key, []).append(row)

    merged: list[RoomOccupancyRow] = []
    for group in buckets.values():
        group.sort(key=lambda x: (x.period_start, x.period_end))
        current = group[0]
        for nxt in group[1:]:
            if nxt.period_start <= current.period_end + 1:
                current = RoomOccupancyRow(
                    room_name=current.room_name,
                    weekday=current.weekday,
                    period_start=min(current.period_start, nxt.period_start),
                    period_end=max(current.period_end, nxt.period_end),
                    raw=current.raw,
                    course=current.course,
                    teacher=current.teacher,
                    class_name=current.class_name,
                )
            else:
                merged.append(current)
                current = nxt
        merged.append(current)

    merged.sort(key=lambda x: (x.room_name, x.weekday, x.period_start))
    return merged


# ---------------------------------------------------------------- 教室清单


def parse_room_list(html: str) -> list[dict]:
    """从表格里捞教室名 + 容量（列头含"容量"/"座位"时）。"""
    table = biggest_table(html)
    if table is None:
        return []
    grid = expand_table(table)
    header_row = 0
    for r in range(min(3, grid.rows)):
        row_text = " ".join(grid.row_values(r))
        if "教室" in row_text or "容量" in row_text:
            header_row = r
            break

    name_col, cap_col, bld_col = 0, -1, -1
    for c in range(grid.cols):
        hdr = grid.get(header_row, c)
        if not hdr:
            continue
        if cap_col < 0 and any(k in hdr for k in ("容量", "座位", "人数")):
            cap_col = c
        if bld_col < 0 and ("教学楼" in hdr or "楼栋" in hdr):
            bld_col = c
        if name_col == 0 and c != 0 and "教室" in hdr:
            name_col = c

    out: list[dict] = []
    for r in range(header_row + 1, grid.rows):
        name = one_line(grid.get(r, name_col if name_col >= 0 else 0))
        if not name:
            continue
        cap = 0
        if cap_col >= 0:
            m = re.search(r"\d+", grid.get(r, cap_col))
            if m:
                cap = int(m.group(0))
        bld = one_line(grid.get(r, bld_col)) if bld_col >= 0 else ""
        out.append({"room_name": name, "capacity": cap, "building": bld})
    return out


def looks_logged_out(html: str) -> bool:
    """判断是否被踢回登录页。"""
    if not html:
        return True
    return bool(
        re.search(r"name=[\"']?encoded", html, re.I)
        or "LoginToXk" in html
        or "请输入验证码" in html
    ) and not re.search(r"kbxx_classroom|教室课表|节次", html)
