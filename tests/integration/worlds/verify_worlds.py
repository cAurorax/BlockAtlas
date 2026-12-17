"""Run world and gallery integration checks against a disposable game and database."""
import hashlib
import io
import os
import tempfile
import zipfile
from pathlib import Path
from unittest.mock import patch
from urllib.parse import quote

from fastapi.testclient import TestClient


def ok(response):
    assert response.is_success, (response.status_code, response.text[:400])
    return response.json()


def zip_bytes(entries):
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as z:
        for name, data in entries:
            info = zipfile.ZipInfo()
            info.filename = name
            z.writestr(info, data)
    return stream.getvalue()


def verify(root):
    from atlas.launch import spec
    from atlas.server import app
    from atlas.worlds.routes import NbtReader, NbtWriter

    game = spec.minecraft_dir()
    assert game.is_relative_to(root) and Path(app.state.db.path).is_relative_to(root)
    client = TestClient(app)
    base = "/api/worlds"
    assert client.get(base).status_code == 401
    login = dict(username="worldtester", password="TempPassword123")
    ok(client.post("/api/auth/register", json={**login, "nickname": "World Tester"}))
    ok(client.post("/api/auth/login", json=login))

    assert client.get(base).status_code == 409
    assert client.get(base + "/screenshots").status_code == 409
    assert not (game / "saves").exists()
    from tests.support.installed import fake_runtime
    fake_runtime()

    tags = {"b": (1, -1), "s": (2, -512), "i": (3, 391), "l": (4, -(2**62)),
            "f": (5, 4.25), "d": (6, -3.75), "bytes": (7, b"\x00\xff"),
            "name": (8, "岛\x00🌲"), "list": (9, (3, [1, 2])), "end": (9, (0, [])),
            "c": (10, {"x": (8, "y")}), "ia": (11, [-1, 2]), "la": (12, [2**60])}
    for compressed in (False, True):
        decoded = NbtReader(NbtWriter().write(tags, compressed)).read()
        assert decoded == {**{k: v for k, (_, v) in tags.items()}, "end": [], "c": {"x": "y"},
                           "list": [1, 2], "ia": (-1, 2), "la": (2**60,)}
    ok(client.post(base + "/demo"))
    listing = ok(client.get(base))
    assert listing["stats"]["worlds"] == 2 and listing["stats"]["screenshots"] == 2
    worlds = listing["worlds"]
    assert {w["mode"] for w in worlds} == {0, 1} and {w["difficulty"] for w in worlds} == {1, 3}
    assert len({w["seed"] for w in worlds}) == 2
    for w in worlds:
        assert w["name"] and w["version"] == "1.20.1" and abs(int(w["seed"])) > 2**53
        assert w["has_icon"] and w["last_played"] and w["time"] and w["size_bytes"] > 8192
        assert "hardcore" in w and "cheats" in w
    w = worlds[0]
    folder = game / "saves" / w["id"]
    dat = (folder / "level.dat").read_bytes()
    assert dat.startswith(b"\x1f\x8b")
    ok(client.post(base + "/demo"))
    assert ok(client.get(base)) == listing and (folder / "level.dat").read_bytes() == dat
    url = base + "/" + w["id"]
    assert client.get(url + "/icon").content.startswith(b"\x89PNG")
    snap = url + "/snapshots"
    region = folder / "region" / "r.0.0.mca"
    original = region.read_bytes()
    ok(client.post("/api/pack/action", json={"op": "add", "value": "appleskin"}))
    mods = ok(client.get("/api/pack"))["mods"]
    assert "appleskin" in mods
    created = ok(client.post(snap, json={"note": "Before building"}))
    item = snap + "/" + str(created["id"])
    before = ok(client.get(snap))[0]
    assert before["mods"] == mods and before["note"] == "Before building" and before["kind"] == "manual"
    assert hashlib.sha256(client.get(item + "/download").content).hexdigest() == before["sha256"]
    region.write_bytes(b"changed")
    ok(client.post(item + "/restore"))
    protection = ok(client.get(snap))[0]
    assert region.read_bytes() == original and protection["kind"] == "auto_pre_restore"
    with zipfile.ZipFile(io.BytesIO(client.get(f"{snap}/{protection['id']}/download").content)) as z:
        assert z.read("region/r.0.0.mca") == b"changed"
    assert (folder / "level.dat").read_bytes() == dat
    backup_dir = root / "data" / "world_backups"
    protected_zip = backup_dir / protection["file_name"]
    protected_zip.write_bytes(b"invalid snapshot")
    rejected = client.post(f"{snap}/{protection['id']}/restore")
    assert rejected.status_code == 422 and region.read_bytes() == original
    assert len(ok(client.get(snap))) == 2

    def upload(name, data):
        return client.post(base + "/import", files={"file": (name, data, "application/zip")})

    export = client.get(url + "/export")
    assert export.is_success
    copy = ok(upload(w["id"] + ".zip", export.content))["id"]
    assert copy != w["id"] and (folder.parent / copy / "level.dat").read_bytes() == dat
    wrapped = ok(upload("import.zip", zip_bytes([("wrapped/level.dat", dat)])))["id"]
    assert wrapped == "wrapped"
    for entry in ("../evil", "/evil", "C:/evil", "sub\\evil"):
        assert upload("bad.zip", zip_bytes([("level.dat", dat), (entry, b"x")])).status_code == 422
    assert upload("missing.zip", zip_bytes([("readme", b"x")])).status_code == 422
    with patch("atlas.worlds.routes.IMPORT_LIMIT", len(dat) - 1):
        assert upload("large.zip", zip_bytes([("level.dat", dat)])).status_code == 422
    excessive = zip_bytes([(str(i), b"") for i in range(5001)])
    assert upload("many.zip", excessive).status_code == 422
    assert client.get(base + "/%2e%2e/icon").status_code in (400, 404, 422)
    assert client.delete(base + "/screenshots/..%5Csample.png").status_code in (400, 404, 422)
    assert not (folder.parent / "evil").exists()
    copy_snap = base + "/" + copy + "/snapshots"
    saved = ok(client.post(copy_snap, json={"note": "Retained snapshot"}))
    ok(client.delete(base + "/" + copy))
    assert not (folder.parent / copy).exists()
    assert ok(client.get(base))["retained"] == [{"id": copy, "snapshots": 1}]
    archive = client.get(f"{copy_snap}/{saved['id']}/download")
    assert archive.is_success and hashlib.sha256(archive.content).hexdigest() == saved["sha256"]

    shots = ok(client.get(base + "/screenshots"))
    assert len(shots) == 2 and shots == sorted(shots, key=lambda s: -s["modified_at"])
    shot = shots[0]
    assert (shot["width"], shot["height"]) == (1280, 720)
    raw = client.get(shot["url"]).content
    assert len(raw) == shot["size_bytes"]
    picture = base + "/screenshots/" + quote(shot["filename"])
    media = ok(client.post(picture + "/to-media"))
    assert media["mime"] == "image/png" and media["kind"] == "image" and media["size"] == len(raw)
    published = ok(client.post("/api/posts", json=dict(content="World gallery", visibility="public",
                   tags=["gallery"], attach_pack=True, media_ids=[media["id"]])))
    ok(client.delete(picture))
    reader = TestClient(app)
    login["username"] = "worldreader"
    ok(reader.post("/api/auth/register", json={**login, "nickname": "Gallery Reader"}))
    ok(reader.post("/api/auth/login", json=login))
    feed = ok(reader.get("/api/posts"))["items"]
    visible = next(p for p in feed if p["id"] == published["id"])
    assert visible["media"][0]["id"] == media["id"] and visible["pack"]
    assert reader.get(media["url"]).content == raw
    invalid = game / "screenshots" / "invalid.png"
    invalid.write_bytes(b"not an image")
    assert client.post(base + "/screenshots/invalid.png/to-media").status_code == 415
    batch = base + "/screenshots/delete"
    remaining = shots[1]
    assert client.post(batch, json=[]).status_code == 422
    assert client.post(batch, json=[remaining, remaining]).status_code == 422
    changed = {**remaining, "modified_at": remaining["modified_at"] - 1}
    outside = {**remaining, "filename": "../outside.png"}
    (game / "outside.png").write_bytes(raw)
    assert ok(client.post(batch, json=[changed, outside])) == {
        "deleted": [], "failed": [remaining["filename"], "../outside.png"]}
    assert (game / "outside.png").read_bytes() == raw
    assert ok(client.get(base + "/screenshots")) == [remaining]
    assert ok(client.post(batch, json=[shot, remaining])) == {
        "deleted": [remaining["filename"]], "failed": [shot["filename"]]}
    assert ok(client.get(base + "/screenshots")) == []
    assert reader.get(media["url"]).content == raw
    ok(client.delete(item))
    assert client.get(item + "/download").status_code == 404
    assert not (backup_dir / before["file_name"]).exists()

    # Simulate a player's existing directory with the same name as a demo.
    (folder / ".blockatlas-demo").unlink()
    region.write_bytes(b"real progress")
    for _ in range(2):
        ok(client.post(base + "/demo"))
        assert region.read_bytes() == b"real progress" and (folder / "level.dat").read_bytes() == dat
        assert (folder.parent / (folder.name + "-2") / "level.dat").is_file()
        assert not (folder.parent / (folder.name + "-3")).exists()
    print("PASS: isolated NBT, authentication, demos, snapshots, restore, ZIP import/export, gallery and media posts")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        os.environ["ATLAS_DATA"] = str(root / "data")
        os.environ["ATLAS_MVP_ROOT"] = str(root / "game")
        verify(root)
