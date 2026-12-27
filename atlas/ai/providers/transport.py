"""OpenAI-compatible transport. No dependency on profile storage or routes."""

import json
import urllib.error
import urllib.request
from contextvars import ContextVar
from urllib.parse import urlsplit

from fastapi import HTTPException

from atlas.ai import usage as ai_usage
from atlas.ai.conversations import budget
from atlas.ai.conversations import turns as chat_turns

from . import registry as providers

MAX_RESPONSE_BYTES = 2_000_000
DEFAULT_RESPONSE = "choices.0.message.content"
DEFAULT_STREAM = "choices.0.delta.content"


def content_at(data, path):
    for name in path.split("."):
        if isinstance(data, list) and name.isdigit():
            index = int(name)
            data = data[index] if index < len(data) else None
        elif isinstance(data, dict):
            data = data.get(name)
        else:
            return None
    return data


live_events = ContextVar("workbench_events", default=None)


def read_deltas(response, emit, path=DEFAULT_STREAM, *, usage=None):
    """Forward only visible text. Tool arguments are validated after completion."""
    parts, calls, size = [], {}, 0
    private, ids, extras = [], {}, {}
    id_slots, last_slot, next_slot = {}, None, 0
    for raw in response:
        chat_turns.check()
        size += len(raw)
        if size > MAX_RESPONSE_BYTES:
            raise ValueError()
        if not raw.startswith(b"data:"):
            continue
        line = raw[5:].strip()
        if line == b"[DONE]":
            break
        packet = json.loads(line)
        if usage is not None:
            usage.observe(packet.get("usage"))
        if "error" in packet:
            raise ValueError()
        choice = (packet.get("choices") or [{}])[0]
        if choice.get("finish_reason") in ("length", "content_filter"):
            raise ValueError()
        delta = choice.get("delta") or {}
        if delta.get("reasoning_content"):
            private.append(delta["reasoning_content"])
        text = content_at(packet, path)
        if text:
            if not isinstance(text, str):
                raise ValueError()
            parts.append(text)
            emit({"delta": text})
        for tool in delta.get("tool_calls") or []:
            call_id = tool.get("id")
            raw_index = tool.get("index")
            fn_delta = tool.get("function") or {}
            if raw_index is not None and not (call_id and raw_index in ids and ids[raw_index] != call_id):
                index = raw_index
            elif call_id and call_id in id_slots:
                index = id_slots[call_id]
            elif raw_index is None and not call_id and last_slot is not None and not fn_delta.get("name"):
                index = last_slot
            else:
                while next_slot in calls:
                    next_slot += 1
                index = next_slot
                next_slot += 1
            last_slot = index
            if call_id:
                ids[index] = call_id
                id_slots[call_id] = index
            if tool.get("extra_content") is not None:
                extras[index] = tool["extra_content"]
            fn = calls.setdefault(index, {"name": "", "arguments": ""})
            for key in fn:
                fn[key] += fn_delta.get(key) or ""
    else:
        raise ValueError()
    if calls:
        emit(
            {
                "status": "正在检索并核对候选…"
                if any(fn["name"] in ("recommend", "recommend_shaders", "next_batch") for fn in calls.values())
                else "正在调用工具…"
            }
        )
    if not parts and not calls:
        raise ValueError()
    result = {
        "content": "".join(parts),
        "tool_calls": [
            {
                "function": fn,
                **({"id": ids[i]} if i in ids else {}),
                **({"extra_content": extras[i]} if i in extras else {}),
            }
            for i, fn in calls.items()
        ],
    }
    if private and calls:
        result["reasoning_content"] = "".join(private)
    return result


def request_message(cfg, payload, timeout=30):
    chat_turns.check()
    if not cfg.enabled:
        raise HTTPException(409, "请先保存并启用此模型。")
    emit = live_events.get() if payload.get("tools") else None
    if emit:
        payload = {**payload, "stream": True}
        if cfg.url == providers.GO.url or urlsplit(cfg.url).hostname in providers.HOSTS:
            payload.setdefault("stream_options", {"include_usage": True})
    opts = cfg.options
    headers = {"Content-Type": "application/json", **providers.auth_headers(cfg.url, cfg.key, opts.auth_type)}
    body, timeout = budget.reserve({**payload, **opts.extra_body, "model": cfg.model}, timeout)
    req = urllib.request.Request(cfg.url, data=json.dumps(body).encode(), headers=headers)
    with ai_usage.measure(cfg) as usage:
        return _send_message(req, timeout, emit, opts, usage)


def _send_message(req, timeout, emit, opts, usage):
    try:
        with urllib.request.build_opener(providers.NoRedirect()).open(req, timeout=timeout) as response:
            if emit and "text/event-stream" in response.headers.get("Content-Type", ""):
                return read_deltas(response, emit, opts.stream_path, usage=usage)
            data = response.read(MAX_RESPONSE_BYTES + 1)
            chat_turns.check()
        if len(data) > MAX_RESPONSE_BYTES:
            raise ValueError()
        packet = json.loads(data)
        if isinstance(packet, dict):
            usage.observe(packet.get("usage"))
        if not isinstance(packet, dict) or "error" in packet:
            raise ValueError()
        message = (packet.get("choices") or [{}])[0].get("message") or {}
        text = content_at(packet, opts.response_path)
        if not isinstance(text, str) and not message.get("tool_calls"):
            raise HTTPException(502, "未在配置的响应路径中找到文本，请检查响应正文路径。")
        return {**message, "content": text if isinstance(text, str) else ""}
    except urllib.error.HTTPError as e:
        reasons = {
            400: "请求格式或模型能力不匹配",
            401: "密钥未通过认证",
            403: "账号无权使用此模型",
            404: "地址或模型不存在",
            429: "额度不足或调用过于频繁",
        }
        raise HTTPException(502, f"服务商返回 {e.code}：{reasons.get(e.code, '未成功完成请求')}。") from None
    except OSError as exc:
        if isinstance(getattr(exc, "reason", exc), TimeoutError):
            raise HTTPException(
                504, f"模型服务连续 {timeout} 秒未响应，请稍后重试或切换模型。"
            ) from None
        raise HTTPException(502, "无法连接模型服务，请检查网络和服务地址后重试。") from None
    except (ValueError, TypeError, KeyError, IndexError, AttributeError):
        raise HTTPException(502, "模型服务返回了无法解析的数据，请重试或检查接口格式。") from None
