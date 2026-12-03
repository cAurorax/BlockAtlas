"""Local development server for the 启动游戏 page.

Unlike ``python -m uvicorn atlas.server:app`` this pins a data directory, a
standalone Minecraft root and an optional port, which keeps a demo run from
touching the real ``%LOCALAPPDATA%\\BlockAtlas`` data.

Model credentials are **never** stored here. Set them in the environment:

    set DEEPSEEK_API_KEY=...        (optional, enables online diagnosis)
    set DEEPSEEK_MODEL=deepseek-chat
    set ATLAS_PORT=18184            (optional)

History note: an earlier local-only script (``_serve.py``, never committed)
hard-coded a DeepSeek key as a default. That file has been deleted and the key
revoked; this module reads credentials from the environment only, so no key can
leak through the repository again.

Usage:
    python -m atlas.tools.dev_server
"""
from __future__ import annotations

import os
from pathlib import Path

BASE = Path(__file__).resolve().parents[2]


def main() -> None:
    os.environ.setdefault("ATLAS_DATA", str(BASE / "data"))
    os.environ.setdefault("ATLAS_MVP_ROOT", str(BASE / ".mc-dev"))

    import uvicorn

    uvicorn.run(
        "atlas.server:app",
        host="127.0.0.1",
        port=int(os.environ.get("ATLAS_PORT", "18184")),
        log_level="info",
    )


if __name__ == "__main__":
    main()
