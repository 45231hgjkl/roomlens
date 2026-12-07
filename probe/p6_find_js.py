"""从教室查询页里挖出 onChangeXq 等联动接口。"""
import re

html = open("data/room_page.html", encoding="utf-8").read()

for name in ("onChangeXq", "initJc", "onChangeJzw", "getJzw", "initJzw"):
    for m in re.finditer(rf"function\s+{name}\s*\([^)]*\)\s*\{{(.*?)\n\s*\}}", html, re.S):
        print(f"--- {name} ---")
        print(m.group(1).strip()[:1500])
        print()

print("=== 页面里出现的 /jsxsd/ 路径 ===")
for u in sorted(set(re.findall(r"['\"](/jsxsd/[A-Za-z0-9_/\.?=&-]+)", html))):
    print(" ", u)

print("\n=== ajax/getJSON 片段 ===")
for m in re.finditer(r"(url\s*[:=]\s*[^,\n]+)", html):
    print(" ", m.group(1).strip()[:160])
