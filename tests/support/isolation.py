"""Build an isolated execution environment for local verification processes."""

import os
from pathlib import Path


def test_environment(directory: str) -> dict[str, str]:
    """Never inherit deployment flags, model credentials or real user storage."""
    env = {
        key: value
        for key, value in os.environ.items()
        if not key.upper().startswith(("ATLAS_", "BLOCKATLAS_", "DEEPSEEK_", "GEMINI_", "OPENAI_"))
        and not key.upper().endswith(("_API_KEY", "_API_TOKEN"))
        and key.upper() not in {"PYTHONOPTIMIZE", "SHIGUANG_DATA_DIR"}
    }
    env.update(
        ATLAS_MODE="standalone",
        ATLAS_DATA=directory,
        ATLAS_MVP_ROOT=str(Path(directory) / "game"),
        ATLAS_WIKI_DIR=str(Path(directory) / "wiki"),
        TMP=directory,
        TEMP=directory,
        TMPDIR=directory,
        SQLITE_TMPDIR=directory,
        PYTHONIOENCODING="utf-8",
        PYTHONUTF8="1",
        PYTHONDONTWRITEBYTECODE="1",
    )
    return env
