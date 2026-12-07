"""配置：环境变量 > data/config.json > 默认值。"""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.getenv("ROOMLENS_DATA") or (ROOT / "data"))
DB_PATH = DATA_DIR / "roomlens.db"
COOKIE_PATH = DATA_DIR / "cookies.json"
CONFIG_PATH = DATA_DIR / "config.json"
CAPTCHA_PATH = DATA_DIR / "captcha.jpg"
LOG_DIR = DATA_DIR / "logs"


@dataclass
class Settings:
    # —— 教务系统 ——
    base_url: str = "https://inquiry.ecust.edu.cn"
    jsxsd: str = "/jsxsd"
    user_agent: str = (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    )
    timeout: float = 25.0
    retries: int = 3
    concurrency: int = 4            # 抓取并发（教室楼栋维度）
    request_interval: float = 0.8   # 每次请求之间的间隔（秒），别把教务打崩

    # —— 抓取范围 ——
    term: str = ""                  # 空 = 自动读取教务当前学期
    term_start: str = ""            # 第一周周一（YYYY-MM-DD），空 = 用内置校历表
    weeks: list[int] = field(default_factory=lambda: list(range(1, 21)))
    campuses: list[str] = field(default_factory=list)   # 空 = 全部
    buildings: list[str] = field(default_factory=list)  # 空 = 全部

    # —— 服务 ——
    host: str = "127.0.0.1"
    port: int = 8770

    def resolve(self) -> "Settings":
        """合并 data/config.json 与环境变量。"""
        merged = asdict(self)
        for key in merged:
            env_key = "ROOMLENS_" + key.upper()
            if env_key in os.environ and os.environ[env_key] != "":
                raw = os.environ[env_key]
                merged[key] = _coerce(merged[key], raw)

        if CONFIG_PATH.exists():
            try:
                disk = json.loads(CONFIG_PATH.read_text("utf-8"))
            except (OSError, json.JSONDecodeError):
                disk = {}
            for key, value in disk.items():
                if key in merged and value not in (None, ""):
                    merged[key] = value

        return Settings(**merged)

    def save(self) -> None:
        ensure_dirs()
        CONFIG_PATH.write_text(
            json.dumps(asdict(self), ensure_ascii=False, indent=2), "utf-8"
        )

    @property
    def login_url(self) -> str:
        return self.base_url.rstrip("/") + self.jsxsd.rstrip("/") + "/"

    def url(self, path: str) -> str:
        if path.startswith("http"):
            return path
        return self.base_url.rstrip("/") + "/" + path.lstrip("/")


def _coerce(template, raw: str):
    if isinstance(template, bool):
        return raw.strip().lower() in {"1", "true", "yes", "on"}
    if isinstance(template, int):
        return int(raw)
    if isinstance(template, float):
        return float(raw)
    if isinstance(template, list):
        return [x.strip() for x in raw.split(",") if x.strip()]
    return raw


def ensure_dirs() -> None:
    for d in (DATA_DIR, LOG_DIR):
        d.mkdir(parents=True, exist_ok=True)


def load_settings() -> Settings:
    ensure_dirs()
    return Settings().resolve()
