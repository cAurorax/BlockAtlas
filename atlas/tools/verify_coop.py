"""Run with `python -m atlas.tools.verify_coop`.

Checks the co-op lobby wiring and its read-only API surface. The real server
process is intentionally not started in tests.
"""
import os
import tempfile
from pathlib import Path

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
WEB = ROOT / "atlas" / "web"

js = (WEB / "js" / "coop.js").read_text(encoding="utf-8")
css = (WEB / "css" / "coop.css").read_text(encoding="utf-8")
chat_js = (WEB / "js" / "chat.js").read_text(encoding="utf-8")
features_css = (WEB / "css" / "features.css").read_text(encoding="utf-8")
app_js = (WEB / "js" / "app.js").read_text(encoding="utf-8")
shell = (WEB / "js" / "shell.js").read_text(encoding="utf-8")
html = (WEB / "index.html").read_text(encoding="utf-8")

assert "export async function coopView" in js
assert "data-download" in js and "radmin.download_url" in js
assert "'/coop/server/start'" in js and "'/coop/join'" in js
assert "--server" in (ROOT / "atlas" / "coop.py").read_text(encoding="utf-8")
assert ".coop-grid" in css and ".coop-card" in css
assert "localOnly" in js and "只能本机测试" in js and ".coop-warn" in css
assert 'data-role="host"' in js and 'data-role="member"' in js
assert "我是成员" in js and "好友" not in js
assert ".coop-entries" in css and ".coop-entry.active" in css
assert "/static/images/coop/coop-bg.png" in css
assert (WEB / "images" / "coop" / "coop-bg.png").is_file()
assert "data-coop-lobby" in chat_js and "127.0.0.1 只会" in chat_js
assert ".invite-warning" in features_css
assert "import {coopView}" in app_js and "coop:()=>coopView" in app_js
assert "['coop','联机大厅','联机']" in shell
assert "/static/css/coop.css" in html

with tempfile.TemporaryDirectory() as folder:
    os.environ["ATLAS_DATA"] = folder
    from atlas.seed import app, seed

    seed()
    client = TestClient(app)
    assert client.post(
        "/api/auth/login", json={"username": "alice", "password": "Alice123!"}
    ).is_success

    status = client.get("/api/coop/status")
    assert status.is_success, status.text
    data = status.json()
    assert data["radmin"]["download_url"].startswith("https://")
    assert "steps" in data["radmin"] and len(data["radmin"]["steps"]) >= 3
    assert "server" in data and "lan_address" in data

    session = client.get("/api/coop/session")
    assert session.is_success and session.json()["session"] is None
    assert client.post("/api/coop/ready", json={"ready": True}).status_code == 409

print("PASS: co-op lobby route, Radmin guide, Fabric server wiring and read-only APIs.")
