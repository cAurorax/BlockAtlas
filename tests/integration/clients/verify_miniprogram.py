"""Offline WeChat client checks. No browser, npm dependencies or backend required."""

import subprocess

from tests.support.paths import BROWSER

REQUIRES_NODE = True


if __name__ == "__main__":
    for script in ("clients/mini.cjs", "clients/mini-session.cjs"):
        subprocess.run(["node", str(BROWSER / script)], check=True, timeout=30)
