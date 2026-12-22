#!/usr/bin/env python3
"""环境自检：不联网、不改任何文件，只报告能不能跑。

用法：python3 检查环境.py
"""
from __future__ import annotations

import os
import platform
import shutil
import socket
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent
OK, BAD, OPT = "✓", "✗", "-"
rows: list[tuple[str, str, str]] = []


def find_bin(name: str, env_key: str) -> str | None:
    env = os.environ.get(env_key, "").strip()
    if env and Path(env).expanduser().exists():
        return str(Path(env).expanduser())
    for c in (f"/usr/local/bin/{name}", f"/opt/homebrew/bin/{name}", str(Path.home() / ".local" / "bin" / name)):
        if Path(c).exists():
            return c
    return shutil.which(name)


py_ok = sys.version_info >= (3, 9)
rows.append(("Python 3.9+", OK if py_ok else BAD, platform.python_version() + "（" + sys.executable + "）"))

ego = find_bin("ego-browser", "EGO_BROWSER_BIN")
rows.append(("Ego Lite 浏览器（采集必需）", OK if ego else BAD, ego or "未找到，采集功能不可用；安装后用 EGO_BROWSER_BIN 指定路径也可以"))

lark = find_bin("lark-cli", "LARK_CLI")
rows.append(("飞书 CLI（妙记拆解可选）", OK if lark else OPT, lark or "未安装，只影响妙记拆解"))

ffmpeg = find_bin("ffmpeg", "FFMPEG_BIN")
rows.append(("ffmpeg（音视频转码可选）", OK if ffmpeg else OPT, ffmpeg or "未安装，只影响本地上传 mp4/mov 进妙记"))

data_dir = BASE / "data"
try:
    data_dir.mkdir(parents=True, exist_ok=True)
    probe = data_dir / ".write_test"
    probe.write_text("ok", encoding="utf-8")
    probe.unlink()
    rows.append(("data 目录可写", OK, str(data_dir)))
    data_ok = True
except Exception as exc:  # noqa: BLE001
    rows.append(("data 目录可写", BAD, f"{exc}"))
    data_ok = False

port = int(os.environ.get("PORT", "8765"))
s = socket.socket()
try:
    s.bind(("127.0.0.1", port))
    free = True
except OSError:
    free = False
s.close()
rows.append((f"端口 {port}", OK if free else OPT, "可用" if free else "已占用，start.sh 会自动换端口"))

print("\nAI 自媒体宣传部 · 环境自检")
print("=" * 64)
for name, mark, detail in rows:
    print(f"{mark} {name:<26} {detail}")
print("=" * 64)
print("结论：" + ("可以启动（bash start.sh）" if py_ok and data_ok else "先解决标 ✗ 的项"))
if not ego:
    print("提示：采集四平台数据/爆款/评论都依赖 Ego Lite，请先安装并用它登录平台账号。")
sys.exit(0 if py_ok and data_ok else 1)
