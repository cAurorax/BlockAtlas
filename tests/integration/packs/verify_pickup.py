"""Pickup copies an immutable bundle into a private preset, never the active draft."""

import io
import json
import os
import tempfile
import zipfile
from concurrent.futures import ThreadPoolExecutor

from fastapi.testclient import TestClient

from atlas.packs.service import load_draft, save_draft
from tests.support.server import ok

PICKUP = "/api/pack/pickup"
PRESETS = "/api/pack/presets"


def verify(app):
    alice, bob, guest = (TestClient(app) for _ in range(3))
    for client, name, password in [(alice, "alice", "Alice123!"), (bob, "bob", "Bob12345!")]:
        ok(client.post("/api/auth/login", json={"username": name, "password": password}))
    db = app.state.db
    with db.connect() as c:
        uid = c.execute("SELECT id FROM users WHERE username='alice'").fetchone()[0]
        original = load_draft(c, uid)
        iris = {
            "id": "iris-v1",
            "title": "Iris",
            "version": "1.0",
            "file": {
                "path": "mods/iris.jar",
                "hashes": {"sha512": "abc"},
                "downloads": ["https://example.org/iris"],
            },
        }
        sky = {
            "id": "sky-v1",
            "title": "Sky",
            "version": "1.0",
            "local_path": "private",
            "file_path": "private",
            "file": {
                "path": "shaderpacks/sky.zip",
                "hashes": {"sha512": "def"},
                "downloads": ["https://example.org/sky"],
            },
        }
        save_draft(
            c,
            uid,
            dict(
                original,
                mods=["sodium", "iris"],
                locks=["iris"],
                pins={"iris": iris},
                shaders=["sky-v1"],
                shader_pins={"sky-v1": sky},
                pack_tags=["冒险"],
            ),
        )
    exported = ok(alice.post("/api/pack/export"))
    body = {"code": exported["code"]}
    with zipfile.ZipFile(io.BytesIO(guest.get(exported["url"]).content)) as z:
        assert z.namelist() == ["modrinth.index.json"]
        manifest = json.loads(z.read("modrinth.index.json"))
        assert len(manifest["files"]) == 4 and "pins" not in manifest
    with db.connect() as c:
        save_draft(c, uid, original)
    assert guest.post(PICKUP, json=body).status_code == 401
    assert bob.post(PICKUP, json={"code": "wrong-code"}).status_code == 404
    mine = ok(bob.post(PRESETS, json={"name": manifest["name"], "note": "保留原方案"}))
    before = ok(bob.get("/api/pack"))
    with ThreadPoolExecutor(max_workers=2) as pool:
        copies = list(pool.map(lambda _: ok(bob.post(PICKUP, json=body)), range(2)))
    saved = copies[0]
    assert copies[1]["id"] == saved["id"]
    assert {item["already_saved"] for item in copies} == {False, True}
    assert saved["name"] == mine["name"] + "(1)"
    assert saved["mods"] == ["sodium", "iris"] and saved["shaders"] == ["sky-v1"]
    assert saved["pack_tags"] == ["冒险"]
    assert mine in ok(bob.get(PRESETS))["items"]
    assert ok(bob.get("/api/pack")) == before
    assert alice.post(f"{PRESETS}/{saved['id']}/load").status_code == 404
    assert ok(alice.post(PICKUP, json=body))["id"] != saved["id"]
    assert ok(bob.delete(f"{PRESETS}/{saved['id']}"))["ok"]
    received = ok(bob.post(PICKUP, json=body))
    assert not received["already_saved"]
    # Editing a copy frees the receipt without allowing the source to replace it.
    edited = ok(bob.post(PRESETS, json={"name": received["name"], "note": "个人版"}))
    saved = ok(bob.post(PICKUP, json=body))
    assert saved["id"] != edited["id"] and edited in ok(bob.get(PRESETS))["items"]
    assert ok(bob.get("/api/pack")) == before
    with db.connect() as c:
        c.execute("UPDATE bundles SET until=0 WHERE code=?", (body["code"],))
    assert bob.post(PICKUP, json=body).status_code == guest.get(exported["url"]).status_code == 404
    # A subsequent export cleans up the expired code. The preset remains loadable.
    legacy = ok(alice.post("/api/pack/export"))
    with db.connect() as c:
        for table in ("bundle_receipts", "bundle_snapshots"):
            assert not c.execute(f"SELECT 1 FROM {table} WHERE code=?", (body["code"],)).fetchone()
        c.execute("DELETE FROM bundle_snapshots WHERE code=?", (legacy["code"],))
    restored = ok(bob.post(f"{PRESETS}/{saved['id']}/load"))
    assert restored["locks"] == ["iris"] and restored["pins"]["iris"] == iris
    assert restored["shader_pins"]["sky-v1"]["id"] == "sky-v1"
    assert "private" not in str(restored["shader_pins"])
    assert "fabric-api" not in restored["pins"]
    old = ok(bob.post(PICKUP, json={"code": legacy["code"]}))
    assert old["mods"] == original["mods"]
    with db.connect() as c:
        c.execute("INSERT INTO bundles VALUES('old-missing',?,4102444800)", (json.dumps(manifest),))
    presets = ok(bob.get(PRESETS))
    assert bob.post(PICKUP, json={"code": "old-missing"}).status_code == 422
    assert ok(bob.get(PRESETS)) == presets
    assert guest.get("/download/old-missing").is_success
    assert ok(bob.get("/api/pack"))["mods"] == restored["mods"]
    print("PASS pickup isolation, locked mods, shaders, duplicate requests, legacy codes and expiry")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as root:
        os.environ["ATLAS_DATA"] = root
        from scripts.seed import app, seed

        seed()
        verify(app)
