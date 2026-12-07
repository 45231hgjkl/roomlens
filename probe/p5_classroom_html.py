"""抓一次 kbxx_classroom_ifr 原始响应，分析表格真实结构。"""
from __future__ import annotations

import json
import sys

import httpx

sys.path.insert(0, ".")
from roomlens.parser import biggest_table, expand_table, parse_selects  # noqa: E402

BASE = "https://inquiry.ecust.edu.cn"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")

cookies = json.load(open("data/cookies.json", encoding="utf-8"))
s = httpx.Client(headers={
    "User-Agent": UA, "Referer": BASE + "/jsxsd/",
    "Accept": "text/html,application/xhtml+xml,*/*;q=0.8",
}, cookies=cookies, timeout=30, follow_redirects=True)

page = s.get(BASE + "/jsxsd/kbcx/kbxx_classroom").content.decode("utf-8", "replace")
open("data/room_page.html", "w", encoding="utf-8").write(page)
print("查询页长度:", len(page))
sel = parse_selects(page)
print("下拉:", {k: [o["value"] + ":" + o["text"] for o in v][:6] for k, v in sel.items()})
print("表单 name:", sorted(set(__import__("re").findall(r'name=["\']([\w]+)["\']', page))))

for tag in ("xnxqh", "xqid", "jzwid", "zc", "jc"):
    for m in __import__("re").finditer(rf'<select[^>]*name=["\']?{tag}["\']?[^>]*>.*?</select>', page, 16 | 2):
        print(f"\n--- select {tag} ---")
        print(" ".join(m.group(0).split())[:600])

# 抓一周/一个校区的占用
data = {
    "xnxqh": "2026-2027-1", "skyx": "", "xqid": "2", "jzwid": "",
    "classroomID": "", "jx0601id": "", "jx0601mc": "",
    "zc1": "3", "zc2": "3", "jc1": "", "jc2": "",
}
r = s.post(BASE + "/jsxsd/kbcx/kbxx_classroom_ifr", data=data)
html = r.content.decode("utf-8", "replace")
open("data/room_ifr.html", "w", encoding="utf-8").write(html)
print("\n=== ifr 响应:", r.status_code, "len:", len(html))

table = biggest_table(html)
if table is None:
    print("没找到表格")
    raise SystemExit(0)

grid = expand_table(table)
print(f"表格 {grid.rows} 行 x {grid.cols} 列")
for r_ in range(min(4, grid.rows)):
    vals = [v.replace("\n", "¶")[:26] for v in grid.row_values(r_)]
    print(f"  行{r_}: {vals}")
print("\n... 最后一行:")
print([v.replace("\n", "¶")[:26] for v in grid.row_values(grid.rows - 1)])

print("\n=== 表头前 200 字符 ===")
print(" ".join(str(table)[:400].split()))
