"""Isolated archive transaction failures and headless workbench ↔ launcher sync."""
import hashlib
import io
import time
from unittest.mock import patch

from tests.support.browser import run_browser
from tests.support.installed import fake_runtime


def fixture(app):
    from fastapi.testclient import TestClient

    from atlas.launch import mods_sync, process

    mods_sync.verify_downloads = lambda groups, files: None
    game = fake_runtime()
    mods, shaders = game / "mods", game / "shaderpacks"
    mods.mkdir()
    shaders.mkdir()
    old_jar, old_zip = mods / "上个版本.jar", shaders / "old.zip"
    old_jar.write_bytes(b"removed")
    old_zip.write_bytes(b"previous")
    (mods / "options.txt").write_bytes(b"keep")
    (shaders / "shader-settings").mkdir()

    from tests.support.installed import mod_jar, test_fabric
    mods_sync.fabric_release = test_fabric
    payloads = {test_fabric()["file"]["downloads"][0]: mod_jar("fabric-api")}

    def entry(key, title, kind, chunks=1):
        url = "https://cdn.modrinth.com/data/test/" + key
        source = (key.encode() * 65536)[:65536] * chunks
        if kind == "mods":
            source = mod_jar(key,source)
        payloads[url] = source
        name = key + (".jar" if kind == "mods" else ".zip")
        return {
            "slug": key, "title": title, "version": "1.0", "id": key + "-v1",
            "required": [], "conflicts": [],
            "file": {"path": f"{kind}/{name}", "downloads": [url], "fileSize": len(source),
                     "hashes": {"sha512": hashlib.sha512(source).hexdigest()}},
        }

    pins = {"iris": entry("iris", "Iris", "mods", 70)}
    pins.update({f"component{i}": entry(f"component{i}", f"组件 {i}", "mods") for i in range(10)})
    lights = {"sky": entry("sky", "Sky", "shaderpacks", 45)}
    lights.update({f"shader{i}": entry(f"shader{i}", f"光影包 {i}", "shaderpacks") for i in range(10)})
    (mods / "iris.jar").write_bytes(b"old version")
    (mods / "component1.jar").write_bytes(payloads[pins["component1"]["file"]["downloads"][0]])
    draft = {"mods": list(pins), "pins": pins, "locks": [], "shaders": list(lights),
             "shader_pins": lights, "history": [], "messages": [], "last": ""}
    groups = {"mods": pins, "shaderpacks": lights}
    with app.state.db.connect() as c:
        from atlas.packs.service import save_draft
        save_draft(c, 2, draft)
        save_draft(c, 3, {"mods": [], "shaders": []})

    # A bad shader must not publish any Mod or remove either extra.
    batch = mods_sync.Batch(groups)
    result = batch.execute(mods_sync.SyncTask(), downloader=lambda url: b"bad" if url.endswith("/sky") else payloads[url])
    assert result["status"] == "failed" and "校验" in result["error"]
    assert old_jar.is_file() and old_zip.is_file() and (mods / "iris.jar").read_bytes() == b"old version"
    assert not (mods / "component2.jar").exists()
    # A changed draft or additional file invalidates the operation.
    result = batch.execute(mods_sync.SyncTask(), read_groups=lambda: {}, downloader=payloads.__getitem__)
    assert result["status"] == "failed" and "已变更" in result["error"]
    (shaders / "another.shaderpack").write_bytes(b"stale")
    result = batch.execute(mods_sync.SyncTask(), downloader=payloads.__getitem__)
    assert result["status"] == "failed" and "已变更" in result["error"]
    assert old_jar.is_file() and old_zip.is_file()
    assert not list(game.glob(".blockatlas-sync-*"))
    # A locked target interrupts publication. Roll back already moved files.
    from pathlib import Path
    rename = Path.rename

    def fail_on_shader(path, destination):
        if destination == shaders / "sky.zip":
            raise PermissionError("locked shader")
        return rename(path, destination)

    with patch.object(Path, "rename", fail_on_shader):
        result = mods_sync.Batch(groups).execute(mods_sync.SyncTask(), downloader=payloads.__getitem__)
    assert result["status"] == "failed" and "locked shader" in result["error"]
    assert old_jar.is_file() and old_zip.is_file() and (mods / "iris.jar").read_bytes() == b"old version"
    assert not (mods / "component2.jar").exists()

    with TestClient(app, client=("127.0.0.1", 1234)) as client:
        client.post("/api/auth/login", json={"username": "alice", "password": "Alice123!"}).raise_for_status()
        with patch.object(mods_sync, "_inventory", side_effect=ValueError("invalid folder")):
            assert client.get("/api/launch/settings").json()["mod_sync"]["error"] == "invalid folder"
            assert client.get("/api/launch/sync/plan").status_code == 422
        with patch.object(process.GAMES, "running", return_value=True):
            assert client.get("/api/launch/sync/plan").status_code == 409
        rev = client.get("/api/launch/sync/plan").json()["revision"]
        assert client.post("/api/launch/sync", json={"revision": rev}).status_code == 409
        assert client.post("/api/launch/sync", json={"revision": batch.revision, "confirm_removal": True}).status_code == 409

    class Stream(io.BytesIO):
        def read(self, size=-1):
            time.sleep(.045)
            return super().read(size)

    mods_sync._open_download = lambda url: Stream(payloads[url])


if __name__ == "__main__":
    run_browser("launch/directory-sync.cjs", prepare=fixture)
