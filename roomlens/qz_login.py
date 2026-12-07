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
    """强智前端 encodeInp 等价实现：标准 base64（部分部署仍用它）。"""
    return base64.b64encode(value.encode("utf-8")).decode("ascii")


def make_encoded(username: str, password: str) -> str:
    return encode_inp(username) + "%%%" + encode_inp(password)


def weave_encoded(scode: str, sxh: str, code: str, limit: int = 20) -> str:
    """复刻 onSubmint 的插噪算法。

    前端拿到 ``scode#sxh`` 后，把明文 ``学号%%%密码`` 的前 20 个字符逐个输出，
    每个字符后面插入 scode 开头的 ``sxh[i]`` 个字符，scode 同步前移；
    第 20 位之后原样追加。服务端按同样规则剥壳。
    """
    out: list[str] = []
    rest = scode
    i = 0
    while i < len(code):
        if i < limit:
            ch = sxh[i] if i < len(sxh) else ""
            n = int(ch) if ch.isdigit() else 0
            out.append(code[i])
            out.append(rest[:n])
            rest = rest[n:]
            i += 1
        else:
            out.append(code[i:])
            break
    return "".join(out)


async def fetch_sess_token(
    client: httpx.AsyncClient, settings: Settings
) -> tuple[str, str] | None:
    """POST ``?flag=sess`` 取插噪用的 scode / sxh。"""
    try:
        r = await client.post(settings.url("/jsxsd/xk/LoginToXk?flag=sess"))
    except httpx.HTTPError:
        return None
    token = (r.text or "").strip()
    if not token or token == "no" or "#" not in token:
        return None
    scode, _, sxh = token.partition("#")
    if not scode or not sxh:
        return None
    return scode, sxh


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


def cookies_to_dict(cookies: httpx.Cookies) -> dict[str, str]:
    """强智会按不同 path 下发多个 JSESSIONID，取 path 最长（最具体）的那个。"""
    best: dict[str, tuple[int, str]] = {}
    for c in cookies.jar:
        score = len(c.path or "/")
        cur = best.get(c.name)
        if cur is None or score >= cur[0]:
            best[c.name] = (score, c.value)
    return {name: value for name, (_, value) in best.items()}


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


# ---------------------------------------------------------------- 验证码 OCR

_ocr_engine = None
_ocr_broken = False


def _binarize_captcha(image: bytes, scale: int = 4, threshold: int = 150) -> bytes:
    """放大 4 倍 + 二值化。强智验证码 62×22，原图直接喂 OCR 会漏字。"""
    try:
        import io

        from PIL import Image  # noqa: PLC0415

        im = Image.open(io.BytesIO(image)).convert("L")
        im = im.resize((im.width * scale, im.height * scale), Image.LANCZOS)
        im = im.point(lambda p: 0 if p < threshold else 255)
        buf = io.BytesIO()
        im.save(buf, format="PNG")
        return buf.getvalue()
    except Exception:  # noqa: BLE001
        return image


def ocr_captcha(image: bytes) -> str:
    """用 ddddocr 识别验证码；不可用时返回空串，由调用方退化到人工输入。

    强智验证码固定 4 位，二值化 + 原图各识别一次，优先取长度 4 的结果。
    """
    global _ocr_engine, _ocr_broken
    if _ocr_broken:
        return ""
    if _ocr_engine is None:
        try:
            import ddddocr  # noqa: PLC0415

            _ocr_engine = ddddocr.DdddOcr(show_ad=False)
        except Exception:  # noqa: BLE001
            _ocr_broken = True
            return ""

    candidates: list[str] = []
    for variant in (_binarize_captcha(image), image):
        try:
            text = (_ocr_engine.classification(variant) or "").strip()
        except Exception:  # noqa: BLE001
            continue
        if len(text) == 4:
            return text
        if text:
            candidates.append(text)
    return max(candidates, key=len) if candidates else ""


def ocr_available() -> bool:
    try:
        import ddddocr  # noqa: F401, PLC0415

        return True
    except Exception:  # noqa: BLE001
        return False


async def login(
    settings: Settings,
    username: str,
    password: str,
    captcha: str | None = None,
    max_attempts: int = 4,
    use_ocr: bool = False,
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
            jar = cookies_to_dict(client.cookies)
            save_cookies(jar)
            return jar

        await client.get(settings.login_url)

        fixed = captcha or os.getenv("ROOMLENS_CAPTCHA", "")
        want_ocr = use_ocr or os.getenv("ROOMLENS_OCR", "").lower() in {"1", "true", "yes"}
        if want_ocr and not ocr_available():
            if verbose:
                print("[登录] 未装 ddddocr，退化到人工输入验证码。")
            want_ocr = False

        for attempt in range(1, max_attempts + 1):
            # 1) 取插噪串 —— 顺序放在验证码之前，避免被会话刷新冲掉
            token = await fetch_sess_token(client, settings)
            if token:
                scode, sxh = token
                encoded = weave_encoded(scode, sxh, f"{username}%%%{password}")
                if verbose and attempt == 1:
                    print(f"[登录] 插噪串就绪 scode={len(scode)}字 sxh={sxh[:20]} "
                          f"-> encoded {len(encoded)} 字")
            else:
                encoded = make_encoded(username, password)
                if verbose and attempt == 1:
                    print("[登录] 未取到插噪串，退回 base64 模式")

            # 2) 拿验证码
            code = fixed if attempt == 1 and fixed else ""
            if not code:
                image = await fetch_captcha(client, settings)
                if want_ocr:
                    code = await asyncio.to_thread(ocr_captcha, image)
                    if verbose and code:
                        print(f"[登录] 第 {attempt} 次 · OCR 识别：{code}")
                if not code:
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
                jar = cookies_to_dict(client.cookies)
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
