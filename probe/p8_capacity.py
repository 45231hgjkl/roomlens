"""探一探有没有教室容量接口。"""
import json

import httpx

BASE = "https://inquiry.ecust.edu.cn"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
cookies = json.load(open("data/cookies.json", encoding="utf-8"))

s = httpx.Client(headers={"User-Agent": UA, "Referer": BASE + "/jsxsd/kbcx/kbxx_classroom"},
                 cookies=cookies, timeout=25, follow_redirects=True)

cands = [
    ("POST", "/jsxsd/kbcx/getClassroomByAjax", {"jzwid": "2"}),
    ("POST", "/jsxsd/kbcx/getJbByAjax", {"jzwid": "2"}),
    ("POST", "/jsxsd/kbcx/getClassroomByAjax", {"xqid": "2", "jzwid": "2"}),
    ("GET", "/jsxsd/kbcx/getClassroomByAjax?jzwid=2", None),
    ("POST", "/jsxsd/kbcx/kbxx_classroom_ifr", {"xnxqh": "2026-2027-1", "xqid": "2", "jzwid": "2",
                                                "zc1": "1", "zc2": "1", "jc1": "", "jc2": ""}),
]

for method, path, data in cands:
    try:
        r = s.request(method, BASE + path, data=data)
        body = r.text[:200].replace("\n", " ")
        print(f"[{r.status_code}] {method} {path} len={len(r.text)}")
        print(f"     {body}")
    except Exception as exc:  # noqa: BLE001
        print(f"[ERR] {path}: {exc}")
    print()
