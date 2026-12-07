"""OCR 冒烟测试：抓几张验证码跑一遍 ddddocr，看输出形态。"""
from __future__ import annotations

import httpx

BASE = "https://inquiry.ecust.edu.cn"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")

import ddddocr  # noqa: E402

ocr = ddddocr.DdddOcr(show_ad=False)

s = httpx.Client(headers={
    "User-Agent": UA,
    "Accept": "image/*,*/*;q=0.8",
    "Referer": BASE + "/jsxsd/",
}, timeout=20, follow_redirects=True)
s.get(BASE + "/jsxsd/")

for i in range(5):
    r = s.get(BASE + "/jsxsd/verifycode.servlet")
    code = ocr.classification(r.content)
    with open(f"data/cap_{i}.jpg", "wb") as fh:
        fh.write(r.content)
    print(f"[{i}] {len(r.content):>5} bytes -> {code!r}")
