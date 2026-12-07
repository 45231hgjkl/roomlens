"""探测强智教务系统登录页结构。"""
import re
import requests

BASE = "https://inquiry.ecust.edu.cn"
LOGIN = BASE + "/jsxsd/"

s = requests.Session()
s.headers.update({
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Accept-Language": "zh-CN,zh;q=0.9",
})

r = s.get(LOGIN, timeout=20, verify=True)
print("status:", r.status_code, "len:", len(r.content), "enc:", r.encoding, "apparent:", r.apparent_encoding)
html = r.content.decode(r.apparent_encoding or "gbk", errors="replace")

# 表单
for m in re.finditer(r"<form[^>]*>", html, re.I):
    print("FORM:", m.group(0))

# input
for m in re.finditer(r"<input[^>]*>", html, re.I):
    tag = m.group(0)
    if any(k in tag.lower() for k in ("username", "password", "yzm", "captcha", "role", "name=")):
        print("INPUT:", tag)

# script 里的登录逻辑
for m in re.finditer(r"<script[^>]*>(.*?)</script>", html, re.I | re.S):
    body = m.group(1)
    if "Login" in body or "login" in body or "password" in body.lower():
        print("--- SCRIPT SNIPPET ---")
        print(body.strip()[:1200])

print("=== 含 captcha/yzm 的行 ===")
for line in html.splitlines():
    if re.search(r"captcha|yzm|验证码|RANDOMCODE", line, re.I):
        print(line.strip()[:300])
