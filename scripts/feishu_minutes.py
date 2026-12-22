"""飞书妙记（Feishu Minutes）打通：走 lark-cli 官方接口，不依赖浏览器登录态。

能力：
1. 列出当前用户名下的妙记（用于一键挑选）
2. 按妙记链接 / token 读取逐字稿
3. 本地音视频 → 云空间 → 妙记转写 → 轮询拿到逐字稿
4. 逐字稿 → 爆款结构拆解与脚本改写（复用 review_engine.deconstruct_transcript）
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any, Callable

from .review_engine import deconstruct_transcript
from .store import read_json, write_json

LogFn = Callable[[str, str], None]

_CLI_CANDIDATES = (
    os.environ.get("LARK_CLI", "").strip(),
    "/usr/local/bin/lark-cli",
    "/opt/homebrew/bin/lark-cli",
    str(Path.home() / ".local/bin/lark-cli"),
)


def _cli() -> str:
    for cand in _CLI_CANDIDATES:
        if cand and Path(cand).expanduser().exists():
            return str(Path(cand).expanduser())
    found = shutil.which("lark-cli")
    if found:
        return found
    raise RuntimeError(
        "未检测到飞书 CLI（lark-cli）：妙记相关功能需要它。"
        "安装后重试，或用环境变量 LARK_CLI 指定可执行文件路径；不装不影响采集与看板功能。"
    )


def _run(args: list[str], timeout: int = 180) -> dict[str, Any]:
    cmd = [_cli()] + args
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise RuntimeError(f"lark-cli 调用超时：{' '.join(args[:2])}")
    raw = (proc.stdout or "").strip()
    start = raw.find("{")
    if start < 0:
        raise RuntimeError((proc.stderr or raw or "lark-cli 无输出")[:300])
    try:
        data = json.loads(raw[start:])
    except json.JSONDecodeError:
        raise RuntimeError(f"lark-cli 返回非 JSON：{raw[:200]}")
    if not data.get("ok"):
        err = data.get("error") or {}
        raise RuntimeError(err.get("message") or proc.stderr[:300] or "lark-cli 调用失败")
    return data.get("data") or {}


# --------------------------------------------------------------------------- 妙记列表


def list_my_minutes(limit: int = 20) -> list[dict[str, Any]]:
    """列出当前用户名下的妙记（平台按开始时间倒序返回）。"""
    import datetime

    start = (datetime.date.today() - datetime.timedelta(days=180)).isoformat()
    data = _run(
        [
            "minutes",
            "+search",
            "--owner-ids",
            "me",
            "--start",
            start,
            "--page-size",
            str(max(1, min(30, limit))),
        ]
    )
    out: list[dict[str, Any]] = []
    for item in data.get("items") or []:
        token = item.get("token") or ""
        meta = item.get("meta_data") or {}
        desc = (meta.get("description") or item.get("display_info") or "").replace("\n", " · ")
        title = (item.get("display_info") or "").split("\n")[0].strip() or "未命名妙记"
        out.append(
            {
                "token": token,
                "title": title,
                "url": meta.get("app_link") or f"https://meetings.feishu.cn/minutes/{token}",
                "description": desc,
            }
        )
    return out


def minute_token_from_input(value: str) -> str:
    """从妙记链接或裸 token 中解析 minute_token。"""
    s = (value or "").strip()
    if not s:
        return ""
    m = re.search(r"/minutes/([A-Za-z0-9]+)", s)
    if m:
        return m.group(1)
    if re.fullmatch(r"[A-Za-z0-9]{16,}", s):
        return s
    return ""


# --------------------------------------------------------------------------- 读逐字稿

_TS_LINE = re.compile(r"^\d{4}-\d{2}-\d{2}.*\|\s*\d+s\s*$")
_SPEAKER = re.compile(r"^Speaker\s*\d+\s*\d{2}:\d{2}:\d{2}(?:\.\d+)?\s*")


def _clean_transcript(raw: str) -> str:
    """去掉导出文件里的时间头、关键词块与说话人时间戳，还原连续口语文本。"""
    body: list[str] = []
    in_keywords = False
    for ln in (raw or "").splitlines():
        s = ln.strip()
        if not s:
            continue
        if _TS_LINE.match(s):
            continue
        if s == "Keywords:":
            in_keywords = True
            continue
        if in_keywords:
            in_keywords = False
            continue
        s = _SPEAKER.sub("", s).strip()
        if s:
            body.append(s)
    return "".join(body).strip()


def read_minute_transcript(token: str, log: LogFn | None = None) -> tuple[str, str]:
    """按 minute_token 读取妙记逐字稿，返回 (标题, 清洗后的正文)。"""
    tk = minute_token_from_input(token)
    if not tk:
        raise ValueError("妙记 token 无效")
    tmp = tempfile.mkdtemp(prefix="minutes_", dir="/tmp")
    data = _run(["minutes", "+detail", "--minute-tokens", tk, "--transcript", "--output-dir", tmp], timeout=180)
    minutes = data.get("minutes") or []
    if not minutes:
        raise RuntimeError("未查询到该妙记，请确认链接有效且有查看权限")
    title = (minutes[0].get("title") or "").strip()
    path = (minutes[0].get("artifacts") or {}).get("transcript_file") or ""
    text = ""
    if path and Path(path).exists():
        text = _clean_transcript(Path(path).read_text(encoding="utf-8", errors="ignore"))
    if log:
        state = f"{len(text)} 字" if text else "尚无可读文本（可能仍在转写）"
        log("info", f"妙记「{title or tk}」逐字稿：{state}")
    return title, text


# --------------------------------------------------------------------------- 上传转写


def upload_media_to_minutes(
    media_path: str,
    log: LogFn,
    poll_timeout: int = 600,
    poll_interval: int = 15,
) -> tuple[str, str, str]:
    """本地音视频 → 云空间 → 妙记 → 轮询转写，返回 (minute_token, 标题, 逐字稿)。"""
    p = Path((media_path or "").strip()).expanduser()
    if not p.is_absolute() or not p.exists():
        raise ValueError(f"本地音视频文件不存在或不是绝对路径：{media_path}")
    log("info", f"上传本地文件到飞书云空间：{p.name}（{p.stat().st_size / 1024 / 1024:.1f} MB）")

    up = _run(["drive", "+upload", "--file", str(p), "--name", p.name], timeout=600)
    file_token = up.get("file_token") or ""
    if not file_token:
        raise RuntimeError("上传云空间未返回 file_token")

    log("info", "提交飞书妙记转写任务…")
    created = _run(["minutes", "+upload", "--file-token", file_token], timeout=300)
    token = created.get("minute_token") or ""
    if not token:
        raise RuntimeError("妙记转写任务创建失败：未返回 minute_token")
    log("success", f"妙记已创建：{created.get('minute_url') or token}，等待转写…")

    deadline = time.time() + poll_timeout
    started = time.time()
    title = p.stem
    while time.time() < deadline:
        time.sleep(poll_interval)
        try:
            t, text = read_minute_transcript(token)
        except Exception as exc:  # 转写未完成时接口可能短暂报错
            log("warn", f"读取转写结果失败，稍后重试：{exc}")
            continue
        title = t or title
        if text and len(text) >= 15:
            log("success", f"妙记转写完成（{len(text)} 字）")
            return token, title, text
        log("info", f"转写进行中…（已等待 {int(time.time() - started)}s）")
    raise RuntimeError(f"妙记转写超时（{poll_timeout}s）：{created.get('minute_url') or token}")


# --------------------------------------------------------------------------- 拆解


def deconstruct_via_feishu(
    title: str,
    feishu_url: str,
    media_path: str,
    raw_transcript: str,
    source_url: str,
    platform: str,
    persona: str,
    log: LogFn,
    minute_token: str = "",
) -> dict[str, Any]:
    """飞书妙记 → 逐字稿 → 爆款结构拆解 + 仿写脚本。"""
    transcript = (raw_transcript or "").strip()
    final_title = (title or "").strip()
    token = minute_token_from_input(minute_token) or minute_token_from_input(feishu_url)
    minute_ref = ""

    if not transcript and token:
        log("info", f"通过飞书妙记接口读取逐字稿（token {token}）")
        extracted_title, transcript = read_minute_transcript(token, log)
        if not final_title:
            final_title = extracted_title
        minute_ref = f"https://meetings.feishu.cn/minutes/{token}"
        if not transcript:
            raise RuntimeError("该妙记还没有可用逐字稿（可能仍在转写，或录音过短没有语音）")

    if not transcript and (media_path or "").strip():
        token, uploaded_title, transcript = upload_media_to_minutes(media_path, log)
        if not final_title:
            final_title = uploaded_title
        minute_ref = f"https://meetings.feishu.cn/minutes/{token}"

    if not transcript:
        raise ValueError("请选择一条妙记、粘贴妙记链接、指定本地音视频，或直接粘贴逐字稿")

    log("info", f"正在拆解「{final_title or '未命名内容'}」：黄金前 3 秒 / 痛点 / 干货结构 / CTA …")
    record = deconstruct_transcript(
        title=final_title or "飞书妙记拆解脚本",
        transcript=transcript,
        source_url=minute_ref or feishu_url or source_url,
        platform=platform or "feishu_minutes",
        persona=persona,
    )
    record["minute_token"] = token
    record["minute_url"] = minute_ref
    record["transcript_chars"] = len(transcript)

    scripts = read_json("scripts.json")
    scripts.insert(0, record)
    write_json("scripts.json", scripts[:100])
    log("success", f"拆解完成：{record.get('title')}（引擎 {record.get('engine')}），已进入脚本库")
    return record
