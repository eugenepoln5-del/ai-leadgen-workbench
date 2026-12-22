#!/usr/bin/env python3
"""Zero-dependency local HTTP + SSE backend for AI LeadGen Workbench.
Directly runs real Ego Lite collection/reply, Feishu Minutes deconstruction,
Jianying MCP task queuing, and scheduled daily reviews.
"""

from __future__ import annotations

import argparse
import json
import mimetypes
import queue
import sys
import threading
import time
import webbrowser
from datetime import datetime
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from scripts.ego_runner import (
    check_ego_status,
    collect_accounts,
    collect_comments,
    collect_competitor,
    collect_viral,
    send_replies,
)
from scripts.feishu_minutes import deconstruct_via_feishu, list_my_minutes
from scripts.jianying_bridge import enqueue_jianying_task, update_jianying_task
from scripts.review_engine import generate_daily_review
from scripts.store import BASE_DIR, ensure_data_dir, get_full_state, now_iso, read_json, write_json


def check_deps() -> dict[str, Any]:
    """环境依赖自检：只报告状态，不自动安装。"""
    import platform
    import shutil as _shutil

    return {
        "python": platform.python_version(),
        "ego_browser": bool(check_ego_status().get("installed")),
        "lark_cli": bool(_shutil.which("lark-cli") or __import__("os").environ.get("LARK_CLI")),
        "ffmpeg": bool(_shutil.which("ffmpeg") or (BASE_DIR / ".bin/ffmpeg").exists()),
    }

WEB_DIR = BASE_DIR / "web"
VERSION = "1.2.0"

# Live SSE event broker
_SSE_LOCK = threading.Lock()
_SSE_CLIENTS: list[queue.Queue[str]] = []
_RECENT_LOGS: list[dict[str, str]] = []
_RUNNING_TASKS: dict[str, dict[str, Any]] = {}
_LAST_SCHEDULE_RUN: dict[str, str] = {}


def broadcast_event(event_type: str, data: dict[str, Any]) -> None:
    payload = f"event: {event_type}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"
    with _SSE_LOCK:
        dead: list[queue.Queue[str]] = []
        for q in _SSE_CLIENTS:
            try:
                q.put_nowait(payload)
            except queue.Full:
                dead.append(q)
        for q in dead:
            _SSE_CLIENTS.remove(q)


def emit_log(level: str, message: str) -> None:
    entry = {"time": now_iso()[11:], "level": level, "message": message}
    with _SSE_LOCK:
        _RECENT_LOGS.append(entry)
        if len(_RECENT_LOGS) > 200:
            del _RECENT_LOGS[:-200]
    broadcast_event("log", entry)


def emit_state_changed(reason: str = "update") -> None:
    broadcast_event("state", {"reason": reason, "time": now_iso()})


def run_async_task(task_key: str, label: str, fn: Any) -> dict[str, Any]:
    with _SSE_LOCK:
        if task_key in _RUNNING_TASKS and _RUNNING_TASKS[task_key]["status"] == "running":
            return {"accepted": False, "message": f"任务「{label}」正在执行中，请稍候"}
        _RUNNING_TASKS[task_key] = {
            "key": task_key,
            "label": label,
            "status": "running",
            "started_at": now_iso(),
        }
    broadcast_event("task", _RUNNING_TASKS[task_key])

    def _worker() -> None:
        try:
            emit_log("info", f"▶ 开始执行：{label}")
            result = fn()
            if isinstance(result, list):
                with _SSE_LOCK:
                    _RUNNING_TASKS[task_key]["result_size"] = len(result)
            with _SSE_LOCK:
                _RUNNING_TASKS[task_key]["status"] = "done"
                _RUNNING_TASKS[task_key]["finished_at"] = now_iso()
            emit_log("success", f"✓ 执行完成：{label}")
        except Exception as exc:
            with _SSE_LOCK:
                _RUNNING_TASKS[task_key]["status"] = "error"
                _RUNNING_TASKS[task_key]["error"] = str(exc)
                _RUNNING_TASKS[task_key]["finished_at"] = now_iso()
            emit_log("error", f"✗ 执行失败（{label}）：{exc}")
        finally:
            broadcast_event("task", _RUNNING_TASKS[task_key])
            emit_state_changed(task_key)

    threading.Thread(target=_worker, daemon=True).start()
    return {"accepted": True, "task_key": task_key, "label": label}


def run_full_pipeline(body: dict[str, Any]) -> None:
    """Real end-to-end automated lead-generation pipeline."""
    settings = read_json("settings.json")
    sched = settings.get("pipeline_schedule", {})
    platforms = body.get("platforms") or sched.get("platforms") or ["douyin", "xiaohongshu", "kuaishou", "bilibili"]
    keywords = body.get("keywords") or sched.get("keywords") or []
    steps = body.get("steps") or [
        "accounts",
        "viral",
        "comments_mine",
        "auto_reply",
        "jianying",
        "review",
    ]

    if "accounts" in steps:
        collect_accounts(platforms, emit_log)

    if "viral" in steps and keywords:
        for kw in keywords[:3]:
            collect_viral(kw, platforms[:2], int(body.get("min_likes") or 0), 10, emit_log)
    elif "viral" in steps:
        emit_log("warn", "流水线跳过「同行爆款采集」：未配置关键词")

    if "comments_mine" in steps:
        for p in platforms[:2]:
            collect_comments("mine", p, "", 20, emit_log)

    if "auto_reply" in steps:
        comments = read_json("comments.json")
        pending_high = [
            c["id"]
            for c in comments
            if c.get("intent") == "high_intent" and c.get("reply_status") == "pending" and c.get("reply_draft")
        ]
        if pending_high:
            send_replies(pending_high[:5], emit_log)
        else:
            emit_log("info", "当前无待回复的高意向询盘评论")

    if "jianying" in steps:
        scripts = read_json("scripts.json")
        queue_items = read_json("jianying_queue.json")
        queued_script_ids = {q.get("script_id") for q in queue_items}
        for scr in scripts[:1]:
            if scr["id"] not in queued_script_ids:
                enqueue_jianying_task(
                    title=f"宣传成片 - {scr['title'][:24]}",
                    user_request=(
                        f"请帮我按以下爆款口播脚本制作一条竖屏 9:16 短视频，去除多余气口，添加高转化动效字幕与节奏卡点：\n\n"
                        f"{scr['rewritten_script']}"
                    ),
                    kind="editor",
                    script_id=scr["id"],
                    creative_suggestions=f"前3秒大字突出钩子：{scr.get('hook_3s', '')[:40]}",
                    log=emit_log,
                )

    if "review" in steps:
        rev = generate_daily_review()
        emit_log("success", f"每日自动复盘已生成（{rev['date']}）")


def _scheduler_loop() -> None:
    """Real background cron loop for scheduled daily collection & daily review."""
    while True:
        try:
            settings = read_json("settings.json")
            sched = settings.get("pipeline_schedule") or {}
            if sched.get("enabled"):
                now_dt = datetime.now()
                today = now_dt.strftime("%Y-%m-%d")
                hhmm = now_dt.strftime("%H:%M")

                collect_time = (sched.get("daily_collect_time") or "").strip()
                if collect_time and hhmm == collect_time and _LAST_SCHEDULE_RUN.get("collect") != today:
                    _LAST_SCHEDULE_RUN["collect"] = today
                    run_async_task("scheduled_pipeline", "定时全自动内容流水线", lambda: run_full_pipeline({}))

                review_time = (sched.get("daily_review_time") or "").strip()
                if review_time and hhmm == review_time and _LAST_SCHEDULE_RUN.get("review") != today:
                    _LAST_SCHEDULE_RUN["review"] = today
                    run_async_task(
                        "scheduled_review",
                        "定时每日自动复盘",
                        lambda: (collect_accounts(sched.get("platforms") or [], emit_log), generate_daily_review()),
                    )
        except Exception:
            pass
        time.sleep(30)


class WorkbenchHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        return

    def _send_json(self, payload: Any, status: int = 200) -> None:
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(raw)

    def _read_body(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0:
            return {}
        raw = self.rfile.read(length).decode("utf-8")
        try:
            return json.loads(raw) if raw.strip() else {}
        except json.JSONDecodeError:
            return {}

    def do_OPTIONS(self) -> None:
        self.send_response(HTTPStatus.NO_CONTENT)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path

        if path == "/api/health":
            self._send_json(
                {
                    "ok": True,
                    "version": VERSION,
                    "ego": check_ego_status(),
                    "deps": check_deps(),
                    "time": now_iso(),
                }
            )
            return

        if path == "/api/state":
            state = get_full_state()
            state["ego"] = check_ego_status()
            state["running_tasks"] = list(_RUNNING_TASKS.values())
            state["recent_logs"] = _RECENT_LOGS[-60:]
            self._send_json(state)
            return

        if path == "/api/feishu/minutes":
            qs = parse_qs(parsed.query)
            try:
                limit = int((qs.get("limit") or ["20"])[0])
            except ValueError:
                limit = 20
            try:
                self._send_json({"items": list_my_minutes(limit)})
            except Exception as exc:
                self._send_json({"error": str(exc)}, status=502)
            return

        if path == "/api/jianying/queue":
            qs = parse_qs(parsed.query)
            status_filter = (qs.get("status") or [""])[0]
            items = read_json("jianying_queue.json")
            if status_filter:
                items = [i for i in items if i.get("status") == status_filter]
            self._send_json({"items": items})
            return

        if path == "/api/events":
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "keep-alive")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()

            client_q: queue.Queue[str] = queue.Queue(maxsize=100)
            with _SSE_LOCK:
                _SSE_CLIENTS.append(client_q)
            try:
                self.wfile.write(b": connected\n\n")
                self.wfile.flush()
                while True:
                    try:
                        msg = client_q.get(timeout=20)
                        self.wfile.write(msg.encode("utf-8"))
                        self.wfile.flush()
                    except queue.Empty:
                        self.wfile.write(b": keepalive\n\n")
                        self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError, OSError):
                pass
            finally:
                with _SSE_LOCK:
                    if client_q in _SSE_CLIENTS:
                        _SSE_CLIENTS.remove(client_q)
            return

        # Serve static frontend files
        rel = "index.html" if path in ("/", "") else path.lstrip("/")
        file_path = (WEB_DIR / rel).resolve()
        if not str(file_path).startswith(str(WEB_DIR.resolve())) or not file_path.is_file():
            self._send_json({"error": "Not Found"}, status=404)
            return

        content = file_path.read_bytes()
        mime, _ = mimetypes.guess_type(str(file_path))
        self.send_response(200)
        self.send_header("Content-Type", (mime or "application/octet-stream") + "; charset=utf-8")
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(content)

    def log_message(self, fmt: str, *args: Any) -> None:
        sys.stderr.write(f"[{now_iso()}] {self.address_string()} {fmt % args}\n")

    def do_POST(self) -> None:
        path = urlparse(self.path).path
        body = self._read_body()

        try:
            if path == "/api/collect/accounts":
                platforms = body.get("platforms") or ["douyin", "xiaohongshu", "kuaishou", "bilibili"]
                resp = run_async_task(
                    "collect_accounts",
                    "Ego Lite 采集四平台账号数据",
                    lambda: collect_accounts(platforms, emit_log),
                )
                self._send_json(resp)
                return

            if path == "/api/collect/viral":
                keyword = str(body.get("keyword") or "").strip()
                if not keyword:
                    self._send_json({"error": "请输入爆款关键词"}, status=400)
                    return
                platforms = body.get("platforms") or ["douyin"]
                min_likes = int(body.get("min_likes") or 0)
                limit = int(body.get("limit") or 15)
                resp = run_async_task(
                    "collect_viral",
                    f"Ego Lite 采集爆款「{keyword}」",
                    lambda: collect_viral(keyword, platforms, min_likes, limit, emit_log),
                )
                self._send_json(resp)
                return

            if path == "/api/collect/competitor":
                platform = str(body.get("platform") or "douyin")
                target = str(body.get("target") or "").strip()
                if not target:
                    self._send_json({"error": "请输入对标博主主页链接或昵称"}, status=400)
                    return
                resp = run_async_task(
                    "collect_competitor",
                    f"Ego Lite 采集对标博主「{target[:24]}」",
                    lambda: collect_competitor(platform, target, emit_log),
                )
                self._send_json(resp)
                return

            if path == "/api/feishu/minutes":
                try:
                    items = list_my_minutes(int(body.get("limit") or 20))
                    self._send_json({"items": items})
                except Exception as exc:
                    self._send_json({"error": str(exc)}, status=502)
                return

            if path == "/api/feishu/deconstruct":
                resp = run_async_task(
                    "feishu_deconstruct",
                    "飞书妙记提取与爆款脚本拆解",
                    lambda: deconstruct_via_feishu(
                        title=str(body.get("title") or ""),
                        feishu_url=str(body.get("feishu_url") or ""),
                        media_path=str(body.get("media_path") or ""),
                        raw_transcript=str(body.get("raw_transcript") or ""),
                        source_url=str(body.get("source_url") or ""),
                        platform=str(body.get("platform") or ""),
                        persona=str(body.get("persona") or ""),
                        log=emit_log,
                        minute_token=str(body.get("minute_token") or ""),
                    ),
                )
                self._send_json(resp)
                return

            if path == "/api/collect/comments":
                mode = str(body.get("mode") or "video")
                platform = str(body.get("platform") or "douyin")
                video_url = str(body.get("video_url") or "")
                max_count = int(body.get("max_count") or 30)
                resp = run_async_task(
                    "collect_comments",
                    "Ego Lite 采集真实评论线索" + ("（指定视频）" if mode == "video" else "（自己账号）"),
                    lambda: collect_comments(mode, platform, video_url, max_count, emit_log),
                )
                self._send_json(resp)
                return

            if path == "/api/comments/update":
                cid = str(body.get("id") or "")
                comments = read_json("comments.json")
                updated = None
                for c in comments:
                    if c.get("id") == cid:
                        if "reply_draft" in body:
                            c["reply_draft"] = str(body["reply_draft"])
                        if "reply_status" in body:
                            c["reply_status"] = str(body["reply_status"])
                        updated = c
                        break
                if not updated:
                    self._send_json({"error": "评论不存在"}, status=404)
                    return
                write_json("comments.json", comments)
                emit_state_changed("comments_update")
                self._send_json({"ok": True, "comment": updated})
                return

            if path == "/api/reply/send":
                ids = body.get("comment_ids") or []
                if not ids:
                    self._send_json({"error": "请先勾选要自动回复的评论"}, status=400)
                    return
                resp = run_async_task(
                    "send_replies",
                    f"Ego Lite 防风控自动回复（{len(ids)} 条）",
                    lambda: send_replies(ids, emit_log),
                )
                self._send_json(resp)
                return

            if path == "/api/review/generate":
                review = generate_daily_review()
                emit_log("success", f"已基于真实数据生成每日复盘（{review['date']}）")
                emit_state_changed("review_generate")
                self._send_json({"ok": True, "review": review})
                return

            if path == "/api/jianying/enqueue":
                item = enqueue_jianying_task(
                    title=str(body.get("title") or "自动剪辑任务"),
                    user_request=str(body.get("user_request") or ""),
                    kind=str(body.get("kind") or "editor"),
                    script_id=str(body.get("script_id") or ""),
                    attachments_raw=body.get("attachments"),
                    creative_suggestions=str(body.get("creative_suggestions") or ""),
                    log=emit_log,
                )
                emit_state_changed("jianying_enqueue")
                self._send_json({"ok": True, "item": item})
                return

            if path == "/api/jianying/update":
                item_id = str(body.get("id") or "")
                item = update_jianying_task(item_id, body, log=emit_log)
                emit_state_changed("jianying_update")
                self._send_json({"ok": True, "item": item})
                return

            if path == "/api/pipeline/run":
                resp = run_async_task(
                    "full_pipeline",
                    "全自动内容闭环流水线",
                    lambda: run_full_pipeline(body),
                )
                self._send_json(resp)
                return

            if path == "/api/settings/save":
                current = read_json("settings.json")
                for k, v in body.items():
                    if k == "llm_api_key" and (v is None or v == "" or "..." in str(v)):
                        continue
                    current[k] = v
                write_json("settings.json", current)
                emit_log("success", "系统设置与自动化调度规则已保存")
                emit_state_changed("settings")
                self._send_json({"ok": True})
                return

            if path == "/api/data/delete":
                target = str(body.get("target") or "")
                item_id = str(body.get("id") or "")
                file_map = {
                    "viral": "viral_videos.json",
                    "competitor": "competitors.json",
                    "script": "scripts.json",
                    "comment": "comments.json",
                    "jianying": "jianying_queue.json",
                }
                fname = file_map.get(target)
                if not fname:
                    self._send_json({"error": "不支持的删除目标"}, status=400)
                    return
                rows = read_json(fname)
                rows = [r for r in rows if r.get("id") != item_id]
                write_json(fname, rows)
                emit_state_changed("delete")
                self._send_json({"ok": True})
                return

            self._send_json({"error": "Unknown endpoint"}, status=404)
        except Exception as exc:
            self._send_json({"error": str(exc)}, status=400)


def main() -> None:
    parser = argparse.ArgumentParser(description="AI 自媒体宣传部本地引擎")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--open", action="store_true", help="启动后自动打开浏览器")
    args = parser.parse_args()

    ensure_data_dir()
    threading.Thread(target=_scheduler_loop, daemon=True).start()

    server = ThreadingHTTPServer((args.host, args.port), WorkbenchHandler)
    url = f"http://{args.host}:{args.port}"
    print(f"[AI LeadGen Workbench] 服务已启动: {url}", flush=True)
    print(f"[AI LeadGen Workbench] Ego Lite 状态: {check_ego_status()['message']}", flush=True)

    if args.open:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n[AI LeadGen Workbench] 正在停止服务...")
        server.shutdown()


if __name__ == "__main__":
    main()
