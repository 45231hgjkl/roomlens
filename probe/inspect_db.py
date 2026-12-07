"""看一眼库里真实抓到的结构。"""
import sqlite3
import sys

TERM = sys.argv[1] if len(sys.argv) > 1 else "2026-2027-1"
c = sqlite3.connect("data/roomlens.db")
c.row_factory = sqlite3.Row

print("== 校区 ==")
for r in c.execute(
    "SELECT cp.id, cp.name, (SELECT COUNT(*) FROM classroom WHERE campus_id=cp.id) n FROM campus cp"
):
    print(f"  {r['id']:<4} {r['name']:<8} {r['n']} 间")

print("== 教学楼 ==")
for r in c.execute(
    "SELECT b.id, b.campus_id, b.name,"
    " (SELECT COUNT(*) FROM classroom WHERE building_id=b.id) n FROM building b"
):
    print(f"  {r['id']:<10} campus={r['campus_id']:<4} {r['name']:<10} {r['n']} 间")

print(f"== 教室样例 (term={TERM}) ==")
rows = c.execute(
    "SELECT DISTINCT cl.name, cl.building_id, cl.campus_id, cl.capacity"
    " FROM classroom cl JOIN occupancy o ON o.classroom_id=cl.id"
    " WHERE o.term=? LIMIT 15", (TERM,)
).fetchall()
for r in rows:
    print(f"  {r['name']:<12} bld={r['building_id']:<10} campus={r['campus_id']} cap={r['capacity']}")

print("== 占用样例 ==")
for r in c.execute(
    "SELECT classroom_id, weekday, period_start, period_end, course, teacher, class_name, raw"
    " FROM occupancy WHERE term=? LIMIT 8", (TERM,)
):
    print(" ", dict(r))

print("== 周次分布 ==")
for r in c.execute(
    "SELECT week, COUNT(*) n FROM occupancy WHERE term=? GROUP BY week ORDER BY week", (TERM,)
):
    print(f"  w{r['week']:<3} {r['n']}")

print("== 每天占用数 ==")
for r in c.execute(
    "SELECT weekday, COUNT(*) n FROM occupancy WHERE term=? GROUP BY weekday", (TERM,)
):
    print(f"  周{r['weekday']} {r['n']}")
