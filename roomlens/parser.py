"""强智（QZ）页面解析：下拉选项、教室占用网格、教室清单。

强智不同学校、不同版本的 ``kbxx_classroom_ifr`` 返回结构有差异，这里做
自适应：先把表格展开成二维网格（处理 rowspan / colspan），再按表头语义
判断「行=教室，列=星期」还是「行=教室，列=节次」。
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
    klass = lines[2] if len(lines) > 2 else ""
    # 常见形态：课程名 教室 教师 —— 超过 3 行时把尾巴并进班级
    if len(lines) > 3:
        klass = " ".join(lines[2:])
    return (course, teacher, klass)


def parse_occupancy_grid(
    html: str, fallback_weekday: int = 0, fallback_week: int = 0,
) -> list[RoomOccupancyRow]:
    """解析教室占用表格。

    支持两种布局：
      A) 行 = 教室，列 = 星期（单元格里自带节次，或整列就是某一天的节次）
      B) 行 = 教室，列 = 节次（weekday 由 fallback_weekday 提供）
    """
    table = biggest_table(html)
    if table is None:
        return []

    grid = expand_table(table)
    if grid.rows < 2 or grid.cols < 2:
        return []

    # 找表头行：包含"星期"或"节"字样的前 3 行
    header_row = -1
    for r in range(min(3, grid.rows)):
        row_text = " ".join(grid.row_values(r))
        if _WEEK_HEADER.search(row_text) or _PERIOD_HEADER.search(row_text):
            header_row = r
            break
    if header_row < 0:
        header_row = 0

    # 列语义
    col_weekday: dict[int, int] = {}
    col_period: dict[int, tuple[int, int]] = {}
    for c in range(grid.cols):
        hdr = grid.get(header_row, c)
        if not hdr:
            # 多行表头：向上合并
            hdr = " ".join(
                grid.get(r, c) for r in range(max(0, header_row - 1), header_row + 1)
            )
        wd = parse_weekday_token(hdr)
        if wd:
            col_weekday[c] = wd
            continue
        ps, pe = parse_period_token(hdr)
        if ps:
            col_period[c] = (ps, pe)

    rows_out: list[RoomOccupancyRow] = []
    for r in range(header_row + 1, grid.rows):
        # 行首教室名：取最左侧非空、且不像节次/星期的文本
        room_name = ""
        name_col = -1
        for c in range(grid.cols):
            txt = grid.get(r, c)
            if not txt:
                continue
            if parse_weekday_token(txt) or parse_period_token(txt)[0]:
                continue
            room_name = one_line(txt)
            name_col = c
            break
        if not room_name:
            continue

        for c in range(name_col + 1, grid.cols):
            cell = grid.cells.get((r, c))
            if cell is None or not cell.origin:
                continue
            text = cell.text
            if not text.strip():
                continue
            if text.strip() in {"-", "—", "/", "无", "空"}:
                continue

            course, teacher, klass = _split_cell(text)

            # 情况 A：列 = 星期
            if col_weekday:
                wd = col_weekday.get(c, fallback_weekday)
                ps, pe = parse_period_token(text)
                if not ps:
                    ps, pe = parse_period_token(grid.get(header_row, c))
                if not ps:
                    ps, pe = (1, 12)
                if not wd:
                    continue
                rows_out.append(RoomOccupancyRow(
                    room_name=room_name, weekday=wd, period_start=ps,
                    period_end=pe, raw=one_line(text),
                    course=course, teacher=teacher, class_name=klass,
                ))
                continue

            # 情况 B：列 = 节次
            ps, pe = col_period.get(c, (0, 0))
            if not ps:
                ps, pe = parse_period_token(text)
            if not ps:
                continue
            wd = fallback_weekday
            if not wd:
                continue
            rows_out.append(RoomOccupancyRow(
                room_name=room_name, weekday=wd, period_start=ps,
                period_end=pe, raw=one_line(text),
                course=course, teacher=teacher, class_name=klass,
            ))

    return rows_out


# ---------------------------------------------------------------- 教室清单


_ROOM_CELL = re.compile(r"^[A-Za-z\u4e00-\u9fa5]{0,6}\d{3,4}[A-Za-z]?$")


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
