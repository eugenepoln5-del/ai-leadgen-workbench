"""Real Jianying MCP task queue & dispatch protocol (strictly aligned with jianying-create SKILL)."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

from .store import new_id, now_iso, read_json, write_json

LogFn = Callable[[str, str], None]


def _normalize_attachments(raw_paths: list[str] | str | None) -> list[dict[str, str]]:
    if not raw_paths:
        return []
    if isinstance(raw_paths, str):
        items = [line.strip() for line in raw_paths.replace(";", "\n").splitlines() if line.strip()]
    else:
        items = [str(p).strip() for p in raw_paths if str(p).strip()]

    attachments: list[dict[str, str]] = []
    for raw in items[:10]:
        p = Path(raw).expanduser()
        attachments.append({"path": str(p.resolve()) if p.is_absolute() else str(p)})
    return attachments


def enqueue_jianying_task(
    title: str,
    user_request: str,
    kind: str = "editor",
    script_id: str = "",
    attachments_raw: list[str] | str | None = None,
    creative_suggestions: str = "",
    log: LogFn | None = None,
) -> dict[str, Any]:
    """Create a real Jianying MCP job in data/jianying_queue.json ready for WorkBuddy/豆包工作."""
    req_text = (user_request or "").strip()
    if not req_text:
        raise ValueError("剪映剪辑要求（user_request）不能为空")

    mcp_kind = "hub" if kind == "hub" else "editor"
    attachments = _normalize_attachments(attachments_raw)

    # Keep payload concise (<3000 chars per jianying-create SKILL)
    trimmed_req = req_text[:2600]
    trimmed_suggestions = (creative_suggestions or "").strip()[:300]

    mcp_payload: dict[str, Any] = {
        "tool": "create_and_submit_task",
        "arguments": {
            "kind": mcp_kind,
            "skillVersion": "1.0.0",
            "user_request": trimmed_req,
            "attachments": attachments,
        },
    }
    if trimmed_suggestions:
        mcp_payload["arguments"]["creative_suggestions"] = trimmed_suggestions

    item_id = new_id("jy")
    agent_prompt = (
        f"请立即调用本地剪映 MCP 执行自媒体宣传部待剪辑任务（任务ID: {item_id}）：\n"
        f"1. 确认在「本地电脑」环境，调用 `create_and_submit_task`，参数 `kind: \"{mcp_kind}\"`、`skillVersion: \"1.0.0\"`。\n"
        f"2. `user_request` 原样传入：\n{trimmed_req}\n"
        + (f"3. `attachments` 传入本机绝对路径：{attachments}\n" if attachments else "")
        + f"4. 拿到剪映返回的 taskId / projectId 及终态结果后，调用 POST http://127.0.0.1:8765/api/jianying/update 回写状态（id=\"{item_id}\"）。"
    )

    record = {
        "id": item_id,
        "title": (title or "自动剪辑任务").strip(),
        "script_id": script_id,
        "kind": mcp_kind,
        "user_request": trimmed_req,
        "attachments": attachments,
        "creative_suggestions": trimmed_suggestions,
        "mcp_payload": mcp_payload,
        "agent_dispatch_prompt": agent_prompt,
        "status": "queued",
        "jianying_task_id": "",
        "project_id": "",
        "output_path": "",
        "preview_url": "",
        "error": "",
        "created_at": now_iso(),
        "updated_at": now_iso(),
    }

    queue = read_json("jianying_queue.json")
    queue.insert(0, record)
    write_json("jianying_queue.json", queue[:100])

    if log:
        log("success", f"已创建剪映 MCP 剪辑任务「{record['title']}」（kind={mcp_kind}，ID={item_id}），等待宿主 Agent 派发执行")
    return record


def update_jianying_task(item_id: str, updates: dict[str, Any], log: LogFn | None = None) -> dict[str, Any]:
    """Update real Jianying MCP task progress/results from host Agent callback."""
    queue = read_json("jianying_queue.json")
    for item in queue:
        if item.get("id") == item_id:
            for field in ("status", "jianying_task_id", "project_id", "output_path", "preview_url", "error"):
                if field in updates and updates[field] is not None:
                    item[field] = updates[field]
            item["updated_at"] = now_iso()
            write_json("jianying_queue.json", queue)
            if log:
                log("info", f"剪映 MCP 任务 {item_id} 状态更新为：{item['status']}")
            return item
    raise KeyError(f"未找到剪映任务 ID：{item_id}")
