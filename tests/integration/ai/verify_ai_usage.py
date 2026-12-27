"""Fake the HTTP provider, exercising the actual JSON, SSE and image transports."""
import json
from dataclasses import replace
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch
from urllib.request import OpenerDirector

from fastapi import HTTPException
from PIL import Image

from atlas.admin.operations import Monitor, bind_monitor, current_monitor
from atlas.ai import settings as ai_settings
from atlas.ai import vision


def reply(text, usage=None):
    return BytesIO(json.dumps({"choices": [{"message": {"content": text}}], "usage": usage}).encode())


def stream(done=True):
    result = BytesIO(
        b'data: {"choices":[{"delta":{"content":"Hi"}}],"usage":{"prompt_tokens":9}}\n\n'
        b'data: {"choices":[],"usage":{"prompt_tokens":10,"completion_tokens":3,'
        b'"prompt_tokens_details":{"cached_tokens":4}}}\n\n'
        + (b'data: [DONE]\n\n' if done else b'')
    )
    result.headers = {"Content-Type": "text/event-stream"}
    return result


def fails(cfg, payload, status):
    try:
        ai_settings.request_chat(cfg, payload)
    except HTTPException as exc:
        assert exc.status_code == status
    else:
        raise AssertionError("Failed request was reported as successful")


cfg = ai_settings.Config("test-model", ai_settings.DEFAULT_TEXT, "private-key", True, "env")
body = {"messages": [{"role": "user", "content": "private question"}]}
with TemporaryDirectory() as root, patch.object(OpenerDirector, "open") as send:
    path = Path(root) / "stats.sqlite3"
    with bind_monitor(Monitor(path)):
        fails(replace(cfg, enabled=False), body, 409)
        send.assert_not_called()
        send.return_value = reply("private answer", {
            "prompt_tokens": 11, "completion_tokens": 5, "prompt_cache_hit_tokens": 0,
        })
        assert ai_settings.request_chat(cfg, body) == "private answer"
        send.return_value = reply("no usage")
        assert ai_settings.request_chat(cfg, body) == "no usage"
        events = []
        handle = ai_settings.live_events.set(events.append)
        try:
            payload = dict(body, tools=[{}])
            send.return_value = stream()
            assert ai_settings.request_chat(cfg, payload) == "Hi"
            assert json.loads(send.call_args.args[0].data)["stream_options"]["include_usage"]
            assert events == [{"delta": "Hi"}]
            send.return_value = stream(done=False)
            fails(cfg, payload, 502)
        finally:
            ai_settings.live_events.reset(handle)

        image = Image.new("RGB", (32, 32))
        send.return_value = reply('{"observation":"test"}', {"input_tokens": 4, "output_tokens": 6})
        assert vision.model(image, "private image question", None, cfg)[0] == "test"
        send.return_value = reply('{"markers":[]}', {"prompt_tokens": True, "completion_tokens": -1})
        assert vision._analyze_video_frames_online([(0, image)], {}, cfg) == []
        send.return_value = reply('{"ok":true}')
        ai_settings.probe(cfg, "text")
        send.side_effect = TimeoutError("private failure")
        fails(cfg, body, 504)
        send.side_effect = None
        send.return_value = reply("redacted")
        ai_settings.request_chat(replace(cfg, model=cfg.key), body)
        gemini_cfg = replace(cfg, url=ai_settings.GEMINI_TEXT_URL, model="gemini-3.5-flash-lite")
        assert "generativelanguage.googleapis.com" in ai_settings.HOSTS
        events = []
        handle = ai_settings.live_events.set(events.append)
        try:
            send.return_value = stream()
            assert ai_settings.request_chat(gemini_cfg, dict(body, tools=[{}])) == "Hi"
            assert json.loads(send.call_args.args[0].data)["stream_options"]["include_usage"] is True
        finally:
            ai_settings.live_events.reset(handle)
        current_monitor().flush()

    assert current_monitor() is None
    snapshot = Monitor(path).snapshot("usage", 1)
    assert snapshot["total"]["calls"] == send.call_count == 10
    rows = {row["detail"]: row for row in snapshot["items"] if row["label"] == cfg.model}
    gemini_rows = {row["detail"]: row for row in snapshot["items"] if row["label"] == gemini_cfg.model}
    assert gemini_rows["对话"]["input_tokens"] == 10 and gemini_rows["对话"]["output_tokens"] == 3
    assert set(rows) == {"对话", "图片识别", "视频识别", "连接测试"}
    chat = rows["对话"]
    assert (chat["calls"], chat["failed"], chat["input_known"], chat["cached_known"]) == (5, 2, 3, 3)
    assert (chat["input_tokens"], chat["output_tokens"], chat["cached_tokens"]) == (31, 11, 8)
    assert rows["图片识别"]["input_tokens"] == 4 and rows["图片识别"]["output_tokens"] == 6
    assert rows["视频识别"]["input_tokens"] is rows["视频识别"]["output_tokens"] is None
    assert rows["连接测试"]["input_tokens"] is None and chat["mean_ms"] >= 0
    for secret in ("private", cfg.url, "data:image", "redacted"):
        assert secret.encode() not in path.read_bytes() and secret not in json.dumps(snapshot)

    broken = Mock()
    broken.record_ai.side_effect = RuntimeError()
    with bind_monitor(broken):
        send.return_value = reply("still delivered")
        assert ai_settings.request_chat(cfg, body) == "still delivered"
        broken.record_ai.assert_called_once()

print("AI usage verified across JSON, SSE, vision, provider failures and missing counters.")
