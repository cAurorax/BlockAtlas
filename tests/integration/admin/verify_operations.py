"""Verify aggregate accuracy, access control, privacy and persistence in isolation."""
import os
import tempfile
import time
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

from fastapi.responses import StreamingResponse
from fastapi.testclient import TestClient

from atlas.admin.operations import Monitor, current_monitor


def check():
    from scripts.seed import app, seed

    seed()
    prefix = "/api/admin/operations/"

    @app.get("/api/test/{doc}")
    def stream(doc: str):
        assert current_monitor() is app.state.operations

        def chunks():
            yield "part1"
            time.sleep(.04)
            yield "part2"
        return StreamingResponse(chunks())

    with TestClient(app) as c:
        for kind in ("server", "tasks", "api", "usage"):
            assert c.get(prefix+kind).status_code == 401
        assert c.post("/api/auth/login", json={"username":"alice","password":"Alice123!"}).is_success
        for kind in ("server", "tasks", "api", "usage"):
            assert c.get(prefix+kind).status_code == 403
        assert c.post("/api/auth/login", json={"username":"admin","password":"Admin123!"}).is_success
        assert c.get(prefix+"server").json()["database"]["ok"]
        assert "items" in c.get(prefix+"tasks").json()
        assert c.get(prefix+"api?hours=3").status_code == 422
        assert c.get("/api/test/PRIVATE?token=SECRET").text == "part1part2"
        assert c.get("/api/PRIVATE").status_code == 404
        data = c.get(prefix+"api?hours=1").json()
        assert "PRIVATE" not in str(data) and "SECRET" not in str(data)
        assert data["total"]["calls"] == 4, data
        assert data["total"]["client_errors"] == 1
        assert sum(r["calls"] for r in data["series"]) == 4
        assert next(r for r in data["items"] if r["label"]=="/api/test/{doc}")["mean_ms"] >= 39
        app.state.operations.record_ai(model="demo", purpose="对话", success=True, elapsed_ms=21,
                                       input_tokens=12, output_tokens=9, cached_tokens=0)
        app.state.operations.record_ai(model="demo", purpose="对话", success=False, elapsed_ms=13)
        data = c.get(prefix+"usage?hours=168").json()
        assert data["total"]["input_known"] == 1 and data["total"]["input_tokens"] == 12
        assert data["total"]["cached_tokens"] == 0 and data["total"]["failed"] == 1
        assert data["items"][0]["mean_ms"] == 17
        assert c.get("/api/system/capabilities").is_success
    m = Monitor(app.state.operations.path)
    assert m.snapshot("api", 24)["total"]["calls"] == 5  # flushed on shutdown
    assert current_monitor() is None


def retention():
    with tempfile.TemporaryDirectory() as tmp:
        m = Monitor(Path(tmp)/"metrics.db")
        base = int(time.time())
        for hours in (169, 48, 2, 0):
            with patch("atlas.admin.operations.time.time", return_value=base-hours*3600):
                m.record_api("POST", "/api/template", 503, 5)
        for hours, expected in [(1,1), (24,2), (168,3)]:
            data = m.snapshot("api", hours)
            assert data["total"]["calls"] == data["total"]["failed"] == expected
            assert sum(r["calls"] for r in data["series"]) == expected


def personal():
    from atlas.admin.operations import _day
    from atlas.ai import settings as ai_settings
    from atlas.ai import usage as ai_usage
    from scripts.seed import app
    cfg = ai_settings.Config("user-demo", ai_settings.DEFAULT_TEXT, "secret", True, "env")

    def provider(*args, **kwargs):
        with ai_usage.measure(cfg) as usage:
            usage.observe({"prompt_tokens": 12, "completion_tokens": 8})
        return {"content": "测试回复"}

    path = "/api/me/ai/usage"
    today = _day()
    with TestClient(app) as c, patch.dict(ai_settings.development_defaults, text=cfg), \
            patch.object(ai_settings, "request_message", side_effect=provider):
        assert c.get(path).status_code == 401
        assert c.post("/api/auth/login", json={"username":"bob","password":"Bob12345!"}).is_success
        assert c.get(path+"?days=31").status_code == 422
        for age in (30, 29, 7, 6, 1, 0):
            with patch("atlas.admin.operations._day", return_value=today-timedelta(days=age)):
                body = {"value":"测试", "thread_id":"main", "request_id":f"req-{age}"}
                if age:
                    url = "/api/pack/game-chat/send"
                else:
                    url = "/api/pack/chat-stream"
                    body["context"] = {"page": {"name": "feed"}}
                result = c.post(url, json=body)
                assert '"done": true' in result.text, result.text
        for days, count in [(1,1), (7,3), (30,5)]:
            data = c.get(path+f"?days={days}").json()
            assert len(data["dates"]) == days and data["dates"][-1] == today.isoformat()
            assert sum(r["calls"] for r in data["items"]) == count
            assert sum(r["input_tokens"] for r in data["items"]) == count*12
            assert data["items"][-1]["source"] == "app"
            assert sum(r["source"]=="game" for r in data["items"]) == count-1
            assert "secret" not in str(data) and "测试" not in str(data)
        assert c.post("/api/auth/login", json={"username":"alice","password":"Alice123!"}).is_success
        assert not c.get(path+"?days=30&uid=3").json()["items"]


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ, ATLAS_DATA=temp):
        check()
        personal()
    retention()
    print("Operations API passed")
