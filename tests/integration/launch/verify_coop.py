"""Verify the lobby without installing a game or changing real network services."""

import os
import tempfile
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

with tempfile.TemporaryDirectory() as folder:
    os.environ["ATLAS_DATA"] = folder
    game = Path(folder) / "game"
    os.environ["ATLAS_MVP_ROOT"] = str(game)
    from scripts.seed import app, seed

    seed()
    client = TestClient(app, client=("127.0.0.1", 50000))
    assert client.get("/api/coop/status").status_code == 401
    assert client.post("/api/auth/login", json={"username": "alice", "password": "Alice123!"}).is_success
    with (
        patch("atlas.coop.server._service", return_value=None),
        patch("atlas.coop.server._addresses", return_value=([], ["192.168.0.3"])),
        patch("subprocess.Popen", side_effect=AssertionError("No process may start")),
    ):
        status = client.get("/api/coop/status")
        assert status.is_success, status.text
        info = status.json()
        assert info["lan_addresses"] == ["192.168.0.3"]
        assert not info["radmin"]["installed"] and "server" not in info
        assert client.post("/api/coop/radmin/start").status_code == 409
        for route in ("server/start", "server/stop", "join", "ready"):
            assert client.post("/api/coop/" + route, json={}).status_code == 404
        for route in ("logs", "session"):
            assert client.get("/api/coop/" + route).status_code == 404
    assert not (game / "coop-server").exists()
    with app.state.db.connect() as c:
        assert not c.execute(
            "SELECT name FROM sqlite_master WHERE name IN ('coop_sessions','coop_members')"
        ).fetchall()
print("PASS local network detection, unavailable Radmin, no game process, server files or session records.")
