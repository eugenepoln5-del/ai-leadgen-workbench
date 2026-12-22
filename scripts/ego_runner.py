"""Real Ego Lite (ego-browser nodejs) automation runner for:
1. Multi-platform account dashboard collection (Douyin, Xiaohongshu, Kuaishou, Bilibili)
2. Viral video search by keyword
3. Competitor profile & recent works collection
4. Comment collection (specific video OR own creator center comments)
5. Rate-limited anti-risk auto-reply via Ego Lite
"""

from __future__ import annotations

import json
import os
import random
import re
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any, Callable

from .review_engine import classify_comment
from .store import new_id, now_iso, read_json, write_json

LogFn = Callable[[str, str], None]

# 可用环境变量 EGO_BROWSER_BIN 指定 ego-browser 可执行文件（默认自动探测）
_EGO_CANDIDATES = (
    os.environ.get("EGO_BROWSER_BIN", "").strip(),
    "/usr/local/bin/ego-browser",
    "/opt/homebrew/bin/ego-browser",
    str(Path.home() / ".local/bin/ego-browser"),
)


def ego_binary() -> str | None:
    for cand in _EGO_CANDIDATES:
        if cand and Path(cand).expanduser().exists():
            return str(Path(cand).expanduser())
    return shutil.which("ego-browser")


PLATFORM_META: dict[str, dict[str, str]] = {
    "douyin": {
        "name": "抖音",
        "creator_url": "https://creator.douyin.com/creator-micro/home",
        "comment_center_url": "https://creator.douyin.com/creator-micro/interactive/comment",
        "search_url": "https://www.douyin.com/search/{kw}?type=video",
        "user_search_url": "https://www.douyin.com/search/{kw}?type=user",
    },
    "xiaohongshu": {
        "name": "小红书",
        "creator_url": "https://creator.xiaohongshu.com/new/home",
        "comment_center_url": "https://creator.xiaohongshu.com/creator/comment",
        "search_url": "https://www.xiaohongshu.com/search_result?keyword={kw}&source=web_search_result_notes",
        "user_search_url": "https://www.xiaohongshu.com/search_result?keyword={kw}&type=user",
    },
    "kuaishou": {
        "name": "快手",
        "creator_url": "https://cp.kuaishou.com/profile",
        "comment_center_url": "https://cp.kuaishou.com/article/manage/comment",
        "search_url": "https://www.kuaishou.com/search/video?searchKey={kw}",
        "user_search_url": "https://www.kuaishou.com/search/author?searchKey={kw}",
    },
    "bilibili": {
        "name": "B站",
        "creator_url": "https://member.bilibili.com/platform/home",
        "comment_center_url": "https://member.bilibili.com/platform/comment/article",
        "search_url": "https://search.bilibili.com/video?keyword={kw}&order=click",
        "user_search_url": "https://search.bilibili.com/upuser?keyword={kw}",
    },
}

RESULT_START = "__EGO_JSON_START__"
RESULT_END = "__EGO_JSON_END__"

COMMENT_HELPER_JS = r"""
const __timeRe = /(刚刚|分钟前|小时前|昨天|前天|今天|\d{1,2}:\d{2}|\d{1,2}-\d{1,2}|\d{4}-\d{1,2}-\d{1,2}|\d+天前|\d+月\d+日)/;
const __sysRe = /(你的作品|作品收到|流量诊断|智能章节|创作小助手|作品标题)/;
const __looksComment = (el) => {
  const t = ((el && el.innerText) || "").trim();
  return t.length > 6 && t.length < 600 && /回复/.test(t) && __timeRe.test(t) && !__sysRe.test(t);
};
const __extractComments = (maxItems) => {
  const out = [];
  const seen = new Set();
  const nodes = Array.from(document.querySelectorAll("div, li, tr, article, section"));
  for (const el of nodes) {
    if (!__looksComment(el)) continue;
    if (Array.from(el.children).some(__looksComment)) continue;
    const raw = (el.innerText || "").trim();
    const lines = raw.split("\n").map(s => s.trim()).filter(Boolean);
    const ti = lines.findIndex(l => __timeRe.test(l));
    if (ti <= 0) continue;
    const author = (lines[0] || "").slice(0, 32);
    const body = [];
    for (let i = ti + 1; i < lines.length; i++) {
      const line = lines[i];
      if (/^(回复|删除|举报|展开|收起)$/.test(line)) break;
      body.push(line);
    }
    while (body.length && /^\d+$/.test(body[body.length - 1])) body.pop();
    const content = body.join(" ").trim().slice(0, 260);
    if (!content) continue;
    const key = author + "::" + content;
    if (seen.has(key)) continue;
    seen.add(key);
    out.push({ el, author, content, time_str: lines[ti] });
    if (out.length >= maxItems) break;
  }
  return out;
};
"""


def check_ego_status() -> dict[str, Any]:
    binary = ego_binary()
    if not binary:
        return {
            "installed": False,
            "binary": None,
            "message": "未检测到 ego-browser，请先安装 Ego Lite 浏览器（或用环境变量 EGO_BROWSER_BIN 指定路径）。",
        }
    return {
        "installed": True,
        "binary": binary,
        "message": "Ego Lite 已就绪",
    }


def run_ego_node(js_body: str, timeout: int = 120) -> dict[str, Any]:
    """Execute a Node.js script via `ego-browser nodejs` and parse marked JSON output."""
    status = check_ego_status()
    if not status["installed"]:
        raise RuntimeError(status["message"])

    proc = subprocess.run(
        [status["binary"], "nodejs"],
        input=js_body,
        text=True,
        capture_output=True,
        timeout=timeout,
    )
    stdout = proc.stdout or ""
    stderr = proc.stderr or ""
    # ego-browser nodejs 的 console.log 输出在 stderr（stdout 为空），两路都要找
    combined = stdout + "\n" + stderr
    m = re.search(rf"{RESULT_START}(.*?){RESULT_END}", combined, re.DOTALL)
    if m:
        try:
            return json.loads(m.group(1).strip())
        except json.JSONDecodeError as exc:
            raise RuntimeError(f"Ego 返回 JSON 解析失败: {exc}\n原始输出: {combined[-500:]}") from exc

    if proc.returncode != 0:
        raise RuntimeError(f"ego-browser 执行失败 (code={proc.returncode}): {combined[-600:]}")
    raise RuntimeError(f"ego-browser 未返回结构化结果。输出片段: {combined[-500:]}")


def parse_cn_number(raw: Any) -> int:
    if isinstance(raw, (int, float)):
        return int(raw)
    s = str(raw or "").strip().replace(",", "").replace("+", "").replace(" ", "")
    if not s:
        return 0
    m = re.search(r"(\d+(?:\.\d+)?)\s*([万wW亿])?", s)
    if not m:
        return 0
    num = float(m.group(1))
    unit = (m.group(2) or "").lower()
    if unit in ("万", "w"):
        return int(num * 10000)
    if unit == "亿":
        return int(num * 100000000)
    return int(num)


_ACCOUNTS_JS = r"""
const targets = __TARGETS__;
const task = await createTaskSpace(__SPACE__);
const page = task.page("p1");
const results = [];

const findNickname = (mark) => {
  const all = Array.from(document.querySelectorAll("span,div,a,p,h1,h2,h3"));
  const idEl = all.find(el => el.children.length === 0 && (el.textContent || "").includes(mark));
  if (!idEl) return "";
  let scope = idEl;
  for (let i = 0; i < 6 && scope; i++) {
    const cands = Array.from(scope.querySelectorAll("[class*='name'],[class*='nick'],[class*='author'],[class*='user']"));
    for (const c of cands) {
      const t = (c.textContent || "").trim();
      if (t.length >= 2 && t.length <= 24 && !/[：:]/.test(t) && !/(账号|平台|服务|管理|数据中心|创作)/.test(t)) return t;
    }
    scope = scope.parentElement;
  }
  return "";
};

for (const item of targets) {
  try {
    await page.goto(item.url);
    await page.waitForFunction(() => document.readyState === "complete" && (document.body?.innerText || "").length > 20, undefined, { timeout: 15000 }).catch(() => {});
    await new Promise(r => setTimeout(r, 3000));
    const data = await page.evaluate((mark) => {
      const lines = (document.body.innerText || "").split("\n").map(s => s.trim()).filter(Boolean);
      const isNum = (s) => /^\d[\d,.]*\s*(万|亿|w|W)?$/.test(s);
      const groups = [];
      const push = (label, values, context, prev) => { if (values.length) groups.push({ label, values, context, prev: prev || "" }); };
      for (let i = 0; i < lines.length; i++) {
        const s = lines[i];
        const inline = s.match(/^([\u4e00-\u9fa5]{2,8})(\d[\d,.]*\s*(?:万|亿|w|W)?)$/);
        if (inline) { push(inline[1], [inline[2]], [lines[i - 1] || "", lines[i + 1] || ""], ""); continue; }
        const isLabel = /^[\u4e00-\u9fa5][\u4e00-\u9fa5A-Za-z（）()\/与·\-]{1,9}$/.test(s) && !isNum(s);
        if (!isLabel) continue;
        const vals = [];
        let j = i + 1;
        while (j < lines.length && isNum(lines[j]) && vals.length < 4) { vals.push(lines[j]); j++; }
        const prevNum = i > 0 && isNum(lines[i - 1]) ? lines[i - 1] : "";
        if (!vals.length && prevNum) vals.push(prevNum);
        if (vals.length) push(s, vals, [lines[i - 1] || "", lines[j] || ""], prevNum);
      }
      const statLine = lines.find(l => /统计(周期|截至)/.test(l)) || "";
      const idEl = Array.from(document.querySelectorAll("span,div,a,p")).find(el => el.children.length === 0 && (el.textContent || "").includes(mark));
      let scope = idEl;
      let nickname = "";
      for (let i = 0; i < 6 && scope && !nickname; i++) {
        const cands = Array.from(scope.querySelectorAll("[class*='name'],[class*='nick'],[class*='author'],[class*='user']"));
        for (const c of cands) {
          const t = (c.textContent || "").trim();
          if (t.length >= 2 && t.length <= 24 && !/[：:]/.test(t) && !/(账号|平台|服务|管理|数据中心|创作)/.test(t)) { nickname = t; break; }
        }
        scope = scope.parentElement;
      }
      const text = (document.body.innerText || "");
      const loginHint = /扫码登录|立即登录|登录后可|请先登录|手机号登录|验证码登录/.test(text);
      const needsLogin = /login|passport|signin/i.test(location.href) || (loginHint && text.length < 1500);
      return { url: location.href, title: document.title || "", nickname, groups, statLine, needsLogin };
    }, item.mark);
    results.push({ key: item.key, name: item.name, ok: !data.needsLogin, ...data });
  } catch (err) {
    results.push({ key: item.key, name: item.name, ok: false, error: String(err) });
  }
}

await task.finish({ keep: [] });
console.log(__START__ + JSON.stringify({ results }) + __END__);
"""

PLATFORM_MARK = {"douyin": "抖音号", "xiaohongshu": "小红书账号", "kuaishou": "快手号", "bilibili": "UID"}


def _label_group(groups: list[dict[str, Any]], labels: list[str]) -> dict[str, Any] | None:
    for lb in labels:
        for g in groups:
            if (g.get("label") or "").replace(" ", "") == lb:
                return g
    for lb in labels:
        for g in groups:
            if lb in (g.get("label") or ""):
                return g
    return None


def _group_window(group: dict[str, Any] | None) -> str:
    if not group:
        return "unknown"
    ctx = " ".join(group.get("context") or [])
    if re.search(r"较前7日|近7日|7天|7日", ctx):
        return "7d"
    if re.search(r"较前30日|近30日|30天", ctx):
        return "30d"
    if re.search(r"昨日|当日|今天", ctx):
        return "1d"
    return "unknown"


def _first(group: dict[str, Any] | None, idx: int = 0, prefer_prev: bool = False) -> int:
    if not group:
        return 0
    vals = group.get("values") or []
    if prefer_prev and group.get("prev"):
        return parse_cn_number(group["prev"])
    if len(vals) <= idx:
        return 0
    return parse_cn_number(vals[idx])


def _pick_by_window(groups: list[dict[str, Any]], labels: list[str], window: str) -> dict[str, Any] | None:
    """在多个同名指标里挑出指定口径的那个（如抖音同时有单条作品播放量和账号近7日播放量）。"""
    for g in groups:
        if (g.get("label") or "").replace(" ", "") not in labels:
            continue
        if _group_window(g) == window:
            return g
    return None


def _map_metrics(key: str, payload: dict[str, Any]) -> dict[str, Any]:
    groups = payload.get("groups") or []
    stat_line = payload.get("statLine") or ""
    start = end = ""
    m = re.search(r"(\d{4})[.\-/](\d{1,2})[.\-/](\d{1,2})\s*[-~至]\s*(?:(\d{4})[.\-/])?(\d{1,2})[.\-/](\d{1,2})", stat_line)
    if m:
        start = f"{m.group(1)}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"
        end = f"{m.group(4) or m.group(1)}-{int(m.group(5)):02d}-{int(m.group(6)):02d}"

    cum: dict[str, Any] = {"following": None, "followers": None, "likes": None, "views": None}
    period: dict[str, Any] = {"days": None, "start": start, "end": end, "views": None, "likes": None}
    meta: dict[str, Any] = {}
    suspects: list[str] = []

    if key == "douyin":
        g_fol = _label_group(groups, ["粉丝", "粉丝数", "粉丝指数"])
        g_ing = _label_group(groups, ["关注"])
        g_like = _label_group(groups, ["获赞", "获赞总数"])
        g_view = _pick_by_window(groups, ["播放量", "总播放"], "7d")
        cum["followers"] = _first(g_fol) or None
        cum["following"] = _first(g_ing) or None
        cum["likes"] = _first(g_like) or None
        if g_view:
            period.update({"days": 7, "views": _first(g_view)})
        meta["followers"] = {"window": "cumulative", "label": (g_fol or {}).get("label", ""), "raw": (g_fol or {}).get("values", [""])[0]}
        meta["likes"] = {"window": "cumulative", "label": (g_like or {}).get("label", ""), "raw": (g_like or {}).get("values", [""])[0]}
        meta["views"] = {"window": "7d" if period["views"] else "cumulative", "label": (g_view or {}).get("label", ""), "raw": (g_view or {}).get("values", [""])[0]}

    elif key == "xiaohongshu":
        g_fol = _label_group(groups, ["粉丝数", "粉丝"])
        g_ing = _label_group(groups, ["关注数", "关注"])
        g_like = _label_group(groups, ["获赞与收藏", "获赞"])
        g_view = _label_group(groups, ["观看", "曝光", "播放", "阅读"])
        cum["followers"] = _first(g_fol, prefer_prev=True) or None
        cum["following"] = _first(g_ing, prefer_prev=True) or None
        cum["likes"] = _first(g_like, prefer_prev=True) or None
        if g_view:
            period.update({"days": 7, "views": _first(g_view)})
        meta["followers"] = {"window": "cumulative", "label": (g_fol or {}).get("label", ""), "raw": (g_fol or {}).get("values", [""])[0]}
        meta["likes"] = {"window": "cumulative", "label": (g_like or {}).get("label", ""), "raw": (g_like or {}).get("values", [""])[0], "note": "含收藏"}
        meta["views"] = {"window": "7d" if period["views"] else "unknown", "label": (g_view or {}).get("label", ""), "raw": (g_view or {}).get("values", [""])[0]}

    else:  # bilibili / others：投稿表是「左列周期 / 右列累计」
        g_fol = _label_group(groups, ["粉丝数", "粉丝"])
        g_like = _label_group(groups, ["点赞"])
        g_view = _label_group(groups, ["播放量", "播放"])
        cum["followers"] = _first(g_fol) or None
        for g, field, cfield in ((g_view, "views", "views"), (g_like, "likes", "likes")):
            if not g:
                continue
            vals = g.get("values") or []
            if len(vals) >= 2:
                period[field] = parse_cn_number(vals[0])
                cum[cfield] = parse_cn_number(vals[-1])
                if not period["days"]:
                    period["days"] = 7
            else:
                cum[cfield] = parse_cn_number(vals[0]) if vals else None
        meta["followers"] = {"window": "cumulative", "label": (g_fol or {}).get("label", ""), "raw": (g_fol or {}).get("values", [""])[0]}
        meta["views"] = {"window": "7d+cumulative", "label": (g_view or {}).get("label", ""), "raw": "/".join((g_view or {}).get("values", []))}
        meta["likes"] = {"window": "7d+cumulative", "label": (g_like or {}).get("label", ""), "raw": "/".join((g_like or {}).get("values", []))}

    if cum["followers"] and cum["following"] and cum["followers"] < cum["following"]:
        suspects.append("粉丝数小于关注数，疑似取错")
    if cum["likes"] and cum.get("views") and cum["likes"] > cum["views"]:
        suspects.append("累计获赞大于累计播放，疑似取错")
    if not cum["followers"]:
        suspects.append("未取到粉丝数，页面结构可能变化")

    return {"cumulative": cum, "period": period, "metrics_meta": meta, "suspects": suspects, "statLine": stat_line}


def collect_accounts(platforms: list[str], log: LogFn) -> dict[str, Any]:
    """按 DOM 指标组精确采集，带口径(cumulative/period)与原始标签。"""
    targets = [p for p in platforms if p in PLATFORM_META]
    if not targets:
        targets = list(PLATFORM_META.keys())

    accounts = read_json("accounts.json")
    accounts.setdefault("platforms", {})
    space_name = f"leadgen_accounts_{int(time.time())}"
    jobs = json.dumps(
        [
            {
                "key": p,
                "name": PLATFORM_META[p]["name"],
                "url": PLATFORM_META[p]["creator_url"],
                "mark": PLATFORM_MARK.get(p, ""),
            }
            for p in targets
        ],
        ensure_ascii=False,
    )
    log("info", f"启动 Ego Lite 采集账号总览数据：{', '.join(PLATFORM_META[p]['name'] for p in targets)}")

    js = (
        _ACCOUNTS_JS.replace("__TARGETS__", jobs)
        .replace("__SPACE__", json.dumps(space_name))
        .replace("__START__", json.dumps(RESULT_START))
        .replace("__END__", json.dumps(RESULT_END))
    )
    res = run_ego_node(js, timeout=180)
    ts = now_iso()

    for row in res.get("results", []):
        key = row["key"]
        pname = PLATFORM_META[key]["name"]
        p_entry = accounts["platforms"].get(key, {"name": pname})
        if row.get("ok"):
            mapped = _map_metrics(key, row)
            cum, period, meta, suspects = mapped["cumulative"], mapped["period"], mapped["metrics_meta"], mapped["suspects"]
            entry = {
                "name": pname,
                "status": "ok" if cum.get("followers") or cum.get("likes") else "error",
                "nickname": row.get("nickname") or p_entry.get("nickname") or "",
                "cumulative": cum,
                "period": period,
                "metrics_meta": meta,
                "suspects": suspects,
                "stat_line": mapped["statLine"],
                "raw_groups": (row.get("groups") or [])[:40],
                "updated_at": ts,
                "note": "",
            }
            if period.get("views"):
                if period.get("start") and period.get("end"):
                    win_txt = f"{period['start']}~{period['end']}"
                elif period.get("days"):
                    win_txt = f"近{period['days']}日，平台未标起止"
                else:
                    win_txt = "周期未标注"
                entry["note"] = f"粉丝/获赞为累计值；播放为周期值（{win_txt}）"
            else:
                entry["note"] = "粉丝/获赞为累计值；本平台未取到周期播放，不做环比"
            if suspects:
                entry["note"] += "；⚠ " + "；".join(suspects)
            if entry["status"] == "error":
                entry["note"] = "未取到粉丝/获赞指标，疑似未登录或页面结构变化"
            p_entry = {**p_entry, **entry}
            if suspects:
                log("warn", f"[{pname}] 口径校验告警：{'；'.join(suspects)}")
            log(
                "success" if entry["status"] == "ok" else "warn",
                f"[{pname}] 累计：粉丝 {cum.get('followers')} / 获赞 {cum.get('likes')}；周期：播放 {period.get('views') or '—'}",
            )
        elif row.get("needsLogin"):
            p_entry.update({"status": "needs_login", "updated_at": ts, "note": f"未检测到登录态，请先在 Ego Lite 中登录 {PLATFORM_META[key]['creator_url']}"})
            log("warn", f"[{pname}] 需要登录：请在 Ego Lite 打开创作者后台完成扫码登录")
        else:
            p_entry.update({"status": "error", "updated_at": ts, "note": f"采集异常：{str(row.get('error', '未知错误'))[:120]}"})
            log("error", f"[{pname}] 采集失败：{str(row.get('error', '未知错误'))[:120]}")
        accounts["platforms"][key] = p_entry

    accounts["updated_at"] = ts
    accounts["schema"] = "v2-cumulative-period"
    write_json("accounts.json", accounts)

    history = read_json("accounts_history.json")
    plats = accounts["platforms"]
    snapshot = {
        "date": ts[:10],
        "captured_at": ts,
        "schema": "v2",
        "total_followers": sum(int((p.get("cumulative") or {}).get("followers") or 0) for p in plats.values()),
        "total_likes": sum(int((p.get("cumulative") or {}).get("likes") or 0) for p in plats.values()),
        "total_period_views": sum(int((p.get("period") or {}).get("views") or 0) for p in plats.values()),
        "period_days": sorted({int((p.get("period") or {}).get("days") or 0) for p in plats.values() if (p.get("period") or {}).get("days")}),
        "platforms": {
            k: {
                "followers": (v.get("cumulative") or {}).get("followers"),
                "likes": (v.get("cumulative") or {}).get("likes"),
                "period_views": (v.get("period") or {}).get("views"),
                "suspects": v.get("suspects") or [],
            }
            for k, v in plats.items()
        },
    }
    history.append(snapshot)
    write_json("accounts_history.json", history[-90:])
    return accounts


def url_identity(url: str, platform: str) -> str:
    """同一作品的多种链接形式归一化为同一身份键，避免重复入库。"""
    import re as _re

    u = url or ""
    if platform == "xiaohongshu":
        m = _re.search(r"(?:explore|search_result|discovery/item)/([0-9a-f]{16,})", u)
        return "xhs:" + m.group(1) if m else u
    if platform == "douyin":
        m = _re.search(r"(?:video/|modal_id=)(\d+)", u)
        return "dy:" + m.group(1) if m else u
    if platform == "bilibili":
        m = _re.search(r"(BV[0-9A-Za-z]+)", u)
        return "bili:" + m.group(1) if m else u
    if platform == "kuaishou":
        m = _re.search(r"(?:short-video|photo)/([0-9A-Za-z_-]+)", u)
        return "ks:" + m.group(1) if m else u
    return u


def collect_viral(
    keyword: str,
    platforms: list[str],
    min_likes: int,
    limit: int,
    log: LogFn,
) -> list[dict[str, Any]]:
    """Search and collect real viral videos by keyword via Ego Lite."""
    kw = (keyword or "").strip()
    if not kw:
        raise ValueError("请输入要采集的行业或爆款关键词")

    targets = [p for p in platforms if p in PLATFORM_META]
    if not targets:
        targets = ["douyin"]

    space_name = f"leadgen_viral_{int(time.time())}"
    from urllib.parse import quote

    jobs = [
        {
            "key": p,
            "name": PLATFORM_META[p]["name"],
            "url": PLATFORM_META[p]["search_url"].format(kw=quote(kw)),
        }
        for p in targets
    ]
    log("info", f"Ego Lite 正在检索关键词「{kw}」爆款（平台：{', '.join(j['name'] for j in jobs)}）")

    js = f"""
const jobs = {json.dumps(jobs, ensure_ascii=False)};
const maxPerPlatform = {int(max(5, min(limit, 30)))};
const task = await createTaskSpace({json.dumps(space_name)});
const page = task.page("p1");
const collected = [];
const warnings = [];

for (const job of jobs) {{
  try {{
    await page.goto(job.url);
    await new Promise(r => setTimeout(r, 3200));
    await page.mouse.move(640, 420);
    await page.mouse.wheel(0, 900, {{ label: "scroll search feed" }});
    await new Promise(r => setTimeout(r, 1500));

    const extracted = await page.evaluate(({{ platformKey, maxItems }}) => {{
      const items = [];
      const seen = new Set();
      const links = Array.from(document.querySelectorAll("a[href]"));
      const urlMatcher = {{
        douyin: /\\/video\\/\\d+|modal_id=\\d+/,
        xiaohongshu: /\\/explore\\/[a-zA-Z0-9]+|\\/search_result\\/[a-zA-Z0-9]+/,
        kuaishou: /\\/short-video\\/[a-zA-Z0-9_-]+/,
        bilibili: /\\/video\\/BV[a-zA-Z0-9]+/
      }}[platformKey] || /video|explore/;

      for (const a of links) {{
        const href = a.href || "";
        if (!urlMatcher.test(href) || seen.has(href)) continue;
        const card = a.closest("li, section, article, [class*='card'], [class*='item'], [class*='video'], [class*='note']") || a.parentElement || a;
        const rawText = (card.innerText || a.innerText || "").trim();
        if (rawText.length < 4) continue;
        const lines = rawText.split("\\n").map(s => s.trim()).filter(Boolean);
        const title = (a.getAttribute("title") || lines.find(l => l.length >= 6) || lines[0] || "").slice(0, 90);
        if (!title) continue;
        seen.add(href);

        const img = card.querySelector("img");
        const cover = img ? (img.src || img.getAttribute("data-src") || "") : "";
        const numMatch = rawText.match(/(\\d+(?:\\.\\d+)?\\s*[万wW]?)\\s*(?:赞|点赞|播放|观看|次)?/g) || [];
        const likeCandidate = lines.find(l => /^\\d+(?:\\.\\d+)?\\s*[万wW]?$/.test(l)) || (numMatch[0] || "0");
        const author = lines.find(l => l !== title && l.length <= 24 && !/^\\d/.test(l) && !/小时前|天前|分钟前|置顶|广告/.test(l)) || "";
        const pubTime = lines.find(l => /前|昨天|\\d{4}-\\d{2}|\\d{2}-\\d{2}/.test(l)) || "";

        items.push({{
          title,
          url: href,
          cover,
          author,
          likes_raw: likeCandidate,
          publish_time: pubTime,
          raw_snippet: rawText.slice(0, 180)
        }});
        if (items.length >= maxItems) break;
      }}
      const bodyText = (document.body?.innerText || "").slice(0, 400);
      const needsLogin = /登录|扫码|验证/.test(bodyText) && items.length === 0;
      return {{ items, needsLogin }};
    }}, {{ platformKey: job.key, maxItems: maxPerPlatform }});

    if (extracted.needsLogin) {{
      warnings.push(job.name + "可能需要先在 Ego Lite 登录或完成验证");
    }}
    for (const it of extracted.items) {{
      collected.push({{ platform: job.key, platform_name: job.name, ...it }});
    }}
  }} catch (err) {{
    warnings.push(job.name + "采集出错: " + String(err));
  }}
}}

await task.finish({{ keep: [] }});
console.log({json.dumps(RESULT_START)} + JSON.stringify({{ collected, warnings }}) + {json.dumps(RESULT_END)});
"""
    res = run_ego_node(js, timeout=160)
    for w in res.get("warnings", []):
        log("warn", w)

    existing = read_json("viral_videos.json")
    existing_urls = {v.get("url") for v in existing}
    existing_keys = {url_identity(v.get("url") or "", v.get("platform") or "") for v in existing}
    added: list[dict[str, Any]] = []
    ts = now_iso()

    for item in res.get("collected", []):
        likes = parse_cn_number(item.get("likes_raw"))
        if min_likes > 0 and likes > 0 and likes < min_likes:
            continue
        if item.get("url") in existing_urls:
            continue
        ident = url_identity(item.get("url") or "", item.get("platform") or "")
        if ident in existing_keys:
            continue
        viral_score = round(min(99.9, (likes / 1000.0) * 8 + 60), 1) if likes > 0 else 50.0
        record = {
            "id": new_id("vid"),
            "keyword": kw,
            "platform": item["platform"],
            "platform_name": item["platform_name"],
            "title": item["title"],
            "author": item.get("author") or "未知作者",
            "likes": likes,
            "likes_raw": item.get("likes_raw") or "0",
            "viral_score": viral_score,
            "url": item["url"],
            "cover": item.get("cover") or "",
            "publish_time": item.get("publish_time") or "",
            "collected_at": ts,
        }
        added.append(record)
        existing_urls.add(record["url"])
        existing_keys.add(ident)

    merged = added + existing
    write_json("viral_videos.json", merged[:200])
    if added:
        log("success", f"关键词「{kw}」真实采集完成：新增 {len(added)} 条爆款视频（当前爆款库共 {len(merged[:200])} 条）")
    elif res.get("collected"):
        log("warn", f"关键词「{kw}」抓到 {len(res['collected'])} 条，但全部被过滤（URL 重复或点赞低于 {min_likes}），本次新增 0 条")
    else:
        log("warn", f"关键词「{kw}」没有抓到作品：搜索页可能需要登录/验证，或页面结构已变，建议先在 Ego Lite 里手动搜一次确认")
    return added


def collect_competitor(platform: str, target: str, log: LogFn) -> dict[str, Any]:
    """Collect a real competitor profile & recent videos via Ego Lite."""
    raw_target = (target or "").strip()
    if not raw_target:
        raise ValueError("请输入对标博主的主页链接或博主昵称")

    p_key = platform if platform in PLATFORM_META else "douyin"
    is_url = raw_target.startswith("http://") or raw_target.startswith("https://")
    from urllib.parse import quote

    target_url = raw_target if is_url else PLATFORM_META[p_key]["user_search_url"].format(kw=quote(raw_target))
    space_name = f"leadgen_comp_{int(time.time())}"
    log("info", f"Ego Lite 正在打开对标博主（{PLATFORM_META[p_key]['name']}）：{raw_target}")

    js = f"""
const task = await createTaskSpace({json.dumps(space_name)});
const page = task.page("p1");
await page.goto({json.dumps(target_url)});
await new Promise(r => setTimeout(r, 3200));

const isDirect = {json.dumps(is_url)};

if (!isDirect) {{
  const firstUserHref = await page.evaluate(() => {{
    const links = Array.from(document.querySelectorAll("a[href]"));
    const hit = links.find(a => /\\/user\\/|space\\.bilibili\\.com|\\/profile\\//i.test(a.href));
    return hit ? hit.href : "";
  }});
  if (firstUserHref) {{
    await page.goto(firstUserHref);
    await new Promise(r => setTimeout(r, 3000));
  }}
}}

await page.mouse.move(640, 460);
await page.mouse.wheel(0, 700, {{ label: "scroll competitor works" }});
await new Promise(r => setTimeout(r, 1500));

const profile = await page.evaluate((platformKey) => {{
  const text = (document.body?.innerText || "").replace(/\\r/g, "");
  const lines = text.split("\\n").map(s => s.trim()).filter(Boolean);
  const grab = (labels) => {{
    for (let i = 0; i < lines.length; i++) {{
      for (const lb of labels) {{
        if (lines[i].includes(lb)) {{
          const m = lines[i].match(/(\\d[\\d.,]*\\s*[万wW亿]?)/);
          if (m) return m[1];
          if (i > 0 && /^\\d[\\d.,]*\\s*[万wW亿]?$/.test(lines[i - 1])) return lines[i - 1];
          if (i + 1 < lines.length && /^\\d[\\d.,]*\\s*[万wW亿]?$/.test(lines[i + 1])) return lines[i + 1];
        }}
      }}
    }}
    return "0";
  }};

  const h1 = document.querySelector("h1, [class*='nickname'], [class*='user-name'], .h-name");
  const nickname = h1 ? (h1.textContent || "").trim().slice(0, 40) : (document.title || "").split("-")[0].trim().slice(0, 40);
  const bioEl = document.querySelector("[class*='desc'], [class*='bio'], [class*='signature'], .h-sign");
  const bio = bioEl ? (bioEl.textContent || "").trim().slice(0, 140) : "";

  const urlMatcher = {{
    douyin: /\\/video\\/\\d+/,
    xiaohongshu: /\\/explore\\/[a-zA-Z0-9]+/,
    kuaishou: /\\/short-video\\/[a-zA-Z0-9_-]+/,
    bilibili: /\\/video\\/BV[a-zA-Z0-9]+/
  }}[platformKey] || /video|explore/;

  const works = [];
  const seen = new Set();
  for (const a of document.querySelectorAll("a[href]")) {{
    if (!urlMatcher.test(a.href) || seen.has(a.href)) continue;
    seen.add(a.href);
    const card = a.closest("li, section, article, [class*='card'], [class*='item']") || a;
    const t = (a.getAttribute("title") || card.innerText || "").replace(/\\s+/g, " ").trim().slice(0, 80);
    if (t.length < 3) continue;
    const likeM = (card.innerText || "").match(/(\\d+(?:\\.\\d+)?\\s*[万wW]?)/);
    works.push({{ title: t, url: a.href, likes_raw: likeM ? likeM[1] : "0" }});
    if (works.length >= 10) break;
  }}

  return {{
    url: location.href,
    nickname,
    bio,
    followers_raw: grab(["粉丝", "关注者"]),
    likes_raw: grab(["获赞", "点赞"]),
    works
  }};
}}, {json.dumps(p_key)});

await task.finish({{ keep: [] }});
console.log({json.dumps(RESULT_START)} + JSON.stringify(profile) + {json.dumps(RESULT_END)});
"""
    res = run_ego_node(js, timeout=140)
    ts = now_iso()

    works = [
        {
            "title": w["title"],
            "url": w["url"],
            "likes": parse_cn_number(w.get("likes_raw")),
            "likes_raw": w.get("likes_raw") or "0",
        }
        for w in res.get("works", [])
    ]
    entry = {
        "id": new_id("comp"),
        "platform": p_key,
        "platform_name": PLATFORM_META[p_key]["name"],
        "nickname": res.get("nickname") or raw_target,
        "profile_url": res.get("url") or target_url,
        "bio": res.get("bio") or "",
        "followers": parse_cn_number(res.get("followers_raw")),
        "total_likes": parse_cn_number(res.get("likes_raw")),
        "recent_works": works,
        "updated_at": ts,
    }

    competitors = read_json("competitors.json")
    competitors = [c for c in competitors if c.get("profile_url") != entry["profile_url"]]
    competitors.insert(0, entry)
    write_json("competitors.json", competitors[:50])
    log("success", f"对标博主「{entry['nickname']}」采集完成：粉丝 {entry['followers']:,}，抓取近期作品 {len(works)} 条")
    return entry


def collect_comments(
    mode: str,
    platform: str,
    video_url: str,
    max_count: int,
    log: LogFn,
) -> list[dict[str, Any]]:
    """Collect real comments from either a specific video OR user's own creator center."""
    mode = "mine" if mode == "mine" else "video"
    p_key = platform if platform in PLATFORM_META else "douyin"
    space_name = f"leadgen_comments_{int(time.time())}"

    if mode == "video":
        if not (video_url or "").strip().startswith("http"):
            raise ValueError("指定视频模式请输入完整的视频链接（http/https）")
        target_urls = [{"platform": p_key, "name": PLATFORM_META[p_key]["name"], "url": video_url.strip()}]
        log("info", f"Ego Lite 正在采集指定视频评论：{video_url.strip()}")
    else:
        target_urls = [
            {
                "platform": p_key,
                "name": PLATFORM_META[p_key]["name"],
                "url": PLATFORM_META[p_key]["comment_center_url"],
            }
        ]
        log("info", f"Ego Lite 正在采集自己账号的最新评论（{PLATFORM_META[p_key]['name']} 创作者后台）")

    js = f"""
const targets = {json.dumps(target_urls, ensure_ascii=False)};
const maxCount = {int(max(5, min(max_count, 60)))};
const mode = {json.dumps(mode)};
const task = await createTaskSpace({json.dumps(space_name)});
const page = task.page("p1");
const allComments = [];
const warnings = [];

for (const t of targets) {{
  try {{
    await page.goto(t.url);
    await new Promise(r => setTimeout(r, 3200));
    await page.mouse.move(640, 500);
    for (let i = 0; i < 3; i++) {{
      await page.mouse.wheel(0, 700, {{ label: "scroll comments" }});
      await new Promise(r => setTimeout(r, 1100));
    }}

    const extracted = await page.evaluate((maxItems) => {{
{COMMENT_HELPER_JS}
      const items = __extractComments(maxItems).map(({{ author, content, time_str }}) => ({{ author, content, time_str }}));
      const bodyLen = (document.body?.innerText || "").length;
      const needsLogin = /login|passport|登录/.test(location.href) || (bodyLen < 400 && /扫码登录/.test(document.body?.innerText || ""));
      return {{ items, needsLogin, url: location.href, bodyLen }};
    }}, maxCount);

    if (extracted.needsLogin) {{
      warnings.push(t.name + "未登录，请在 Ego Lite 登录后重试");
    }}
    for (const c of extracted.items) {{
      allComments.push({{
        platform: t.platform,
        platform_name: t.name,
        source_url: extracted.url || t.url,
        source_mode: mode,
        ...c
      }});
    }}
  }} catch (err) {{
    warnings.push(t.name + "评论采集出错: " + String(err));
  }}
}}

await task.finish({{ keep: [] }});
console.log({json.dumps(RESULT_START)} + JSON.stringify({{ comments: allComments, warnings }}) + {json.dumps(RESULT_END)});
"""
    res = run_ego_node(js, timeout=150)
    for w in res.get("warnings", []):
        log("warn", w)
    if not res.get("comments") and not res.get("warnings"):
        log("warn", "未解析到任何评论节点：可能该作品暂无评论，或页面结构已变化（请在 Ego Lite 中确认页面已加载出评论列表）")

    existing = read_json("comments.json")
    existing_keys = {(c.get("author"), c.get("content"), c.get("source_url")) for c in existing}
    added: list[dict[str, Any]] = []
    ts = now_iso()

    for raw in res.get("comments", []):
        dedup_key = (raw.get("author"), raw.get("content"), raw.get("source_url"))
        if dedup_key in existing_keys:
            continue
        cls = classify_comment(raw.get("content", ""), raw.get("author", ""))
        item = {
            "id": new_id("cmt"),
            "platform": raw["platform"],
            "platform_name": raw["platform_name"],
            "source_mode": raw["source_mode"],
            "source_url": raw["source_url"],
            "author": raw["author"],
            "content": raw["content"],
            "comment_time": raw.get("time_str") or "",
            "intent": cls["intent"],
            "intent_label": cls["intent_label"],
            "intent_score": cls["intent_score"],
            "matched_keywords": cls["matched_keywords"],
            "reply_draft": cls["reply_draft"],
            "reply_status": "pending" if cls["intent"] != "ignore" else "skipped",
            "replied_at": None,
            "collected_at": ts,
        }
        added.append(item)
        existing_keys.add(dedup_key)

    merged = added + existing
    write_json("comments.json", merged[:300])
    high_cnt = sum(1 for x in added if x["intent"] == "high_intent")
    log("success", f"评论采集完成：新增 {len(added)} 条真实评论，其中高意向询盘 {high_cnt} 条")
    return added


def send_replies(comment_ids: list[str], log: LogFn) -> dict[str, Any]:
    """Send approved comment replies via Ego Lite with anti-risk throttling."""
    settings = read_json("settings.json")
    min_delay = int(settings.get("reply_min_delay_sec") or 15)
    max_delay = max(min_delay, int(settings.get("reply_max_delay_sec") or 45))
    hourly_limit = int(settings.get("reply_hourly_limit") or 20)
    banned_words = settings.get("reply_banned_words") or []

    comments = read_json("comments.json")
    id_set = set(comment_ids)
    targets = [c for c in comments if c.get("id") in id_set and c.get("reply_draft")]

    if not targets:
        raise ValueError("未找到可发送的回复草稿，请先勾选并填写回复内容")

    if len(targets) > hourly_limit:
        log("warn", f"防风控限流：本次最多发送 {hourly_limit} 条，已截断超出部分")
        targets = targets[:hourly_limit]

    sent_count = 0
    failed_count = 0
    space_name = f"leadgen_reply_{int(time.time())}"

    for idx, cmt in enumerate(targets):
        reply_text = str(cmt.get("reply_draft") or "").strip()
        hit_ban = [w for w in banned_words if w and w in reply_text]
        if hit_ban:
            cmt["reply_status"] = "blocked"
            cmt["reply_error"] = f"触发违禁词拦截: {', '.join(hit_ban)}"
            failed_count += 1
            log("warn", f"已拦截回复（含违禁词 {', '.join(hit_ban)}）：@{cmt.get('author')}")
            continue

        log("info", f"[{idx + 1}/{len(targets)}] Ego Lite 正在自动回复 @{cmt.get('author')} ...")
        js = f"""
const task = await createTaskSpace({json.dumps(space_name + "_" + str(idx))});
const page = task.page("p1");
await page.goto({json.dumps(cmt["source_url"])});
await new Promise(r => setTimeout(r, 3000));

const result = await page.evaluate(async ({{ authorName, contentSnippet, replyText }}) => {{
  const norm = s => (s || "").replace(/\\s+/g, "").slice(0, 24);
  const targetNorm = norm(contentSnippet);
{COMMENT_HELPER_JS}
  const items = __extractComments(80);
  let matched = targetNorm.length >= 4 ? items.find(i => norm(i.content).includes(targetNorm)) : null;
  if (!matched && authorName) matched = items.find(i => i.author.includes(authorName));
  if (!matched) return {{ ok: false, reason: "未在当前页面定位到目标评论（可能需要翻页或已折叠）" }};
  const hit = matched.el;

  const replyBtn = Array.from(hit.querySelectorAll("button, span, a, div")).find(el => /^回复$/.test((el.textContent || "").trim()));
  if (replyBtn) replyBtn.click();
  await new Promise(r => setTimeout(r, 600));

  const input = document.querySelector("textarea:focus, [contenteditable='true']:focus, textarea[placeholder*='回复'], textarea[placeholder*='评论'], [contenteditable='true'][class*='comment']");
  if (!input) return {{ ok: false, reason: "已找到评论但未打开回复输入框（请确认 Ego Lite 登录态）" }};

  if (input.tagName === "TEXTAREA" || input.tagName === "INPUT") {{
    input.value = replyText;
    input.dispatchEvent(new Event("input", {{ bubbles: true }}));
  }} else {{
    input.textContent = replyText;
    input.dispatchEvent(new InputEvent("input", {{ bubbles: true, data: replyText }}));
  }}
  await new Promise(r => setTimeout(r, 500));

  const sendBtn = Array.from(document.querySelectorAll("button, span, div")).find(el => /^(发送|发布|回复)$/.test((el.textContent || "").trim()) && el !== replyBtn);
  if (!sendBtn) return {{ ok: false, reason: "已填入回复内容，但未找到发送按钮" }};
  sendBtn.click();
  await new Promise(r => setTimeout(r, 1200));
  return {{ ok: true }};
}}, {{ authorName: {json.dumps(cmt.get("author", ""))}, contentSnippet: {json.dumps(cmt.get("content", ""))}, replyText: {json.dumps(reply_text)} }});

await task.finish({{ keep: [] }});
console.log({json.dumps(RESULT_START)} + JSON.stringify(result) + {json.dumps(RESULT_END)});
"""
        try:
            res = run_ego_node(js, timeout=90)
            if res.get("ok"):
                cmt["reply_status"] = "sent"
                cmt["replied_at"] = now_iso()
                cmt.pop("reply_error", None)
                sent_count += 1
                log("success", f"已成功自动回复 @{cmt.get('author')}")
            else:
                cmt["reply_status"] = "failed"
                cmt["reply_error"] = res.get("reason") or "页面交互未完成"
                failed_count += 1
                log("warn", f"回复 @{cmt.get('author')} 未完成：{cmt['reply_error']}")
        except Exception as exc:
            cmt["reply_status"] = "failed"
            cmt["reply_error"] = str(exc)[:180]
            failed_count += 1
            log("error", f"回复 @{cmt.get('author')} 失败：{cmt['reply_error']}")

        write_json("comments.json", comments)

        if idx < len(targets) - 1:
            wait_sec = random.randint(min_delay, max_delay)
            log("info", f"防风控随机冷却 {wait_sec} 秒后继续下一条...")
            time.sleep(wait_sec)

    return {"sent": sent_count, "failed": failed_count, "total": len(targets)}
