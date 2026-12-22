"""Real comment intent classifier, script deconstructor, and daily review engine.
Works 100% locally with deterministic rules, and automatically upgrades to an
OpenAI-compatible LLM if configured in settings.json.
"""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from typing import Any

from .store import new_id, now_iso, read_json, write_json

HIGH_INTENT_PATTERNS = [
    r"多少钱", r"怎么买", r"求链接", r"链接", r"同款", r"怎么学", r"怎么用",
    r"求教程", r"教程", r"怎么联系", r"加你", r"私信", r"有群吗", r"怎么进",
    r"求分享", r"求资料", r"资料", r"工具叫什么", r"什么软件", r"哪里下",
    r"怎么领", r"怎么报名", r"价格", r"合作", r"代运营", r"部署", r"源码",
    r"求工具", r"求软件", r"求带", r"求链接", r"怎么获取", r"在哪买", r"怎么下载",
]

INQUIRY_PATTERNS = [
    r"怎么", r"如何", r"请问", r"能不能", r"可以吗", r"行不行", r"为什么",
    r"哪个", r"推荐", r"适合", r"\?", r"？",
]

SPAM_PATTERNS = [
    r"互粉", r"互关", r"兼职", r"日入过千", r"刷单", r"彩票", r"赌博",
    r"纯属骗人", r"垃圾", r"智商税",
]


def call_llm_if_configured(system_prompt: str, user_prompt: str) -> str | None:
    """Call OpenAI-compatible chat completions API if configured in settings."""
    settings = read_json("settings.json")
    base_url = (settings.get("llm_base_url") or "").strip().rstrip("/")
    api_key = (settings.get("llm_api_key") or "").strip()
    model = (settings.get("llm_model") or "").strip()
    if not (base_url and api_key and model):
        return None

    url = base_url if base_url.endswith("/chat/completions") else f"{base_url}/chat/completions"
    payload = {
        "model": model,
        "temperature": 0.4,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=45) as resp:
            body = json.loads(resp.read().decode("utf-8"))
            choices = body.get("choices") or []
            if choices:
                return choices[0].get("message", {}).get("content", "").strip()
    except Exception:
        return None
    return None


def classify_comment(text: str, author: str = "") -> dict[str, Any]:
    """Classify a real comment's lead intent and draft a natural reply."""
    settings = read_json("settings.json")
    hook = settings.get("reply_hook_template") or "已整理好完整实操清单，点我头像看置顶/后台发「资料」直接领"
    persona = settings.get("brand_persona") or "实战派 AI 增长顾问"
    clean = (text or "").strip()

    for pat in SPAM_PATTERNS:
        if re.search(pat, clean, re.IGNORECASE):
            return {
                "intent": "ignore",
                "intent_label": "忽略/非目标",
                "intent_score": 10,
                "matched_keywords": [pat],
                "reply_draft": "",
            }

    high_hits = [p for p in HIGH_INTENT_PATTERNS if re.search(p, clean, re.IGNORECASE)]
    if high_hits:
        draft = f"感谢关注！{hook}"
        llm_reply = call_llm_if_configured(
            f"你是{persona}。请针对一条高意向视频评论写一条简短、自然、防平台折叠的中文回复（不超过45字，绝不包含微信/V信/转账等敏感词），自然引导对方私信或看主页置顶。",
            f"评论者：{author or '用户'}\n评论内容：{clean}\n引导钩子参考：{hook}",
        )
        if llm_reply:
            draft = llm_reply.replace("\n", " ").strip()[:80]
        return {
            "intent": "high_intent",
            "intent_label": "高意向询盘",
            "intent_score": min(99, 80 + len(high_hits) * 6),
            "matched_keywords": high_hits[:4],
            "reply_draft": draft,
        }

    inq_hits = [p for p in INQUIRY_PATTERNS if re.search(p, clean, re.IGNORECASE)]
    if inq_hits:
        draft = f"问到点子上了！核心步骤我都拆成图文清单了，{hook}"
        return {
            "intent": "inquiry",
            "intent_label": "咨询求助",
            "intent_score": 68,
            "matched_keywords": inq_hits[:3],
            "reply_draft": draft,
        }

    return {
        "intent": "engagement",
        "intent_label": "普通互动",
        "intent_score": 35,
        "matched_keywords": [],
        "reply_draft": "感谢认可！后续会持续更新更细的实操拆解，有具体卡点可以直接留言~",
    }


def deconstruct_transcript(
    title: str,
    transcript: str,
    source_url: str = "",
    platform: str = "",
    persona: str = "",
) -> dict[str, Any]:
    """Deconstruct a real Feishu Minutes transcript into a viral script structure."""
    settings = read_json("settings.json")
    persona_str = persona or settings.get("brand_persona") or "实战派 AI 增长顾问"
    clean_text = (transcript or "").strip()
    lines = [ln.strip() for ln in re.split(r"[\n。！？!?]+", clean_text) if ln.strip()]

    # Try LLM first if configured
    llm_raw = call_llm_if_configured(
        (
            f"你是资深短视频编导与增长专家，当前账号人设：{persona_str}。"
            "请严格输出 JSON（不要 markdown 代码块），包含字段："
            "hook_3s(字符串), pain_points(字符串数组), value_body(字符串数组), "
            "cta_conversion(字符串), rewritten_script(完整口播仿写逐字稿字符串), "
            "shot_list(数组，每项含 time, visual, voiceover, subtitle)。"
        ),
        f"原视频标题：{title}\n平台：{platform}\n飞书妙记逐字稿：\n{clean_text[:6000]}",
    )
    if llm_raw:
        try:
            cleaned = re.sub(r"^```(?:json)?|```$", "", llm_raw.strip(), flags=re.MULTILINE).strip()
            parsed = json.loads(cleaned)
            if isinstance(parsed, dict) and parsed.get("rewritten_script"):
                return {
                    "id": new_id("scr"),
                    "title": title or "未命名拆解脚本",
                    "platform": platform or "feishu_minutes",
                    "source_url": source_url,
                    "transcript": clean_text,
                    "hook_3s": parsed.get("hook_3s", ""),
                    "pain_points": parsed.get("pain_points", []),
                    "value_body": parsed.get("value_body", []),
                    "cta_conversion": parsed.get("cta_conversion", ""),
                    "rewritten_script": parsed.get("rewritten_script", ""),
                    "shot_list": parsed.get("shot_list", []),
                    "engine": "llm",
                    "created_at": now_iso(),
                }
        except Exception:
            pass

    # Deterministic real structural extraction from transcript
    total = len(lines)
    hook_3s = "。".join(lines[:2]) if total >= 2 else (lines[0] if lines else title)
    mid_start = min(2, total)
    mid_end = max(mid_start, total - 2)
    body_lines = lines[mid_start:mid_end] if total > 4 else lines[1:]
    cta_line = "。".join(lines[-2:]) if total >= 3 else "评论区扣「资料」领取完整流程"

    pain_points = [ln for ln in body_lines if any(k in ln for k in ["难", "慢", "贵", "痛点", "不会", "没流量", "焦虑", "问题", "坑"])][:4]
    if not pain_points:
        pain_points = body_lines[:2] if body_lines else ["缺乏稳定的内容拆解与转化闭环"]

    value_body = body_lines[:6] if body_lines else [clean_text[:180]]
    rewritten_parts = [
        f"【黄金前3秒钩子】别再盲目拍视频了！今天直接拆解这条爆款逻辑：{hook_3s}。",
        f"【痛点切入】很多人做不出转化，核心卡在：{pain_points[0]}。",
        "【核心干货步骤】" + "；".join(value_body[:4]) + "。",
        f"【转化 CTA】想要这套完整实操流程的，{settings.get('reply_hook_template') or cta_line}。",
    ]
    rewritten_script = "\n\n".join(rewritten_parts)

    shot_list = [
        {"time": "00:00-00:04", "visual": "口播中景强眼神光 + 大字痛点标题弹出", "voiceover": hook_3s, "subtitle": hook_3s[:24]},
        {"time": "00:04-00:15", "visual": "录屏/案例对比画面 + 红色圈注核心痛点", "voiceover": "；".join(pain_points[:2]), "subtitle": pain_points[0][:24] if pain_points else ""},
        {"time": "00:15-00:45", "visual": "分步骤 B-roll 实操演示 + 1/2/3 进度条", "voiceover": "。".join(value_body[:3]), "subtitle": "核心实操步骤拆解"},
        {"time": "00:45-00:55", "visual": "口播近景 + 评论区/置顶指引动效", "voiceover": cta_line, "subtitle": "看置顶/评论区领完整清单"},
    ]

    return {
        "id": new_id("scr"),
        "title": title or "飞书妙记拆解脚本",
        "platform": platform or "feishu_minutes",
        "source_url": source_url,
        "transcript": clean_text,
        "hook_3s": hook_3s,
        "pain_points": pain_points,
        "value_body": value_body,
        "cta_conversion": cta_line,
        "rewritten_script": rewritten_script,
        "shot_list": shot_list,
        "engine": "local_rule",
        "created_at": now_iso(),
    }


def generate_daily_review() -> dict[str, Any]:
    """Generate a real daily review report purely from persisted workspace data."""
    accounts = read_json("accounts.json")
    history = read_json("accounts_history.json")
    viral = read_json("viral_videos.json")
    competitors = read_json("competitors.json")
    comments = read_json("comments.json")
    scripts = read_json("scripts.json")
    jianying_queue = read_json("jianying_queue.json")

    platforms = accounts.get("platforms", {})

    def _cum(entry: dict[str, Any], key: str) -> int:
        return int(((entry.get("cumulative") or {}).get(key)) or entry.get(key) or 0)

    def _period_views(entry: dict[str, Any]) -> int:
        return int(((entry.get("period") or {}).get("views")) or 0)

    total_followers = sum(_cum(p, "followers") for p in platforms.values())
    total_likes = sum(_cum(p, "likes") for p in platforms.values())
    total_views = sum(_period_views(p) for p in platforms.values())
    period_days = sorted({int((p.get("period") or {}).get("days") or 0) for p in platforms.values() if (p.get("period") or {}).get("days")})
    all_suspects = [f"{p.get('name')}: {x}" for p in platforms.values() for x in (p.get("suspects") or [])]
    total_comments = 0
    total_leads = 0

    # Compare against previous snapshot if available
    prev_snapshot = history[-2] if len(history) >= 2 else None
    delta_followers = 0
    delta_views = 0
    if prev_snapshot and prev_snapshot.get("schema") == "v2":
        delta_followers = total_followers - int(prev_snapshot.get("total_followers") or 0)
        delta_views = total_views - int(prev_snapshot.get("total_period_views") or 0)

    high_intent_comments = [c for c in comments if c.get("intent") == "high_intent"]
    replied_comments = [c for c in comments if c.get("reply_status") == "sent"]
    pending_high_intent = [c for c in high_intent_comments if c.get("reply_status") != "sent"]
    queued_edits = [j for j in jianying_queue if j.get("status") in ("queued", "running")]
    done_edits = [j for j in jianying_queue if j.get("status") == "completed"]

    collected_platforms = [p["name"] for p in platforms.values() if p.get("status") == "ok"]
    uncollected_platforms = [p["name"] for p in platforms.values() if p.get("status") != "ok"]

    highlights: list[str] = []
    if collected_platforms:
        win_txt = f"近{period_days[0]}日" if period_days else "周期"
        highlights.append(
            f"已完成 {', '.join(collected_platforms)} 真实数据采集：累计粉丝 {total_followers:,}（较上次 {delta_followers:+}）、累计获赞 {total_likes:,}；{win_txt}播放 {total_views:,}（较上次 {delta_views:+}）。口径已分离，累计与周期不做互相换算。"
        )
        if all_suspects:
            highlights.append("⚠ 口径告警：" + "；".join(all_suspects) + "。相关指标已标记，请勿直接用于考核。")
    else:
        highlights.append("今日尚未完成平台创作者后台采集，请先在「账号总览」点击采集真实数据。")

    highlights.append(
        f"线索漏斗：已沉淀同行爆款 {len(viral)} 条、对标博主 {len(competitors)} 位、妙记拆解脚本 {len(scripts)} 份；"
        f"累计采集评论 {len(comments)} 条，其中高意向询盘 {len(high_intent_comments)} 条，已自动回复 {len(replied_comments)} 条。"
    )
    highlights.append(
        f"剪映 MCP 产出：已完成成片 {len(done_edits)} 条，队列待剪/剪辑中 {len(queued_edits)} 条。"
    )

    actions: list[str] = []
    if uncollected_platforms:
        actions.append(f"在 Ego Lite 中确认 {', '.join(uncollected_platforms)} 登录态并补采后台数据。")
    if pending_high_intent:
        actions.append(f"优先处理 {len(pending_high_intent)} 条尚未回复的高意向询盘评论，立即在「评论采集 & 自动回复」中触发 EGO 回复。")
    if viral and not scripts:
        actions.append("从已采集的同行爆款中挑选 Top 2 送入「飞书妙记拆解」，生成今日仿写口播稿。")
    if scripts and not jianying_queue:
        actions.append("将已拆解脚本一键派发至「剪映 MCP」自动生成粗剪工程。")
    if not actions:
        actions.append("保持当前日更与评论截流节奏，明日重点复测高赞爆款同款前 3 秒钩子。")

    summary_md = (
        f"### 每日自动复盘（{now_iso()[:10]}）\n\n"
        + "\n".join(f"- {h}" for h in highlights)
        + "\n\n#### 明日可执行动作\n"
        + "\n".join(f"{i+1}. {a}" for i, a in enumerate(actions))
    )

    # Optional LLM enhancement using strictly real aggregated numbers
    llm_review = call_llm_if_configured(
        "你是短视频内容增长总监。请根据提供的真实数据快照，输出一份简洁、犀利、可落地的每日复盘（Markdown 格式，包含：核心结论、转化瓶颈、明日 3 个具体动作）。严禁编造不存在的数据。",
        json.dumps(
            {
                "date": now_iso()[:10],
                "platforms": platforms,
                "delta_followers": delta_followers,
                "delta_views": delta_views,
                "cumulative_followers": total_followers,
                "cumulative_likes": total_likes,
                "period_views": total_views,
                "period_days": period_days,
                "suspects": all_suspects,
                "viral_count": len(viral),
                "top_viral_titles": [v.get("title") for v in viral[:5]],
                "competitors_count": len(competitors),
                "comments_total": len(comments),
                "high_intent_count": len(high_intent_comments),
                "replied_count": len(replied_comments),
                "scripts_count": len(scripts),
                "jianying_done": len(done_edits),
                "jianying_queued": len(queued_edits),
            },
            ensure_ascii=False,
        ),
    )
    if llm_review:
        summary_md = llm_review

    review = {
        "id": new_id("rev"),
        "date": now_iso()[:10],
        "created_at": now_iso(),
        "metrics": {
            "total_followers": total_followers,
            "delta_followers": delta_followers,
            "total_views": total_views,
            "period_days": period_days,
            "delta_views": delta_views,
            "total_likes": total_likes,
            "suspects": all_suspects,
            "total_comments": total_comments,
            "total_leads": total_leads,
            "viral_count": len(viral),
            "high_intent_comments": len(high_intent_comments),
            "replied_comments": len(replied_comments),
            "jianying_completed": len(done_edits),
        },
        "highlights": highlights,
        "actions": actions,
        "summary_md": summary_md,
        "engine": "llm" if llm_review else "local_rule",
    }

    reviews = read_json("reviews.json")
    # 同一天重复生成时覆盖旧报告，避免叠加多条
    reviews = [r for r in reviews if r.get("date") != review["date"]]
    reviews.insert(0, review)
    write_json("reviews.json", reviews[:60])
    return review
