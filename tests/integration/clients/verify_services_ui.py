"""Check the same browser bundle through the community and the device companion."""
import os
import subprocess
import tempfile
from pathlib import Path

import httpx2 as http

from tests.support.paths import BROWSER
from tests.support.server import ok, serve


def check(root):
    from atlas.application import create_application
    from tests.support.installed import fake_runtime

    fake_runtime()
    with serve(create_application(root / "community", mode="cloud")) as upstream:
        ok(http.post(upstream + "/api/auth/register", trust_env=False,
                     json={"username": "device_demo", "password": "Disposable123", "nickname": "Demo"}))
        with serve(create_application(root / "local", mode="local", cloud_url=upstream)) as local:
            subprocess.run(["node", str(BROWSER / "clients/services.cjs")], check=True,
                           env={**os.environ, "ATLAS_TEST_LOCAL": local, "ATLAS_TEST_CLOUD": upstream})


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        os.environ["ATLAS_MVP_ROOT"] = str(root / "game")
        check(root)
