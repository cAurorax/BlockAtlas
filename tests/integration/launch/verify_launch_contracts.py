"""Offline launcher contracts. No Minecraft installation, compiler or credentials needed."""

import json
import runpy
import tempfile
import zipfile
from pathlib import Path

from atlas.launch import game_chat, log_analysis, spec
from tests.support.paths import ROOT


def check_client():
    build = runpy.run_path(str(ROOT / "game-assistant" / "build.py"))
    assert build["OUT"] == game_chat.JAR
    build["verify_client"](game_chat.JAR)
    with zipfile.ZipFile(game_chat.JAR) as archive:
        entries = {name: archive.read(name) for name in archive.namelist()}
    assert json.loads(entries["fabric.mod.json"])["depends"]["minecraft"] == spec.MINECRAFT_VERSION
    with tempfile.TemporaryDirectory() as tmp:
        target = Path(tmp) / game_chat.JAR.name
        build["publish"](entries, target)
        valid = target.read_bytes()
        entries.pop("io/blockatlas/chat/GameChat.class")
        try:
            build["publish"](entries, target)
        except ValueError as exc:
            assert "Missing classes" in str(exc)
        else:
            raise AssertionError("Incomplete JAR was accepted")
        assert target.read_bytes() == valid


def check_redaction():
    for raw in (
        "BLOCKATLAS_CHAT_TOKEN=fixture-secret",
        "X-BlockAtlas-Game: fixture-secret",
        '"x-blockatlas-game":"fixture-secret"',
        "Cookie: atlas_session=fixture-secret",
    ):
        text = f"[12:00:00] [main/ERROR]: Synthetic failure {raw}"
        assert "fixture-secret" not in log_analysis.redact(text)
        assert "fixture-secret" not in json.dumps(log_analysis.build_evidence(text))


if __name__ == "__main__":
    check_client()
    check_redaction()
    print("PASS client JAR, failed publication rollback and game credential redaction")
