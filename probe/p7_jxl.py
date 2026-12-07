"""探测 getJxlByAjax 返回结构。"""
import json

import httpx

BASE = "https://inquiry.ecust.edu.cn"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
cookies = json.load(open("data/cookies.json", encoding="utf-8"))

s = httpx.Client(headers={"User-Agent": UA, "Referer": BASE + "/jsxsd/kbcx/kbxx_classroom"},
                 cookies=cookies, timeout=30, follow_redirects=True)

for xq in ("1", "2", "3"):
    r = s.post(BASE + "/jsxsd/kbcx/getJxlByAjax", data={"xqid": xq})
    print(f"=== xqid={xq} -> {r.status_code} len={len(r.text)}")
    print("   ", r.text[:600].replace("\n", " "))
    print()

r = s.get(BASE + "/jsxsd/kbxx/initJc", params={"xnxq": "2026-2027-1"})
print("=== initJc ===", r.status_code, r.text[:300])
