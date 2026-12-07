"""登录诊断：把 LoginToXk 的完整前端逻辑和服务端响应打出来。"""
from __future__ import annotations

import re

import httpx

BASE = "https://inquiry.ecust.edu.cn"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")

s = httpx.Client(headers={
    "User-Agent": UA,
    "Accept": "text/html,application/xhtml+xml,*/*;q=0.8",
    "Accept-Language": "zh-CN,zh;q=0.9",
    "Referer": BASE + "/jsxsd/",
}, timeout=25, follow_redirects=True)

html = s.get(BASE + "/jsxsd/").text
print("=== 登录页 script 全文 ===")
for m in re.finditer(r"<script[^>]*>(.*?)</script>", html, re.S | re.I):
    body = m.group(1)
    if any(k in body for k in ("onSubmint", "LoginToXk", "encodeInp", "flag=sess")):
        print(body.strip()[:4000])
        print("---")

print("\n=== 表单字段 ===")
for m in re.finditer(r"<(input|select|textarea)[^>]*>", html, re.I):
    tag = m.group(0)
    if 'name=' in tag or 'id=' in tag:
        print(" ", tag[:220])

print("\n=== 页面里的登录相关提示 ===")
for line in html.splitlines():
    if re.search(r"验证码|密码|登录|锁定|次数", line) and len(line.strip()) < 400:
        print("  ", line.strip()[:300])
