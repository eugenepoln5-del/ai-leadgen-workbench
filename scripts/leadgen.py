#!/usr/bin/env python3
"""AI 自媒体宣传部 · 命令行入口（给 Agent 和脚本用，页面仍走 server.py）

常用命令：
  python3 scripts/leadgen.py start                       # 起服务并打印地址
  python3 scripts/leadgen.py url                         # 只打印当前地址
  python3 scripts/leadgen.py status                      # 四平台数据摘要
  python3 scripts/leadgen.py collect accounts            # 采集四平台账号数据
  python3 scripts/leadgen.py collect viral --keyword AI数字人 --platforms douyin,xiaohongshu --limit 20
  python3 scripts/leadgen.py collect competitor --platform douyin --target <主页链接或昵称>
  python3 scripts/leadgen.py collect comments --mode video --platform douyin --video-url <视频链接>
  python3 scripts/leadgen.py review                      # 生成每日复盘
  python3 scripts/leadgen.py minutes --url <飞书妙记链接>
  python3 scripts/leadgen.py export viral --out viral.csv
  python3 scripts/leadgen.py pipeline                    # 跑一遍完整流水线
  python3 scripts/leadgen.py stop                        # 停止后台服务

约定：
- 服务默认 127.0.0.1:8765，被占用时自动往后找空端口，并把端口写进 .run/port。
- 采集类命令是异步任务，本脚本会跟到任务结束并打印执行日志。
- 数据目录默认 ./data，可用环境变量 LEADGEN_DATA_DIR 指向别处。
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_PORT = int(os.environ.get("LEADGEN_PORT") or 8765)


# ---------------------------------------------------------------- 基础设施

def _run_dir() -> Path:
    custom = os.environ.get("LEADGEN_RUN_DIR")
    if custom:
        path = Path(custom).expanduser()
    else:
        path = ROOT / ".run"
    try:
        path.mkdir(parents=True, exist_ok=True)
        return path
    except OSError:
        fallback = Path(os.environ.get("TMPDIR", "/tmp")) / "ai-media-dept"
        fallback.mkdir(parents=True, exist_ok=True)
        return fallback


def _port_file() -> Path:
    return _run_dir() / "port"


def _pid_file() -> Path:
    return _run_dir() / "pid"


def _read_port() -> int:
    try:
        return int(_port_file().read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        return DEFAULT_PORT


def base_url() -> str:
    return f"http://127.0.0.1:{_read_port()}"


def _http(method: str, path: str, payload: dict | None = None, timeout: float = 120.0):
    url = base_url() + path
    data = None
    headers = {}
    if payload is not None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read().decode("utf-8")
    return json.loads(raw) if raw.strip() else {}


def _port_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind(("127.0.0.1", port))
            return True
        except OSError:
            return False


def health(timeout: float = 2.0) -> dict | None:
    try:
        return _http("GET", "/api/health", timeout=timeout)
    except (urllib.error.URLError, urllib.error.HTTPError, OSError, json.JSONDecodeError):
        return None


def ensure_server(open_page: bool = False, quiet: bool = False) -> str:
    """服务没起就拉起来，返回可访问地址。"""
    if health():
        return base_url()

    port = _read_port()
    if not _port_free(port):
        port = next((p for p in range(DEFAULT_PORT, DEFAULT_PORT + 40) if _port_free(p)), 0)
        if port == 0:
            raise SystemExit("✗ 8765~8804 端口都被占用，请用 LEADGEN_PORT 指定端口")

    _port_file().write_text(str(port), encoding="utf-8")
    cmd = [sys.executable, str(ROOT / "server.py"), "--port", str(port)]
    if open_page:
        cmd.append("--open")
    log_path = _run_dir() / "server.log"
    with open(log_path, "a", encoding="utf-8") as log:
        proc = subprocess.Popen(cmd, cwd=str(ROOT), stdout=log, stderr=log, start_new_session=True)
    _pid_file().write_text(str(proc.pid), encoding="utf-8")

    for _ in range(60):
        if health(timeout=1.0):
            if not quiet:
                print(f"✓ 服务已启动：{base_url()}")
                print(f"  页面：{base_url()}/   日志：{log_path}")
            return base_url()
        if proc.poll() is not None:
            raise SystemExit(f"✗ 服务启动失败，看日志：{log_path}")
        time.sleep(0.5)
    raise SystemExit(f"✗ 服务 30 秒内没有就绪，看日志：{log_path}")


def _logs_snapshot() -> set[tuple[str, str]]:
    try:
        state = _http("GET", "/api/state", timeout=10)
    except Exception:
        return set()
    return {(e.get("time", ""), e.get("message", "")) for e in state.get("recent_logs") or []}


def wait_task(task_key: str, seen: set[tuple[str, str]], timeout: float = 600.0) -> int:
    """跟到任务结束，边跟边打印新日志。返回进程退出码。"""
    deadline = time.time() + timeout
    last_status = "running"
    while time.time() < deadline:
        try:
            state = _http("GET", "/api/state", timeout=15)
        except Exception:
            time.sleep(1.5)
            continue
        for entry in state.get("recent_logs") or []:
            key = (entry.get("time", ""), entry.get("message", ""))
            if key in seen:
                continue
            seen.add(key)
            mark = {"success": "✓", "error": "✗", "warn": "!", "info": "·"}.get(entry.get("level", ""), "·")
            print(f"  {mark} {entry.get('message', '')}")
        task = next((t for t in state.get("running_tasks") or [] if t.get("key") == task_key), None)
        if task:
            last_status = task.get("status", last_status)
            if last_status in ("done", "error"):
                size = task.get("result_size")
                if last_status == "done":
                    extra = f"，新增/更新 {size} 条" if size is not None else ""
                    print(f"✓ 完成：{task.get('label', task_key)}{extra}")
                    return 0
                print(f"✗ 失败：{task.get('error', '未知错误')}")
                return 1
        time.sleep(1.5)
    print(f"! 等待超时（{int(timeout)}s），任务可能仍在后台执行，可用 status 查看结果")
    return 2


# ---------------------------------------------------------------- 输出

def _fmt(n) -> str:
    if n in (None, ""):
        return "—"
    try:
        value = float(n)
    except (TypeError, ValueError):
        return str(n)
    if value >= 10000:
        return f"{value / 10000:.1f}万"
    return f"{int(value)}" if value == int(value) else f"{value:.1f}"


def cmd_status(args=None) -> int:
    ensure_server(quiet=True)
    state = _http("GET", "/api/state")
    platforms = (state.get("accounts") or {}).get("platforms") or {}
    print(f"AI 自媒体宣传部 · {base_url()}")
    version = (health() or {}).get("version", "")
    if version:
        print(f"版本 {version}")
    print("")
    print(f"{'平台':<6}{'状态':<10}{'昵称':<18}{'粉丝':>8}{'获赞':>8}{'近7日播放':>10}")
    for key in ("douyin", "xiaohongshu", "kuaishou", "bilibili"):
        p = platforms.get(key) or {}
        cum = p.get("cumulative") or {}
        per = p.get("period") or {}
        status = p.get("status") or "unknown"
        status_cn = {
            "ok": "已采集",
            "not_collected": "未采集",
            "needs_login": "需登录",
            "login_required": "需登录",
        }.get(status, status)
        print(
            f"{p.get('name', key):<6}{status_cn:<10}{(p.get('nickname') or '—')[:16]:<18}"
            f"{_fmt(cum.get('followers')):>8}{_fmt(cum.get('likes')):>8}{_fmt(per.get('views')):>10}"
        )
    viral = state.get("viral_videos") or []
    history = state.get("accounts_history") or []
    scripts = state.get("scripts") or []
    queue = state.get("jianying_queue") or []
    comments = state.get("comments") or []
    print("")
    print(f"爆款库 {len(viral)} 条 · 快照 {len(history)} 条 · 妙记拆解 {len(scripts)} 份 · 评论 {len(comments)} 条 · 剪辑队列 {len(queue)} 条")
    if not any((platforms.get(k) or {}).get("status") == "ok" for k in platforms):
        print("")
        print("还没采到真实数据。先在 Ego Lite 里登录平台后台，再跑：")
        print("  python3 scripts/leadgen.py collect accounts")
    return 0


def cmd_collect(args) -> int:
    ensure_server()
    seen = _logs_snapshot()
    if args.what == "accounts":
        body = {"platforms": [p.strip() for p in (args.platforms or "").split(",") if p.strip()] or None}
        resp = _http("POST", "/api/collect/accounts", {k: v for k, v in body.items() if v})
        label = "四平台账号数据"
    elif args.what == "viral":
        if not args.keyword:
            raise SystemExit("✗ 需要 --keyword")
        resp = _http(
            "POST",
            "/api/collect/viral",
            {
                "keyword": args.keyword,
                "platforms": [p.strip() for p in (args.platforms or "douyin").split(",") if p.strip()],
                "limit": args.limit,
                "min_likes": args.min_likes,
            },
        )
        label = f"爆款「{args.keyword}」"
    elif args.what == "competitor":
        if not args.target:
            raise SystemExit("✗ 需要 --target（主页链接或昵称）")
        resp = _http(
            "POST",
            "/api/collect/competitor",
            {"platform": args.platform or "douyin", "target": args.target},
        )
        label = f"对标博主「{args.target}」"
    elif args.what == "comments":
        resp = _http(
            "POST",
            "/api/collect/comments",
            {
                "mode": args.mode or "video",
                "platform": args.platform or "douyin",
                "video_url": args.video_url or "",
                "max_count": args.max_count,
            },
        )
        label = "评论线索"
    else:
        raise SystemExit(f"✗ 不认识的目标：{args.what}")

    if not resp.get("accepted"):
        print(f"! {resp.get('message') or '任务未受理'}")
        return 1
    print(f"▶ 已开始采集{label}（task: {resp.get('task_key')}）")
    return wait_task(resp["task_key"], seen, timeout=args.timeout)


def cmd_review(args) -> int:
    ensure_server()
    seen = _logs_snapshot()
    resp = _http("POST", "/api/review/generate", {})
    if not resp.get("accepted"):
        print(f"! {resp.get('message') or '任务未受理'}")
        return 1
    print("▶ 正在生成每日复盘")
    code = wait_task(resp["task_key"], seen, timeout=args.timeout)
    if code == 0:
        reviews = _http("GET", "/api/state").get("reviews") or []
        if reviews:
            print("\n" + str(reviews[0].get("markdown", ""))[:1500])
    return code


def cmd_minutes(args) -> int:
    ensure_server()
    seen = _logs_snapshot()
    body = {
        "title": args.title or "",
        "feishu_url": args.url or "",
        "media_path": args.file or "",
        "raw_transcript": args.text or "",
        "persona": args.persona or "",
    }
    if not any([body["feishu_url"], body["media_path"], body["raw_transcript"]]):
        raise SystemExit("✗ 三选一：--url（妙记链接）/ --file（本地音视频）/ --text（原文）")
    resp = _http("POST", "/api/feishu/deconstruct", body)
    if not resp.get("accepted"):
        print(f"! {resp.get('message') or '任务未受理'}")
        return 1
    print("▶ 正在拆解")
    code = wait_task(resp["task_key"], seen, timeout=args.timeout)
    if code == 0:
        scripts = _http("GET", "/api/state").get("scripts") or []
        if scripts:
            s = scripts[0]
            print("")
            print(f"标题：{s.get('title')}")
            print(f"前3秒钩子：{s.get('hook_3s')}")
            print(f"改写脚本（前 800 字）：\n{str(s.get('rewritten_script'))[:800]}")
    return code


def cmd_export(args) -> int:
    ensure_server(quiet=True)
    state = _http("GET", "/api/state")
    if args.what != "viral":
        raise SystemExit("✗ 目前只支持 export viral")
    rows = state.get("viral_videos") or []
    out = Path(args.out or "viral_library.csv").expanduser()
    if out.parent and str(out.parent) not in ("", "."):
        out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["平台", "关键词", "标题", "作者", "点赞", "爆款系数", "发布时间", "链接", "采集时间"])
        for r in rows:
            writer.writerow([
                r.get("platform_name") or r.get("platform", ""),
                r.get("keyword", ""),
                r.get("title", ""),
                r.get("author", ""),
                r.get("likes", ""),
                r.get("viral_score", ""),
                r.get("publish_time", ""),
                r.get("url", ""),
                r.get("collected_at", ""),
            ])
    print(f"✓ 已导出 {len(rows)} 条到 {out.resolve()}")
    return 0


def cmd_pipeline(args) -> int:
    ensure_server()
    seen = _logs_snapshot()
    resp = _http("POST", "/api/pipeline/run", {})
    if not resp.get("accepted"):
        print(f"! {resp.get('message') or '任务未受理'}")
        return 1
    print("▶ 正在跑完整流水线（采集 → 爆款/对标 → 妙记拆解 → 评论 → 复盘）")
    return wait_task(resp["task_key"], seen, timeout=args.timeout)


def cmd_start(args) -> int:
    url = ensure_server(open_page=args.open)
    print(f"页面：{url}/")
    return 0


def cmd_stop(args) -> int:
    pid_text = ""
    try:
        pid_text = _pid_file().read_text(encoding="utf-8").strip()
    except OSError:
        pass
    port = _read_port()
    pids = set()
    if pid_text.isdigit():
        pids.add(int(pid_text))
    try:
        found = subprocess.run(
            ["lsof", "-ti", f":{port}"], capture_output=True, text=True, timeout=10
        ).stdout.split()
        pids.update(int(p) for p in found if p.isdigit())
    except (subprocess.SubprocessError, FileNotFoundError, ValueError):
        pass
    if not pids:
        print("- 没找到正在运行的服务")
        return 0
    for pid in pids:
        try:
            os.kill(pid, 15)
        except ProcessLookupError:
            continue
    time.sleep(1)
    for pid in pids:
        try:
            os.kill(pid, 9)
        except ProcessLookupError:
            continue
    _pid_file().unlink(missing_ok=True)
    _port_file().unlink(missing_ok=True)
    print(f"✓ 已停止服务（端口 {port}）")
    return 0


def cmd_url(args=None) -> int:
    if health():
        print(base_url())
        return 0
    print("(服务未运行)", file=sys.stderr)
    return 1


# ---------------------------------------------------------------- 参数

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="AI 自媒体宣传部 · 命令行入口",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_start = sub.add_parser("start", help="启动服务（已在跑则直接返回地址）")
    p_start.add_argument("--open", action="store_true", help="顺便在浏览器打开页面")
    p_start.set_defaults(func=cmd_start)

    sub.add_parser("url", help="打印当前服务地址").set_defaults(func=cmd_url)
    sub.add_parser("status", help="四平台数据摘要").set_defaults(func=cmd_status)
    sub.add_parser("stop", help="停止后台服务").set_defaults(func=cmd_stop)

    p_collect = sub.add_parser("collect", help="采集数据（账号 / 爆款 / 对标 / 评论）")
    p_collect.add_argument("what", choices=["accounts", "viral", "competitor", "comments"])
    p_collect.add_argument("--platforms", help="逗号分隔，如 douyin,xiaohongshu")
    p_collect.add_argument("--platform", help="单个平台：douyin/xiaohongshu/kuaishou/bilibili")
    p_collect.add_argument("--keyword", help="爆款关键词")
    p_collect.add_argument("--limit", type=int, default=15, help="爆款条数（默认 15）")
    p_collect.add_argument("--min-likes", dest="min_likes", type=int, default=0, help="最低点赞过滤")
    p_collect.add_argument("--target", help="对标博主主页链接或昵称")
    p_collect.add_argument("--mode", default="video", help="评论模式：video=指定视频，mine=自己账号")
    p_collect.add_argument("--video-url", dest="video_url", help="指定视频链接")
    p_collect.add_argument("--max-count", dest="max_count", type=int, default=30, help="评论条数上限")
    p_collect.add_argument("--timeout", type=int, default=600, help="等待秒数（默认 600）")
    p_collect.set_defaults(func=cmd_collect)

    p_review = sub.add_parser("review", help="生成每日复盘")
    p_review.add_argument("--timeout", type=int, default=300)
    p_review.set_defaults(func=cmd_review)

    p_min = sub.add_parser("minutes", help="飞书妙记拆解 / 本地音视频拆解")
    p_min.add_argument("--url", help="飞书妙记链接")
    p_min.add_argument("--file", help="本地音视频绝对路径")
    p_min.add_argument("--text", help="已有原文（直接粘贴逐字稿）")
    p_min.add_argument("--title", help="标题（可选）")
    p_min.add_argument("--persona", help="目标人设（可选）")
    p_min.add_argument("--timeout", type=int, default=900)
    p_min.set_defaults(func=cmd_minutes)

    p_export = sub.add_parser("export", help="导出数据")
    p_export.add_argument("what", choices=["viral"])
    p_export.add_argument("--out", help="输出 CSV 路径")
    p_export.set_defaults(func=cmd_export)

    p_pipe = sub.add_parser("pipeline", help="跑完整流水线")
    p_pipe.add_argument("--timeout", type=int, default=1800)
    p_pipe.set_defaults(func=cmd_pipeline)

    return parser


def main() -> int:
    args = build_parser().parse_args()
    return args.func(args)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("\n已中断")
        sys.exit(130)
