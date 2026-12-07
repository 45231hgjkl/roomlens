"""抓一张验证码样本，确认图片尺寸与格式。运行：python probe/captcha_peek.py"""
import sys
from pathlib import Path

import requests

BASE = "https://inquiry.ecust.edu.cn"
OUT = Path(__file__).resolve().parent.parent / "data" / "captcha_sample.jpg"

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")

s = requests.Session()
s.headers.update({
    "User-Agent": UA,
    "Accept": "image/avif,image/webp,image/apng,image/*,*/*;q=0.8",
    "Referer": BASE + "/jsxsd/",
    "Accept-Language": "zh-CN,zh;q=0.9",
})
s.get(BASE + "/jsxsd/", timeout=20)

r = s.get(BASE + "/jsxsd/verifycode.servlet", timeout=20)
print("status:", r.status_code, "len:", len(r.content), "type:", r.headers.get("Content-Type"))
if r.status_code == 200 and r.content:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_bytes(r.content)
    data = r.content
    print("magic:", data[:4].hex())
    if data[:2] == b"\xff\xd8":
        print("format: JPEG")
    elif data[:8] == b"\x89PNG\r\n\x1a\n":
        print("format: PNG")
    try:
        from PIL import Image  # noqa: PLC0415
        import io

        im = Image.open(io.BytesIO(data))
        print("size:", im.size, "mode:", im.mode)
    except Exception as exc:  # noqa: BLE001
        print("PIL 不可用:", exc)
    print("saved:", OUT)
else:
    print("取图失败")
    sys.exit(1)
