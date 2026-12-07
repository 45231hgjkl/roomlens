"""OCR 调参：对比原图 / 放大 / 二值化 / beta 模型的识别形态。"""
from __future__ import annotations

import io

import ddddocr
import httpx
from PIL import Image

BASE = "https://inquiry.ecust.edu.cn"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")

ocr = ddddocr.DdddOcr(show_ad=False)
ocr_beta = ddddocr.DdddOcr(show_ad=False, beta=True)

s = httpx.Client(headers={
    "User-Agent": UA, "Accept": "image/*,*/*;q=0.8", "Referer": BASE + "/jsxsd/",
}, timeout=20, follow_redirects=True)
s.get(BASE + "/jsxsd/")


def upscale(data: bytes, scale: int = 4) -> bytes:
    im = Image.open(io.BytesIO(data)).convert("L")
    im = im.resize((im.width * scale, im.height * scale), Image.LANCZOS)
    buf = io.BytesIO()
    im.save(buf, format="PNG")
    return buf.getvalue()


def binarize(data: bytes, scale: int = 4, thr: int = 150) -> bytes:
    im = Image.open(io.BytesIO(data)).convert("L")
    im = im.resize((im.width * scale, im.height * scale), Image.LANCZOS)
    im = im.point(lambda p: 0 if p < thr else 255)
    buf = io.BytesIO()
    im.save(buf, format="PNG")
    return buf.getvalue()


def sharpen(data: bytes, scale: int = 4) -> bytes:
    im = Image.open(io.BytesIO(data)).convert("L")
    im = im.resize((im.width * scale, im.height * scale), Image.LANCZOS)
    im = im.filter(Image.Filter.SHARPEN) if hasattr(Image, "Filter") else im
    buf = io.BytesIO()
    im.save(buf, format="PNG")
    return buf.getvalue()


rows = []
for i in range(12):
    raw = s.get(BASE + "/jsxsd/verifycode.servlet").content
    rows.append({
        "raw": ocr.classification(raw),
        "up4": ocr.classification(upscale(raw)),
        "bin": ocr.classification(binarize(raw)),
        "beta": ocr_beta.classification(upscale(raw)),
    })
    open(f"data/tune_{i}.jpg", "wb").write(raw)

print(f"{'#':<3}{'raw':<10}{'up4':<10}{'bin':<10}{'beta':<10}")
for i, r in enumerate(rows):
    print(f"{i:<3}{r['raw']:<10}{r['up4']:<10}{r['bin']:<10}{r['beta']:<10}")

print("\n长度分布（期望 4）")
for key in ("raw", "up4", "bin", "beta"):
    lens = [len(r[key]) for r in rows]
    print(f"  {key:<5} 4位占比 {lens.count(4)}/{len(lens)}  分布 {sorted(set(lens))}")
