"""解析层测试：用模拟的强智表格验证两种布局都能吃下。"""

from __future__ import annotations

from roomlens.models import parse_period_token, parse_weekday_token
from roomlens.parser import (
    expand_table,
    parse_occupancy_grid,
    parse_selects,
    pick_term,
)
from bs4 import BeautifulSoup


# 布局 A：行 = 教室，列 = 星期，节次写在单元格里
HTML_BY_WEEKDAY = """
<html><body>
<table class="Nsb_r_list">
  <tr><td>教室</td><td>星期一</td><td>星期二</td><td>星期三</td></tr>
  <tr>
    <td>A101</td>
    <td>高等数学<br>张三<br>化工2301<br>第1-2节</td>
    <td></td>
    <td>大学物理<br>李四<br>化工2301<br>第5-6节</td>
  </tr>
  <tr>
    <td>A102</td>
    <td></td>
    <td>数据结构<br>王五<br>计科2301<br>第3-4节</td>
    <td></td>
  </tr>
</table>
</body></html>
"""

# 布局 B：行 = 教室，列 = 节次，星期由请求参数带入
HTML_BY_PERIOD = """
<html><body>
<table>
  <tr><td>教室</td><td>第1节</td><td>第2节</td><td>3-4节</td></tr>
  <tr><td>B201</td><td>操作系统<br>赵六</td><td></td><td>计算机网络<br>钱七</td></tr>
</table>
</body></html>
"""

HTML_LOGIN = """
<html><body>
<form action="/jsxsd/xk/LoginToXk" method="post">
  <input type="hidden" id="encoded" name="encoded" />
  <input type="text" name="RANDOMCODE" />
</form>
</body></html>
"""

HTML_SELECTS = """
<html><body>
<form>
  <select name="xnxqh">
    <option value="2024-2025-2">2024-2025-2</option>
    <option value="2025-2026-1" selected>2025-2026-1</option>
  </select>
  <select name="xqid">
    <option value="">请选择</option>
    <option value="01">奉贤校区</option>
    <option value="02">徐汇校区</option>
  </select>
  <select name="jzwid">
    <option value="F-A">A教</option>
    <option value="F-B">B教</option>
  </select>
</form>
</body></html>
"""


def test_period_token():
    assert parse_period_token("第1-2节") == (1, 2)
    assert parse_period_token("3-4") == (3, 4)
    assert parse_period_token("第五节") == (5, 5)
    assert parse_period_token("7") == (7, 7)
    assert parse_period_token("") == (0, 0)
    assert parse_period_token("没有节次") == (0, 0)


def test_weekday_token():
    assert parse_weekday_token("星期一") == 1
    assert parse_weekday_token("周三") == 3
    assert parse_weekday_token("周日") == 7
    assert parse_weekday_token("星期天") == 7
    assert parse_weekday_token("") == 0


def test_expand_table_handles_rowspan():
    html = """
    <table>
      <tr><td rowspan="2">A101</td><td>x</td></tr>
      <tr><td>y</td></tr>
    </table>"""
    table = BeautifulSoup(html, "lxml").find("table")
    grid = expand_table(table)
    assert grid.rows == 2
    assert grid.get(0, 0) == "A101"
    assert grid.get(1, 0) == "A101"      # rowspan 被填充
    assert grid.get(1, 1) == "y"


def test_parse_by_weekday_layout():
    rows = parse_occupancy_grid(HTML_BY_WEEKDAY)
    assert len(rows) == 3

    a101_mon = next(r for r in rows if r.room_name == "A101" and r.weekday == 1)
    assert (a101_mon.period_start, a101_mon.period_end) == (1, 2)
    assert a101_mon.course == "高等数学"
    assert a101_mon.teacher == "张三"

    a102_tue = next(r for r in rows if r.room_name == "A102" and r.weekday == 2)
    assert (a102_tue.period_start, a102_tue.period_end) == (3, 4)
    assert a102_tue.course == "数据结构"


def test_parse_by_period_layout():
    rows = parse_occupancy_grid(HTML_BY_PERIOD, fallback_weekday=4)
    assert len(rows) == 2
    assert all(r.room_name == "B201" for r in rows)
    assert all(r.weekday == 4 for r in rows)
    periods = {(r.period_start, r.period_end) for r in rows}
    assert periods == {(1, 1), (3, 4)}
    # 没有星期列的布局在缺 fallback 时应当拒绝输出
    assert parse_occupancy_grid(HTML_BY_PERIOD, fallback_weekday=0) == []


def test_empty_cell_ignored():
    rows = parse_occupancy_grid(HTML_BY_WEEKDAY)
    # A101 星期二 是空的，不该产出记录
    assert not any(r.room_name == "A101" and r.weekday == 2 for r in rows)


def test_parse_selects_and_term():
    sel = parse_selects(HTML_SELECTS)
    assert [o["value"] for o in sel["xnxqh"]] == ["2024-2025-2", "2025-2026-1"]
    assert pick_term(sel) == "2025-2026-1"
    assert pick_term(sel, preferred="2024-2025-2") == "2024-2025-2"
    assert [o["text"] for o in sel["xqid"]] == ["请选择", "奉贤校区", "徐汇校区"]


def test_login_page_detection():
    from roomlens.parser import looks_logged_out

    assert looks_logged_out(HTML_LOGIN) is True
    assert looks_logged_out("") is True
    assert looks_logged_out("<html><body><div>教室课表 节次</div></body></html>") is False
