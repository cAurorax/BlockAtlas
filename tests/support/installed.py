"""Provide only the files used to recognize an install in disposable API tests."""

import json
import os
from pathlib import Path


def fake_runtime():
    from atlas.launch import spec

    game = spec.minecraft_dir()
    assert game.is_relative_to(Path(os.environ["ATLAS_MVP_ROOT"]).resolve())
    for version in (spec.MINECRAFT_VERSION, spec.LAUNCH_VERSION):
        folder = game / "versions" / version
        folder.mkdir(parents=True, exist_ok=True)
        with (folder / f"{version}.json").open("x", encoding="utf-8") as f:
            json.dump({"id": version}, f)
    with (game / "versions" / spec.MINECRAFT_VERSION / f"{spec.MINECRAFT_VERSION}.jar").open("xb") as f:
        f.write(b"test client")
    return game


def mod_jar(key, padding=b"", **attributes):
    """A deterministic archive so staged tests exercise the real Fabric reader."""
    import io
    import zipfile
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as archive:
        archive.writestr(zipfile.ZipInfo("fabric.mod.json"), json.dumps({"id":key,"version":"1.0",**attributes}))
        if padding:
            archive.writestr(zipfile.ZipInfo("content"),padding)
    return stream.getvalue()


def test_fabric(payload=None):
    """Use the bundled name with deterministic offline hashes for a test transport."""
    import hashlib

    from atlas.packs.foundation import fabric_release

    payload = payload or mod_jar("fabric-api")
    pin = fabric_release()
    return {
        **pin,
        "file": {
            **pin["file"],
            "fileSize": len(payload),
            "hashes": {"sha512": hashlib.sha512(payload).hexdigest()},
        },
    }
