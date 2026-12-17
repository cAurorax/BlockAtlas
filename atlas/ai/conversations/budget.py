"""Shared per-turn limits for vision, planning, retries and candidate ranking."""

import json
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from time import monotonic

from fastapi import HTTPException

from atlas.ai.limits import MAX_ESTIMATED_TOKENS, MAX_MODEL_CALLS, MAX_OUTPUT_TOKENS, TURN_SECONDS

TIMEOUT_MESSAGE = "本轮已达等待上限，请缩小范围后重试。草稿未修改。"


@dataclass
class Budget:
    deadline: float
    remaining: int = MAX_ESTIMATED_TOKENS
    calls: int = 0


_current = ContextVar("assistant_budget", default=None)


@contextmanager
def turn_budget():
    token = _current.set(Budget(monotonic() + TURN_SECONDS))
    try:
        yield
    finally:
        _current.reset(token)


def check():
    budget = _current.get()
    if budget and budget.deadline <= monotonic():
        raise HTTPException(504, TIMEOUT_MESSAGE)


def _estimate(body):
    # Provider tokenizers differ. Count UTF-8 text and one tile allowance per
    # compressed attachment, never its base64 transport representation.
    messages = []
    images = 0
    for message in body.get("messages", []):
        content = message.get("content")
        if isinstance(content, list):
            parts = [part for part in content if part.get("type") != "image_url"]
            images += len(content) - len(parts)
            message = {**message, "content": parts}
        messages.append(message)
    data = json.dumps({**body, "messages": messages}, ensure_ascii=False).encode()
    return (len(data) + 2) // 3 + images * 1500


def reserve(body, timeout):
    budget = _current.get()
    if not budget:
        return body, timeout
    check()
    name = "max_completion_tokens" if "max_completion_tokens" in body else "max_tokens"
    requested = body.get(name)
    limit = min(requested, MAX_OUTPUT_TOKENS) if type(requested) is int and requested > 0 else MAX_OUTPUT_TOKENS
    cost = _estimate(body) + limit
    if cost > budget.remaining or budget.calls >= MAX_MODEL_CALLS:
        raise HTTPException(422, "本轮已达到模型调用或上下文预算，请缩小范围后继续。草稿未修改。")
    budget.remaining -= cost
    budget.calls += 1
    body = {**body, name: limit}
    if name == "max_completion_tokens":
        body.pop("max_tokens", None)
    return body, min(timeout, max(1, int(budget.deadline - monotonic())))
