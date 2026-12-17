"""Exercise the provider registry, directory transport and per-owner encrypted slots."""
import io
import json
import os
import secrets
import tempfile
import urllib.error
from unittest.mock import patch

from fastapi.testclient import TestClient


def run():
    shared, first, second, replacement = (secrets.token_urlsafe(24) for _ in range(4))
    with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, {
        "ATLAS_DATA": folder, "DEEPSEEK_MODEL": "community", "DEEPSEEK_API_KEY": shared,
        "GEMINI_API_KEY": "", "GEMINI_MODEL": "",
    }):
        from atlas.ai import settings as ai_settings
        from atlas.ai.providers import registry as registry
        from scripts.seed import app, seed
        seed()

        def account(name, password):
            client = TestClient(app)
            assert client.post("/api/auth/login", json={"username": name, "password": password}).is_success
            return client

        def check(response, status=200):
            assert response.status_code == status, response.status_code
            assert all(value not in response.text for value in (shared, first, second, replacement))
            return response.json()

        admin = account("admin", "Admin123!")
        alice = account("alice", "Alice123!")
        bob = account("bob", "Bob12345!")
        me = "/api/me/ai/providers"
        staff = "/api/admin/ai/providers"
        ds = "/deepseek/models"
        save = "/api/me/ai/text"
        admin_save = "/api/admin/ai/text"
        check(TestClient(app).get(me), 401)
        check(alice.get(staff), 403)
        check(alice.post(staff + ds, json={}), 403)
        check(alice.delete(staff + "/deepseek"), 403)
        catalog = check(alice.get(me))
        assert not catalog["saved"] and len(catalog["providers"]) == len(registry.BY_URL)
        for provider in catalog["providers"]:
            assert provider["models"] and ai_settings.validate_url(provider["url"], "text", False)
        check(alice.post(me + "/custom/models", json={"url": "https://example.org"}), 404)
        check(alice.post(me + ds, json={}), 422)
        check(alice.post(me + ds, json={"key": first + "\nBad"}), 422)
        check(alice.post(me + ds, json={"key": first, "auth_type": "invalid"}), 422)

        rows = registry.parse_models(registry.GO, {"data": [
            {"id": "tool-model", "api": {"chat-completions": {"base_url": "https://example.org"}},
             "modalities": {"input": ["image/png", "text"], "output": ["text"]},
             "capabilities": {"tools": {"supported": True}}, "limit": {"context": 1000000}},
            {"id": "other-protocol", "api": {"messages": {}}}, {"id": "classifier", "type": "decision"},
        ]}, "")
        assert rows == [{"id": "tool-model", "images": True, "tools": True, "context": 1000000}]
        calls = []
        def directory(req, timeout):
            assert req.get_method() == "GET" and req.data is None and timeout <= 12
            calls.append((req.full_url, req.get_header("Authorization"), req.get_header("X-api-key")))
            return io.BytesIO(json.dumps({"data": [
                {"id": "deepseek-flash"}, {"id": "deepseek-flash"}, {"id": "text-embedding-3-small"},
                None, {"id": "<b>"}, {"id": "x" * 161}, {"id": "model/abc:free",
                "architecture": {"input_modalities": ["image", "text"], "output_modalities": ["text"]}},
                {"id": "bad", "architecture": {"output_modalities": ["audio"]}},
            ]}).encode())

        with patch.object(registry.urllib.request.OpenerDirector, "open", side_effect=directory):
            result = check(alice.post(me + ds, json={"key": first, "url": "https://example.org"}))
            assert result["models"] == [{"id": "deepseek-flash", "images": True}, {"id": "model/abc:free", "images": True}]
            assert calls[-1] == ("https://api.deepseek.com/models", "Bearer " + first, None)
            check(alice.post(me + ds, json={}), 422)  # discovery never saves
            check(alice.post(me + "/opencode-go/models", json={"key": first}))
            assert calls[-1] == ("https://opencode.ai/zen/go/v1/models", None, None)
            check(admin.post(staff + ds, json={}))
            assert calls[-1][1] == "Bearer " + shared
            if os.name == "nt":
                deepseek = {"url": registry.DEEPSEEK.url, "model": "deepseek-flash", "enabled": True,
                            "auth_type": "x-api-key", "supports_images": False, "extra_body": {"temperature": 0.2}}
                openai = {"url": registry.PROVIDERS["openai"].url, "model": "gpt-4.1-mini", "enabled": True}
                check(alice.post(save, json={**deepseek, "key": first}))
                check(alice.post(save, json=openai), 422)
                check(alice.post(save, json={**openai, "key": second}))
                check(admin.post(admin_save, json={**openai, "key": replacement}))
                rows = check(alice.get(me))["saved"]
                assert len(rows) == 1 and rows[0]["has_key"] and not rows[0]["supports_images"]
                assert rows[0]["extra_body"] == {"temperature": 0.2}
                assert not check(bob.get(me))["saved"]
                check(bob.post(me + ds, json={}), 422)
                check(bob.delete(me + "/deepseek"), 409)
                check(alice.post(me + ds, json={"auth_type": "x-api-key"}))
                assert calls[-1] == ("https://api.deepseek.com/models", None, first)
                check(alice.post(me + ds, json={"key": replacement}))
                assert calls[-1][1] == "Bearer " + replacement
                check(admin.post(staff + ds, json={}))
                assert calls[-1][1] == "Bearer " + shared
                check(admin.post(admin_save, json=deepseek))
                assert ai_settings.config(app.state.db, "text").key == shared
                uid = check(alice.get("/api/auth/me"))["id"]
                with app.state.db.connect() as con:
                    row = con.execute("SELECT secret FROM ai_provider_profiles WHERE uid=?", (uid,)).fetchone()
                    assert row["secret"] and first.encode() not in row["secret"]
                check(alice.post(save, json=deepseek))
                assert ai_settings.player_config(app.state.db, "text", uid).key == first
                check(alice.delete(me + "/deepseek"), 409)
                check(alice.post(me + "/openai/models", json={}))
                assert calls[-1][1] == "Bearer " + second
                check(alice.delete(me + "/openai"))
                check(alice.post(me + "/openai/models", json={}), 422)
                check(alice.post(save, json={**openai, "key": second}))
                check(alice.delete(save))
                assert not check(alice.get(me))["saved"] and check(admin.get(staff))["saved"]
                check(admin.delete(admin_save))
                assert not check(admin.get(staff))["saved"]
                check(alice.post(save, json={**deepseek, "key": first}))
                check(alice.post(save, json={**openai, "key": second}))
                check(admin.delete("/api/admin/users/" + str(uid)))
                with app.state.db.connect() as con:
                    assert not con.execute("SELECT 1 FROM ai_provider_profiles WHERE uid=?", (uid,)).fetchone()

        for broken in (b"{}", b'{"data":[]}', b"broken", b" " * 4_000_001):
            with patch.object(registry.urllib.request.OpenerDirector, "open", return_value=io.BytesIO(broken)):
                check(bob.post(me + ds, json={"key": second}), 502)
        exc = urllib.error.HTTPError("https://example.org", 401, first, {}, io.BytesIO(second.encode()))
        with patch.object(registry.urllib.request.OpenerDirector, "open", side_effect=exc):
            assert "401" in check(bob.post(me + ds, json={"key": second}), 502)["detail"]
        print("PASS provider discovery, isolated keys, endpoint binding, switch, removal, reset and redaction.")


if __name__ == "__main__":
    run()
