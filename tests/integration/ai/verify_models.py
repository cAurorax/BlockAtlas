"""Isolated AI settings verification: no provider requests or paid credentials."""

import io
import json
import os
import secrets
import tempfile
import urllib.request
from unittest.mock import patch

from fastapi.testclient import TestClient

with (
    tempfile.TemporaryDirectory() as folder,
    patch.dict(
        os.environ,
        {
            k: ""
            for k in (
                "ATLAS_VISION_URL",
                "ATLAS_VISION_MODEL",
                "ATLAS_VISION_KEY",
                "DEEPSEEK_API_KEY",
                "DEEPSEEK_MODEL",
            )
        },
    ),
):
    os.environ["ATLAS_DATA"] = folder
    from atlas.ai import settings as ai_settings
    from scripts.seed import app, seed

    seed()
    admin, player = TestClient(app), TestClient(app)
    for client, usr, pw in [(admin, "admin", "Admin123!"), (player, "alice", "Alice123!")]:
        assert client.post("/api/auth/login", json={"username": usr, "password": pw}).is_success
    base = "/api/admin/ai"

    def read(r):
        assert r.is_success, r.status_code
        return r.json()

    assert player.get(base).status_code == 403
    assert player.delete(base + "/text").status_code == 403
    assert admin.post(base + "/vision/test").status_code == 409
    key = secrets.token_urlsafe(24)
    settings = {"enabled": True, "model": "fixture-model", "url": ai_settings.DEFAULT_TEXT, "key": key}
    if os.name != "nt":
        assert admin.post(base + "/text", json=settings).status_code == 422
        os.environ.update(DEEPSEEK_API_KEY=key, DEEPSEEK_MODEL="fixture-model")
        settings["key"] = ""
    with patch.object(
        urllib.request.OpenerDirector,
        "open",
        side_effect=AssertionError("Saving must never contact a provider"),
    ):
        saved = read(admin.post(base + "/text", json=settings))
        assert saved["enabled"] and saved["has_key"] and key not in str(saved)
    db = app.state.db
    with db.connect() as c:
        blob = c.execute("SELECT secret FROM ai_settings WHERE kind='text'").fetchone()[0]
        if os.name == "nt":
            assert blob and key.encode() not in blob
    assert read(player.get("/api/ai/status"))["text"] == {
        "enabled": True,
        "model": "fixture-model",
        "supports_images": False,
    }
    assert read(player.get("/api/pack"))["online"]
    assert key not in admin.get(base).text and key not in admin.get("/api/admin/audit").text
    assert (
        admin.post(
            base + "/text", json={**settings, "url": "https://api.openai.com/v1/chat/completions", "key": ""}
        ).status_code
        == 422
    )
    read(admin.post(base + "/text", json={**settings, "model": "fixture-renamed", "key": ""}))
    calls = []

    def fixture(req, timeout):
        body = json.loads(req.data)
        assert req.get_header("Authorization") == "Bearer " + key
        calls.append(body)
        if body["messages"][0]["role"] == "system":
            reply = json.dumps({"ops": [["add", "jei"]]})
        elif isinstance(body["messages"][0]["content"], list):
            reply = "red"
        else:
            reply = '{"ok":true}'
        return io.BytesIO(json.dumps({"choices": [{"message": {"content": reply}}]}).encode())

    with patch.object(urllib.request.OpenerDirector, "open", side_effect=fixture):
        read(admin.post(base + "/text/test"))
        state = read(player.post("/api/pack/action", json={"op": "chat", "value": "添加配方查询"}))
        assert "jei" not in state["mods"] and calls[-1]["model"] == "fixture-renamed"
        assert state["messages"][-1][4]["plan"]["mods"]["added"] == ["jei"]
        if os.name == "nt":
            assert admin.post(base + "/vision", json=settings).status_code == 410
            read(admin.post(base + "/text", json={**settings, "key": "", "supports_images": True}))
            read(admin.post(base + "/text/test"))
            assert calls[-1]["messages"][0]["content"][1]["type"] == "image_url"
    custom = {
        **settings,
        "key": "",
        "auth_type": "x-api-key",
        "extra_body": {"temperature": 0.2, "thinking": {"type": "disabled"}},
        "response_path": "$.result[0].reply",
        "stream_path": "result.0.chunk",
    }
    saved = read(admin.post(base + "/text", json=custom))
    assert saved["response_path"] == "result.0.reply" and saved["auth_type"] == "x-api-key"
    assert "extra_body" not in read(player.get("/api/me/ai"))["text"]
    for value in [
        {"extra_body": {"tools": []}},
        {"extra_body": {"nested": {"apiKey": key}}},
        {"stream_path": "token..text"},
        {"response_path": "bad()"},
    ]:
        blocked = admin.post(base + "/text", json={**custom, **value})
        assert blocked.status_code == 422 and key not in blocked.text
    cfg = ai_settings.config(db, "text")

    def provider(req, timeout):
        assert req.get_header("X-api-key") == key and not req.get_header("Authorization")
        payload = json.loads(req.data)
        assert payload["temperature"] == 0.2 and payload["model"] == cfg.model
        if payload.get("stream"):
            result = io.BytesIO(
                b'data: {"result":[{"chunk":"a"}]}\n\ndata: {"result":[{"chunk":"b"}]}\n\ndata: [DONE]\n'
            )
            result.headers = {"Content-Type": "text/event-stream"}
            return result
        return io.BytesIO(b'{"result":[{"reply":"custom reply"}]}')

    with patch.object(urllib.request.OpenerDirector, "open", side_effect=provider):
        assert ai_settings.request_chat(cfg, {"messages": []}) == "custom reply"
        events = []
        handle = ai_settings.live_events.set(events.append)
        try:
            assert ai_settings.request_chat(cfg, {"messages": [], "tools": [{}]}) == "ab"
            assert events == [{"delta": "a"}, {"delta": "b"}]
        finally:
            ai_settings.live_events.reset(handle)
    read(admin.post(base + "/text", json={**settings, "enabled": False, "key": ""}))
    assert not read(player.get("/api/pack"))["online"]
    assert read(admin.delete(base + "/text"))["source"] in ("env", "none")

    # Gemini probe reliability: thinking-token headroom and single-element JSON array unwrapping.
    gemini_cfg = ai_settings.Config(
        "gemini-3.5-flash",
        ai_settings.GEMINI_TEXT_URL,
        key,
        True,
        "env",
        options=ai_settings.ModelOptions(supports_images=True),
    )
    non_gemini_cfg = ai_settings.Config(
        "fixture-model",
        ai_settings.DEFAULT_TEXT,
        key,
        True,
        "env",
        options=ai_settings.ModelOptions(supports_images=True),
    )
    seen_max_tokens = []

    def probe_reply(content):
        def _open(req, timeout):
            seen_max_tokens.append(json.loads(req.data)["max_tokens"])
            return io.BytesIO(json.dumps({"choices": [{"message": {"content": content}}]}).encode())

        return _open

    with patch.object(urllib.request.OpenerDirector, "open", side_effect=probe_reply('[{"ok":true}]')):
        ai_settings.probe(gemini_cfg, "text")
    with patch.object(urllib.request.OpenerDirector, "open", side_effect=probe_reply("red")):
        ai_settings.probe(gemini_cfg, "vision")
    with patch.object(urllib.request.OpenerDirector, "open", side_effect=probe_reply('{"ok":true}')):
        ai_settings.probe(non_gemini_cfg, "text")
    with patch.object(urllib.request.OpenerDirector, "open", side_effect=probe_reply("red")):
        ai_settings.probe(non_gemini_cfg, "vision")
    assert seen_max_tokens == [2048, 2048, 128, 256], seen_max_tokens

    from fastapi import HTTPException

    for bad in ('[{"ok":false}]', '[{"ok":true},{"ok":true}]', "[]", "[null]", '"ok"', '{"ok":"true"}'):
        with patch.object(urllib.request.OpenerDirector, "open", side_effect=probe_reply(bad)):
            try:
                ai_settings.probe(gemini_cfg, "text")
            except HTTPException as exc:
                assert exc.status_code == 502 and exc.detail == "模型有响应，但未通过 JSON 输出测试。"
            else:
                raise AssertionError(f"Expected 502 for {bad}")
    print(
        "PASS role boundaries, encrypted save, no provider call on save, hot settings, redaction, credential rotation guard, independent probes, real pack route with fixture transport, disable/reset."
    )
