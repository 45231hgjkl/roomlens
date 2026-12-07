"""强智教务系统登录：验证码、encoded 构造、cookie 持久化。

登录协议（强智 jsxsd）：
    GET  /jsxsd/                         -> 建立 JSESSIONID
    GET  /jsxsd/verifycode.servlet       -> 验证码图片
    POST /jsxsd/xk/LoginToXk             -> encoded=<b64(user)>%%%<b64>(pass)&RANDOMCODE=...
    成功判定：/jsxsd/kbcx/kbxx_classroom 不再返回登录表单
"""

from __future__ import annotations

import asyncio
import base64
import json
import os
import re
from dataclasses import dataclass

import httpx

from .config import CAPTCHA_PATH, COOKIE_PATH, Settings, ensure_dirs
from .parser import looks_logged_out


class LoginError(RuntimeError):
    pass


def encode_inp(value: str) -> str:
    """强智前端 encodeInp 等价实现：标准 base64。"""
    return base64.b64encode(value.encode("utf-8")).decode("ascii")


def make_encoded(username: str, password: str) -> str:
    return encode_inp(username) + "%%%" + encode_inp(password)


@dataclass
class Credentials:
    username: str
    password: str


def load_saved_cookies() -> dict[str, str]:
    if not COOKIE_PATH.exists():
        return {}
    try:
        data = json.loads(COOKIE_PATH.read_text("utf-8"))
        return {k: v for k, v in data.items() if isinstance(v, str)}
    except (OSError, json.JSONDecodeError):
        return {}


def save_cookies(cookies: dict[str, str]) -> None:
    ensure_dirs()
    COOKIE_PATH.write_text(json.dumps(cookies, ensure_ascii=False, indent=2), "utf-8")


def parse_cookie_header(raw: str) -> dict[str, str]:
    """把浏览器复制的 ``a=1; b=2`` 或 curl 头转成 httpx cookies。"""
    jar: dict[str, str] = {}
    for part in re.split(r"[;\n]", raw or ""):
        part = part.strip()
        if not part or "=" not in part:
            continue
        name, _, value = part.partition("=")
        name, value = name.strip(), value.strip().strip('"')
        if name.lower() in {"path", "domain", "expires", "max-age", "secure", "httponly", "samesite"}:
            continue
        jar[name] = value
    return jar


def build_client(settings: Settings, cookies: dict[str, str] | None = None) -> httpx.AsyncClient:
    headers = {
        "User-Agent": settings.user_agent,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        "Referer": settings.login_url,
    }
    return httpx.AsyncClient(
        headers=headers,
        timeout=settings.timeout,
        follow_redirects=True,
        cookies=cookies or {},
        verify=True,
    )


async def is_authenticated(client: httpx.AsyncClient, settings: Settings) -> bool:
    try:
        r = await client.get(settings.url("/jsxsd/kbcx/kbxx_classroom"))
    except httpx.HTTPError:
        return False
    return r.status_code == 200 and not looks_logged_out(r.text)


async def fetch_captcha(client: httpx.AsyncClient, settings: Settings) -> bytes:
    r = await client.get(settings.url("/jsxsd/verifycode.servlet"))
    r.raise_for_status()
    ensure_dirs()
    CAPTCHA_PATH.write_bytes(r.content)
    return r.content


async def _prompt_captcha() -> str:
    print(f"[验证码] 图片已保存：{CAPTCHA_PATH}")
    print("         打开图片，输入 4 位字符后回车（直接回车则重新抓取）。")
    return await asyncio.to_thread(input, "RANDOMCODE> ")


async def login(
    settings: Settings,
    username: str,
    password: str,
    captcha: str | None = None,
    max_attempts: int = 4,
    verbose: bool = True,
) -> dict[str, str]:
    """登录并返回 cookie。失败抛 LoginError。"""
    if not username or not password:
        raise LoginError("缺少用户名或密码")

    cookies = load_saved_cookies()
    async with build_client(settings, cookies) as client:
        if await is_authenticated(client, settings):
            if verbose:
                print("[登录] 复用已保存的会话，无需重新登录。")
            save_cookies({k: v for k, v in client.cookies.items()})
            return dict(client.cookies)

        await client.get(settings.login_url)
        # 强智前端会先要一次 sess 校验，失败也不致命
        try:
            await client.post(settings.url("/jsxsd/xk/LoginToXk?flag=sess"))
        except httpx.HTTPError:
            pass

        encoded = make_encoded(username, password)
        fixed = captcha or os.getenv("ROOMLENS_CAPTCHA", "")

        for attempt in range(1, max_attempts + 1):
            code = fixed if attempt == 1 and fixed else ""
            if not code:
                await fetch_captcha(client, settings)
                code = (await _prompt_captcha()).strip()
                if not code:
                    continue

            data = {
                "encoded": encoded,
                "RANDOMCODE": code,
                "jzmmid": "1",
                "code": "",
            }
            r = await client.post(settings.url("/jsxsd/xk/LoginToXk"), data=data)
            body = r.text or ""

            if await is_authenticated(client, settings):
                jar = {k: v for k, v in client.cookies.items()}
                save_cookies(jar)
                if verbose:
                    print(f"[登录] 成功（第 {attempt} 次尝试）。会话已保存到 {COOKIE_PATH}")
                return jar

            hint = ""
            if "验证码" in body and ("错误" in body or "不正确" in body):
                hint = "验证码错误"
            elif "密码" in body and ("错误" in body or "不正确" in body):
                hint = "用户名或密码错误"
            if verbose:
                print(f"[登录] 第 {attempt} 次失败：{hint or '未能确认登录状态'}")
            if hint.startswith("用户名"):
                raise LoginError("用户名或密码错误")
            if hint:
                await asyncio.sleep(0.5)

        raise LoginError(f"登录失败：{max_attempts} 次尝试均未通过")


async def verify_cookie(settings: Settings, cookies: dict[str, str]) -> bool:
    async with build_client(settings, cookies) as client:
        return await is_authenticated(client, settings)
