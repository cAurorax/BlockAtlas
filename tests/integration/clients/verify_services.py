"""Exercise the local companion against a real HTTP community with separate disposable stores."""
import json
import os
import tempfile
from pathlib import Path
from unittest.mock import patch

import httpx2 as http

from tests.support.server import ok, serve


def tables(app):
    with app.state.db.connect() as c:
        return {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}


def check_migrations():
    import sqlite3

    from backend.database.migrations import schema

    con = sqlite3.connect(":memory:")
    try:
        schema(con, "example", 1, "CREATE TABLE items (id INTEGER PRIMARY KEY);")
        schema(con, "example", 1, "CREATE TABLE items (id INTEGER PRIMARY KEY);")
        try:
            schema(con, "example", 2, "INSERT INTO items VALUES (1); INSERT INTO items VALUES (1);")
        except sqlite3.IntegrityError:
            pass
        else:
            raise AssertionError("Expected a migration error")
        assert con.execute("SELECT count(*) FROM items").fetchone()[0] == 0
        assert con.execute("SELECT max(version) FROM schema_versions").fetchone()[0] == 1
        schema(con, "example", 2, "INSERT INTO items VALUES (1);")
        assert con.execute("SELECT max(version) FROM schema_versions").fetchone()[0] == 2
    finally:
        con.close()


def check(root):
    from atlas.ai import settings as ai_settings
    from atlas.application import create_application
    from backend.media.compression import compress
    from backend.media.routes import identify_media
    from tests.support.installed import fake_runtime

    def invoke(cfg, body, **kwargs):
        prompt = json.loads(body["messages"][1]["content"])
        evidence = prompt["selection_data"]
        assert evidence["path"] == "" and "secret-value" not in str(body)
        assert "OutOfMemoryError" in str(evidence) and "token=<redacted>" in str(evidence)
        assert "private-name.log" not in str(body)
        ai_settings.live_events.get()({"delta": "日志已读取"})
        return {"content": "日志已读取"}

    cloud = create_application(root / "community", mode="cloud")
    assert "launch_settings" not in tables(cloud) and "world_snapshots" not in tables(cloud)
    assert not (root / "game").exists()
    with serve(cloud) as upstream:
        local = create_application(root / "local", mode="local", cloud_url=upstream)
        assert {"world_snapshots", "launch_settings"} <= tables(local)
        assert not ({"sessions", "posts", "ai_messages", "pack_drafts"} & tables(local))
        game = fake_runtime()
        with serve(local) as device, http.Client(base_url=device, trust_env=False, timeout=30) as c:
            assert ok(c.get("/api/system/capabilities"))["mode"] == "local"
            assert ok(c.get(upstream + "/api/system/capabilities"))["mode"] == "cloud"
            assert c.get("/api/launch/status").status_code == 401
            account = dict(username="device_demo", password="Disposable123")
            ok(c.post("/api/auth/register", json={**account, "nickname": "Device"}))
            ok(c.post("/api/auth/login", json=account))
            assert ok(c.get("/api/auth/me"))["username"] == "device_demo"
            assert c.get(upstream + "/api/launch/status").status_code == 404
            assert c.get(upstream + "/api/worlds").status_code == 404
            assert ok(c.get("/api/launch/status"))["state"]["launchable"]
            assert ok(c.get("/api/launch/instances"))["active_id"]
            assert ok(c.get("/api/launch/settings"))["mods"]["selected"] == 1
            assert ok(c.get("/api/launch/sync/plan"))["plans"]["mods"]["total_selected"] == 2
            assert ok(c.get("/api/pack/radar"))["mod_count"] == 1
            assert ok(c.get("/api/resource-cache"))["can_manage"]
            bundle = ok(c.post("/api/pack/export"))
            assert c.get(bundle["url"]).content[:2] == b"PK"
            draft = ok(c.get("/api/pack"))
            saved = ok(c.post("/api/pack/pickup", json={"code": bundle["code"]}))
            assert saved["mods"] == draft["mods"] and not saved["already_saved"]
            assert ok(c.get("/api/pack")) == draft
            ok(c.post("/api/worlds/demo"))
            row = ok(c.get("/api/worlds/screenshots"))[0]
            path = game / "screenshots" / row["filename"]
            original = path.read_bytes()
            media = ok(c.post("/api/worlds/screenshots/" + row["filename"] + "/to-media"))
            # The cloud media route optimizes the upload. The local file must remain untouched.
            published = c.get(media["url"])
            expected = compress(original, identify_media(original)[1])
            assert published.is_success and published.content == expected
            assert path.read_bytes() == original
            content = b"[main/ERROR]: OutOfMemoryError token=secret-value"
            ref = ok(c.post("/api/launch/logs/attachment", files={"file": ("private-name.log", content)}))
            turn = {"request_id": "test-split", "thread_id": "main", "value": "启动失败原因",
                    "context": {"page": {"name": "launch"}, "reference": {"kind": "log", "token": ref["token"]}}}
            with (patch.dict(ai_settings.development_defaults,
                             text=ai_settings.Config("mock", "https://example.invalid", "", True, "env")),
                  patch.object(ai_settings, "request_message", side_effect=invoke) as call):
                result = c.post("/api/pack/chat-stream", json=turn)
                events = [json.loads(line) for line in result.iter_lines() if line]
                assert call.called and events[-1].get("done"), events[-1]
                assert any("日志已读取" in str(e) for e in events)
            with cloud.state.db.connect() as con:
                for table in ("ai_messages", "ai_attachments", "ai_tool_calls"):
                    data = str([tuple(row) for row in con.execute(f"SELECT * FROM {table}")])
                    assert "secret-value" not in data and ref["token"] not in data
            ok(c.post("/api/auth/logout"))
            assert c.get("/api/launch/status").status_code == 401
    # Offline upstream must not turn a transient error into an empty sync plan.
    with serve(local) as device, http.Client(base_url=device, trust_env=False, timeout=5) as c:
        assert c.get("/api/system/capabilities").is_success
        unavailable = c.get("/api/launch/sync/plan", headers={"Authorization": "Bearer temporary"})
        assert unavailable.status_code == 503 and unavailable.headers.get("X-Request-ID")
        assert c.get("/api/pack").status_code == 503
    print("PASS migrations, split-mode auth, isolated storage, local launch, remote draft, media, streaming, log privacy, offline handling")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        os.environ["ATLAS_MVP_ROOT"] = str(root / "game")
        check_migrations()
        check(root)
