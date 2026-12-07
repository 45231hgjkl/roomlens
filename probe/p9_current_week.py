"""在各个学生端页面里找「当前第几周」。"""
import json
import re

import httpx

BASE = "https://inquiry.ecust.edu.cn"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
cookies = json.load(open("data/cookies.json", encoding="utf-8"))

s = httpx.Client(headers={"User-Agent": UA, "Referer": BASE + "/jsxsd/framework/main.jsp"},
                 cookies=cookies, timeout=30, follow_redirects=True)

PAGES = [
    "/jsxsd/framework/main.jsp",
    "/jsxsd/framework/xsMain.jsp",
    "/jsxsd/xskbcx/xskbcx",
    "/jsxsd/xskbcx/xskbcx?xnxq01id=2026-2027-1",
    "/jsxsd/jxzl/jxzl_query",
]

PATTERNS = [
    r"当前[^<>]{0,8}周",
    r"第\s*\d+\s*周",
    r"周次[^<>]{0,20}",
    r"currentWeek[^,;\n]{0,40}",
    r"zc\s*[:=]\s*\d+",
    r"\d{4}-\d{2}-\d{2}",
]

for path in PAGES:
    try:
        r = s.get(BASE + path)
        body = r.text
        print(f"=== {path} -> {r.status_code} len={len(body)}")
        hits = []
        for pat in PATTERNS:
            for m in re.finditer(pat, body):
                frag = " ".join(body[max(0, m.start() - 40):m.end() + 40].split())
                if len(frag) < 200 and frag not in hits:
                    hits.append(frag)
                if len(hits) >= 6:
                    break
            if len(hits) >= 6:
                break
        for h in hits[:6]:
            print("   ", h)
        if not hits:
            print("    (无命中)")
    except Exception as exc:  # noqa: BLE001
        print(f"=== {path} ERR {exc}")
    print()
