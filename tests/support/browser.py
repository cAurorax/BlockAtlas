"""Run one browser suite against a disposable local Block Atlas instance."""

import os
import subprocess
import tempfile
from pathlib import Path
from unittest.mock import patch

from .paths import BROWSER
from .server import serve


def run_browser(script: str, *, prepare=None) -> None:
    # Import the app only after selecting the demo directories. Each verify_*
    # module runs in its own interpreter, including when invoked by verify_all.
    entry = (BROWSER / script).resolve(strict=True)
    if not entry.is_relative_to(BROWSER) or entry.suffix != ".cjs":
        raise ValueError(f"Not a browser suite: {script}")
    with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ):
        root = Path(folder)
        os.environ["ATLAS_MODE"] = "standalone"
        os.environ.pop("ATLAS_CLOUD_URL", None)
        os.environ["ATLAS_DATA"] = str(root / "data")
        os.environ["ATLAS_MVP_ROOT"] = str(root / "game")
        for key in list(os.environ):
            if key.startswith(("ATLAS_VISION_", "GEMINI_", "DEEPSEEK_")):
                del os.environ[key]
        from atlas.application import create_application
        from atlas.core.demo_data import seed_demo

        app = create_application(root / "data")
        seed_demo(app)
        if prepare is not None:
            prepare(app)
        with serve(app) as url:
            subprocess.run(
                ["node", str(entry)],
                check=True,
                env={**os.environ, "SOCIAL_TEST_URL": url},
            )
