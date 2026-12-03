"""Human-readable labels for stages streamed during log diagnosis."""
from __future__ import annotations

import json


def stage_text(stage: str, payload=None) -> str:
    """Label one analysis stage for the SSE stream."""
    if stage == "round1":
        return "正在请求模型（第 1 轮）…"
    if stage == "queries":
        return f"模型请求补充查看：{json.dumps(payload, ensure_ascii=False)[:200]}"
    if stage == "round2":
        return "正在请求模型（第 2 轮）…"
    if stage == "fallback":
        return "第二轮保留第一轮结论"
    return stage
