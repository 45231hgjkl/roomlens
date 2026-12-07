"""一键全量发布：抓取 -> 生成展示页 -> 提交推送。

每学期跑一次就行：
    python tools/publish.py                 # 抓全量并发布
    python tools/publish.py --no-crawl      # 只重新生成并发布（库里已有数据时）
    python tools/publish.py --weeks 1-20 --message "2026-2027-1 全量"

抓取需要 data/cookies.json 里的会话有效，否则先：
    .venv311/Scripts/python.exe -m roomlens login -u 学号 --ocr
"""

from __future__ import annotations

import argparse
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VENV_PY = ROOT / ".venv311" / "Scripts" / "python.exe"


def run(cmd: list[str], check: bool = True, capture: bool = False) -> subprocess.CompletedProcess:
    shown = " ".join(str(c) for c in cmd)
    print(f"[run] {shown}")
    proc = subprocess.run(
        [str(c) for c in cmd],
        cwd=ROOT,
        text=True,
        capture_output=capture,
    )
    if check and proc.returncode != 0:
        if capture:
            print(proc.stdout or "")
            print(proc.stderr or "")
        raise SystemExit(f"命令失败（{proc.returncode}）：{shown}")
    return proc


def git_push(retries: int = 4) -> None:
    """git push 偶尔会被 TLS 中断，重试几次。"""
    for attempt in range(1, retries + 1):
        proc = run(["git", "push"], check=False)
        if proc.returncode == 0:
            return
        if attempt < retries:
            wait = attempt * 5
            print(f"[push] 第 {attempt} 次失败，{wait}s 后重试…")
            time.sleep(wait)
    raise SystemExit("git push 多次失败，检查网络后重跑 `git push`")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="抓取全量并发布到 GitHub Pages")
    parser.add_argument("--no-crawl", action="store_true", help="跳过抓取，只用库里现有数据")
    parser.add_argument("--weeks", default="1-20", help="抓取周次范围，默认 1-20")
    parser.add_argument("--term", default="", help="学年学期，默认自动识别")
    parser.add_argument("--message", default="", help="提交信息")
    parser.add_argument("--no-push", action="store_true", help="只提交不推送")
    args = parser.parse_args(argv)

    # 1) 抓取
    if not args.no_crawl:
        if not (ROOT / "data" / "cookies.json").exists():
            print("没有会话文件 data/cookies.json，先登录：")
            print("  .venv311/Scripts/python.exe -m roomlens login -u 学号 --ocr")
            return 2
        py = VENV_PY if VENV_PY.exists() else Path(sys.executable)
        crawl_args = [py, "-m", "roomlens", "crawl", "--weeks", args.weeks]
        if args.term:
            crawl_args += ["--term", args.term]
        run(crawl_args)

    # 2) 生成展示页
    build_args = [sys.executable, "tools/build_docs.py"]
    if args.term:
        build_args += ["--term", args.term]
    run(build_args)

    # 3) 提交
    run(["git", "add", "docs", "tools"])
    staged = subprocess.run(
        ["git", "status", "--porcelain", "--", "docs", "tools"],
        cwd=ROOT, text=True, capture_output=True,
    ).stdout.strip()

    if not staged:
        print("[publish] 展示页没有变化，跳过提交")
    else:
        print("[publish] 变更文件：")
        for line in staged.splitlines():
            print("   " + line)
        message = args.message or time.strftime("chore: 更新展示数据 %Y-%m-%d")
        run([
            "git", "-c", "user.name=45231hgjkl",
            "-c", "user.email=45231hgjkl@users.noreply.github.com",
            "commit", "-q", "-m", message,
        ])

    # 4) 推送
    if args.no_push:
        print("[publish] 已提交，按要求不推送")
    else:
        git_push()

    print("\n[done] 展示页：https://45231hgjkl.github.io/roomlens/")
    print("[done] Pages 重新构建约 30-60 秒；页面若仍旧，Ctrl+F5 强制刷新一次。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
