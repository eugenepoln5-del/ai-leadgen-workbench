"""Real JSON persistence layer for AI LeadGen Workbench (zero mock data)."""

from __future__ import annotations

import json
import os
import threading
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

BASE_DIR = Path(__file__).resolve().parent.parent

# 数据目录可在安装到 Agent Skill 目录后用环境变量指到用户可写位置：
#   export LEADGEN_DATA_DIR="$HOME/Library/Application Support/ai-media-dept/data"
_DATA_ENV = os.environ.get("LEADGEN_DATA_DIR")
if _DATA_ENV:
    DATA_DIR = Path(_DATA_ENV).expanduser().resolve()
    OUTPUTS_DIR = Path(os.environ.get("LEADGEN_OUTPUTS_DIR") or (DATA_DIR.parent / "outputs")).expanduser()
else:
    DATA_DIR = BASE_DIR / "data"
    OUTPUTS_DIR = BASE_DIR / "outputs"

_LOCK = threading.RLock()

DEFAULTS: dict[str, Any] = {
    "accounts.json": {
        "schema": "v2-cumulative-period",
        "updated_at": None,
        "platforms": {
            "douyin": {
                "name": "抖音",
                "status": "not_collected",
                "cumulative": {"following": None, "followers": None, "likes": None, "views": None},
                "period": {"days": None, "start": "", "end": "", "views": None, "likes": None},
                "metrics_meta": {},
                "suspects": [],
                "nickname": "",
                "followers": 0,
                "views": 0,
                "likes": 0,
                "comments": 0,
                "leads": 0,
                "updated_at": None,
                "note": "尚未采集，请点击「采集四平台账号数据」",
            },
            "xiaohongshu": {
                "name": "小红书",
                "status": "not_collected",
                "cumulative": {"following": None, "followers": None, "likes": None, "views": None},
                "period": {"days": None, "start": "", "end": "", "views": None, "likes": None},
                "metrics_meta": {},
                "suspects": [],
                "nickname": "",
                "followers": 0,
                "views": 0,
                "likes": 0,
                "comments": 0,
                "leads": 0,
                "updated_at": None,
                "note": "尚未采集，请点击「采集四平台账号数据」",
            },
            "kuaishou": {
                "name": "快手",
                "status": "not_collected",
                "cumulative": {"following": None, "followers": None, "likes": None, "views": None},
                "period": {"days": None, "start": "", "end": "", "views": None, "likes": None},
                "metrics_meta": {},
                "suspects": [],
                "nickname": "",
                "followers": 0,
                "views": 0,
                "likes": 0,
                "comments": 0,
                "leads": 0,
                "updated_at": None,
                "note": "尚未采集，请点击「采集四平台账号数据」",
            },
            "bilibili": {
                "name": "B站",
                "status": "not_collected",
                "cumulative": {"following": None, "followers": None, "likes": None, "views": None},
                "period": {"days": None, "start": "", "end": "", "views": None, "likes": None},
                "metrics_meta": {},
                "suspects": [],
                "nickname": "",
                "followers": 0,
                "views": 0,
                "likes": 0,
                "comments": 0,
                "leads": 0,
                "updated_at": None,
                "note": "尚未采集，请点击「采集四平台账号数据」",
            },
        },
    },
    "accounts_history.json": [],
    "viral_videos.json": [],
    "competitors.json": [],
    "scripts.json": [],
    "comments.json": [],
    "reviews.json": [],
    "jianying_queue.json": [],
    "settings.json": {
        "llm_base_url": "",
        "llm_api_key": "",
        "llm_model": "",
        "feishu_minutes_url": "https://meetings.feishu.cn/minutes/home",
        "brand_persona": "实战派 AI 增长顾问，说话直接、干货密集、无废话",
        "reply_min_delay_sec": 15,
        "reply_max_delay_sec": 45,
        "reply_hourly_limit": 20,
        "reply_banned_words": ["加微信", "V信", "转账", "刷单", "包过"],
        "reply_hook_template": "已整理好完整实操清单，点我头像看置顶/后台发「资料」直接领",
        "pipeline_schedule": {
            "enabled": False,
            "daily_review_time": "21:00",
            "daily_collect_time": "09:00",
            "keywords": [],
            "platforms": ["douyin", "xiaohongshu", "kuaishou", "bilibili"],
            "auto_feishu_top_n": 1,
            "auto_reply_high_intent": False,
            "auto_enqueue_jianying": True,
        },
    },
}


def now_iso() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:10]}"


def ensure_data_dir() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)
    with _LOCK:
        for filename, default_value in DEFAULTS.items():
            path = DATA_DIR / filename
            if not path.exists():
                _write_json_unlocked(path, default_value)


def _write_json_unlocked(path: Path, data: Any) -> None:
    tmp_path = path.with_suffix(path.suffix + ".tmp")
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp_path, path)


def read_json(filename: str) -> Any:
    ensure_data_dir()
    path = DATA_DIR / filename
    with _LOCK:
        if not path.exists():
            default_value = DEFAULTS.get(filename, {})
            _write_json_unlocked(path, default_value)
            return json.loads(json.dumps(default_value))
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)


def write_json(filename: str, data: Any) -> None:
    ensure_data_dir()
    path = DATA_DIR / filename
    with _LOCK:
        _write_json_unlocked(path, data)


def get_full_state() -> dict[str, Any]:
    ensure_data_dir()
    settings = read_json("settings.json")
    # Mask API key when sending to frontend
    safe_settings = dict(settings)
    if safe_settings.get("llm_api_key"):
        key = str(safe_settings["llm_api_key"])
        safe_settings["llm_api_key_masked"] = (
            key[:4] + "..." + key[-4:] if len(key) > 8 else "****"
        )
    else:
        safe_settings["llm_api_key_masked"] = ""
    return {
        "accounts": read_json("accounts.json"),
        "accounts_history": read_json("accounts_history.json")[-30:],
        "viral_videos": read_json("viral_videos.json"),
        "competitors": read_json("competitors.json"),
        "scripts": read_json("scripts.json"),
        "comments": read_json("comments.json"),
        "reviews": read_json("reviews.json"),
        "jianying_queue": read_json("jianying_queue.json"),
        "settings": safe_settings,
        "server_time": now_iso(),
    }
