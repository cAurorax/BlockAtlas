"""Test both desktop service modes in fresh interpreters without binding a port."""

import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from desktop import service_entry


def check(mode):
    with patch("uvicorn.run") as run:
        service_entry.main()
    run.assert_called_once()
    opts = run.call_args.kwargs
    assert (opts["host"], opts["port"]) == ("127.0.0.1", 18283)
    (app,) = run.call_args.args
    root = Path(os.environ["LOCALAPPDATA"]) / "BlockAtlas" / "StudioRelease" / "data"
    assert app.state.uploads.is_relative_to(root)
    assert os.environ["ATLAS_MODE"] == mode
    assert "scripts.seed" not in sys.modules
    assert ("atlas.core.demo_data" in sys.modules) == (mode == "standalone")
    with app.state.db.connect() as db:
        assert bool(db.execute("SELECT count(*) FROM users").fetchone()[0]) == (mode == "standalone")
    with TestClient(app, base_url="http://127.0.0.1:18283", client=("127.0.0.1", 50000)) as client:
        assert client.get("/release/ready").json() == {"product": "BlockAtlasDesktop-v1"}
        assert client.get("/api/system/capabilities").json()["mode"] == mode
        page = client.get("/").text
        assert "/ui/" in page and "/js/app.js" in page
        for asset in re.findall(r'(?:src|href)="(/(?:ui|static)/[^"]+)"', page):
            assert client.get(asset).status_code == 200, asset


def main():
    for mode in ("local", "standalone"):
        subprocess.run([sys.executable, "-B", "-m", "tests.integration.clients.verify_desktop", mode], check=True)
    print("Desktop bootstrap, readiness and UI assets passed in both modes")


if __name__ == "__main__":
    if len(sys.argv) == 1:
        main()
    else:
        mode = sys.argv[1]
        origin = {"local": "https://community.invalid", "standalone": " "}[mode]
        with tempfile.TemporaryDirectory() as folder:
            os.environ.update(
                LOCALAPPDATA=folder,
                ATLAS_CLOUD_URL=origin,
                ATLAS_DATA=folder,
                ATLAS_MODE="cloud",
                ATLAS_MVP_ROOT=str(Path(folder) / "game"),
            )
            check(mode)
