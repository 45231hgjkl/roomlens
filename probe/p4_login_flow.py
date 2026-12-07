"""登录链路全流程诊断：插噪串 -> 验证码 -> 提交 -> 看服务端到底说什么。"""
from __future__ import annotations

import os
import re
import sys

import httpx

sys.path.insert(0, ".")
from roomlens.qz_login import fetch_sess_token, ocr_captcha, weave_encoded  # noqa: E402

BASE = "https://inquiry.ecust.edu.cn"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")

USER = os.getenv("ROOMLENS_USER", "")
PWD = os.getenv("ROOMLENS_PASSWORD", "")
if not USER or not PWD:
    print("缺 ROOMLENS_USER / ROOMLENS_PASSWORD")
    raise SystemExit(2)

import asyncio  # noqa: E402

s = httpx.Client(headers={
    "User-Agent": UA,
    "Accept": "text/html,application/xhtml+xml,*/*;q=0.8",
    "Accept-Language": "zh-CN,zh;q=0.9",
    "Referer": BASE + "/jsxsd/",
}, timeout=25, follow_redirects=True)

def jar_str(client: httpx.Client) -> dict[str, str]:
    return {f"{c.name}@{c.path}": c.value for c in client.cookies.jar}


r0 = s.get(BASE + "/jsxsd/")
print("1) GET /jsxsd/ ->", r0.status_code, "cookies:", jar_str(s))

class _Adapter:
    """把同步 client 包成 fetch_sess_token 需要的异步接口。"""
    async def post(self, url):
        return s.post(url)

    async def get(self, url):
        return s.get(url)


async def main() -> None:
    settings = type("S", (), {"url": staticmethod(lambda p: BASE + p if p.startswith("/") else p)})()

    token = await fetch_sess_token(_Adapter(), settings)
    print("\n2) POST ?flag=sess ->", "有 token" if token else "无 token")
    if not token:
        raw = s.post(BASE + "/jsxsd/xk/LoginToXk?flag=sess")
        print("   raw:", raw.status_code, repr(raw.text[:200]))
        return
    scode, sxh = token
    print(f"   scode({len(scode)}): {scode[:60]}...")
    print(f"   sxh  ({len(sxh)}): {sxh[:60]}")

    plain = f"{USER}%%%{PWD}"
    encoded = weave_encoded(scode, sxh, plain)
    print(f"\n3) 明文 {len(plain)} 字 -> encoded {len(encoded)} 字")
    print(f"   encoded 前 80: {encoded[:80]}")

    img = s.get(BASE + "/jsxsd/verifycode.servlet").content
    code = ocr_captcha(img)
    open("data/diag_captcha.jpg", "wb").write(img)
    print(f"\n4) 验证码 OCR: {code!r}  (图片 {len(img)} bytes -> data/diag_captcha.jpg)")

    r = s.post(BASE + "/jsxsd/xk/LoginToXk", data={
        "encoded": encoded,
        "RANDOMCODE": code,
        "jzmmid": "1",
        "code": "",
    })
    body = r.content.decode("gb18030", errors="replace")
    print(f"\n5) POST LoginToXk -> {r.status_code}  len={len(r.content)}  cookies={jar_str(s)}")

    text = " ".join(body.split())
    print("   响应片段:", text[:700])

    for kw in ("验证码", "密码错误", "用户不存在", "锁定", "已登录", "main", "欢迎"):
        if kw in body:
            idx = body.find(kw)
            print(f"   [{kw}] ...{body[max(0,idx-80):idx+120]}...".replace("\n", " "))

    r2 = s.get(BASE + "/jsxsd/kbcx/kbxx_classroom")
    b2 = r2.content.decode("gb18030", errors="replace")
    logged_in = "LoginToXk" not in b2 and "encoded" not in b2
    print(f"\n6) GET kbxx_classroom -> {r2.status_code} len={len(b2)} 登录态={logged_in}")
    if not logged_in:
        print("   仍是登录页")


asyncio.run(main())
