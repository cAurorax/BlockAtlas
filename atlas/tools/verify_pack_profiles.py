"""Run with python -m atlas.tools.verify_pack_profiles."""
from hashlib import sha512
import json
import os
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from fastapi.testclient import TestClient


with tempfile.TemporaryDirectory() as directory:
    os.environ["ATLAS_DATA"] = directory
    os.environ["ATLAS_MVP_ROOT"] = str(Path(directory) / "game")
    os.environ["ATLAS_ALLOW_REMOTE_LAUNCH"] = "1"
    from atlas.seed import app, seed

    seed()
    alice, bob = TestClient(app), TestClient(app)
    for client, username, password in ((alice, "alice", "Alice123!"), (bob, "bob", "Bob12345!")):
        assert client.post("/api/auth/login", json={"username": username, "password": password}).is_success

    def ok(response):
        assert response.is_success, response.text
        return response.json()

    def activate(client, profile_id):
        return client.post(f"/api/pack/drafts/{profile_id}/activate")

    ok(alice.post("/api/pack/action", json={"op": "add", "value": "jei"}))
    ok(alice.post("/api/pack/action", json={"op": "lock", "value": "sodium"}))
    original = ok(alice.get("/api/pack"))
    profiles = ok(alice.get("/api/pack/drafts"))
    assert profiles["active_id"] == 0 and len(profiles["items"]) == 1

    copied = ok(alice.post("/api/pack/drafts", json={"name": "探索玩法", "copy_current": True}))
    copied_id = copied["id"]
    draft = ok(alice.get("/api/pack"))
    assert draft["mods"] == original["mods"] and draft["locks"] == original["locks"]
    assert draft["profile_id"] == copied_id and draft["history"] == []
    assert alice.post("/api/pack/action", json={"op": "remove", "value": "jei", "profile_id": 0}).status_code == 409
    assert alice.post("/api/library/quick-add", json={"slug": "jei", "profile_id": 0}).status_code == 409
    assert alice.post("/api/pack/export?profile_id=0").status_code == 409
    ok(alice.post("/api/pack/action", json={"op": "remove", "value": "jei"}))
    assert "jei" not in ok(alice.get("/api/pack"))["mods"]

    fresh = ok(alice.post("/api/pack/drafts", json={"name": "轻量生存"}))
    assert fresh["id"] != copied_id
    assert ok(alice.get("/api/pack"))["mods"] == ["fabric-api", "sodium"]
    assert ok(alice.get("/api/pack"))["locks"] == []
    assert activate(bob, copied_id).status_code == 404
    assert ok(bob.get("/api/pack/drafts"))["active_id"] == 0
    ok(activate(alice, 0))
    assert ok(alice.get("/api/pack")) == original
    ok(activate(alice, copied_id))
    assert "jei" not in ok(alice.get("/api/pack"))["mods"]
    trial = ok(alice.get("/api/launch/settings"))["trial"]
    assert trial == {"profile_id": copied_id, "name": "探索玩法", "mod_count": 2}
    from atlas.launch import routes, spec

    with app.state.db.connect() as con:
        seed_files = routes.trial.manifest({"mods": ["fabric-api", "sodium"]}, app.state.catalog_service.list_cached(con))
        assert len(seed_files) == 2

    minecraft = spec.minecraft_dir()
    version_folder = minecraft / "versions" / spec.LAUNCH_VERSION
    version_folder.mkdir(parents=True)
    (minecraft / "versions" / spec.MINECRAFT_VERSION).mkdir()
    metadata = {
        "id": spec.LAUNCH_VERSION,
        "mainClass": "net.fabricmc.loader.impl.launch.knot.KnotClient",
        "libraries": [],
        "assets": "fixture",
        "type": "release",
        "arguments": {"game": ["--gameDir", "${game_directory}", "--assetsDir", "${assets_root}"]},
    }
    (version_folder / (spec.LAUNCH_VERSION + ".json")).write_text(json.dumps(metadata), encoding="utf8")
    (minecraft / "mods").mkdir()
    (minecraft / "mods" / "regular-only.jar").write_bytes(b"regular launch")

    contents = {"fabric-api.jar": b"Fabric API", "sodium.jar": b"Sodium"}
    catalog = {name.removesuffix(".jar"): {
        "title": name,
        "file": {
            "path": f"mods/{name}",
            "hashes": {"sha512": sha512(data).hexdigest()},
            "fileSize": len(data),
            "downloads": [f"https://cdn.modrinth.com/data/fixture/{name}"],
        },
    } for name, data in contents.items()}

    def write_file(url, target, size):
        target.write_bytes(contents[url.rsplit("/", 1)[-1]])

    with (
        patch.object(app.state.catalog_service, "list_cached", return_value=catalog),
        patch.object(routes.java_env, "resolve_java", return_value="java"),
        patch.object(routes.trial, "download", side_effect=write_file) as downloads,
        patch.object(routes.game_proc.GAMES, "start", return_value=SimpleNamespace(snapshot=lambda: {"pid": 123})),
        patch.object(routes.subprocess, "Popen") as popen,
    ):
        failed = alice.post("/api/launch/start", json={"trial_profile_id": fresh["id"]})
        assert failed.status_code == 409 and "草稿" in failed.json()["detail"], failed.text

        def launch(profile_id):
            ok(alice.post("/api/launch/start", json={"trial_profile_id": profile_id}))
            command = popen.call_args.args[0]
            game_dir = Path(command[command.index("--gameDir") + 1])
            assert popen.call_args.kwargs["cwd"] == str(game_dir)
            assert Path(command[command.index("--assetsDir") + 1]) == minecraft / "assets"
            assert game_dir.parent.parent == spec.root_dir() / "trial-instances"
            assert game_dir.name == str(profile_id)
            return game_dir

        copied_directory = launch(copied_id)
        (copied_directory / "saves").mkdir()
        (copied_directory / "saves" / "copied-world").touch()
        assert {p.name for p in (copied_directory / "mods").iterdir()} == set(contents)
        assert launch(copied_id) == copied_directory and downloads.call_count == 2
        ok(activate(alice, fresh["id"]))
        ok(alice.post("/api/pack/action", json={"op": "remove", "value": "sodium"}))
        fresh_directory = launch(fresh["id"])
        assert fresh_directory != copied_directory
        assert not (fresh_directory / "saves").exists()
        assert (copied_directory / "saves" / "copied-world").is_file()
        assert {p.name for p in (fresh_directory / "mods").iterdir()} == {"fabric-api.jar"}
        assert (minecraft / "mods" / "regular-only.jar").read_bytes() == b"regular launch"

        ok(alice.post("/api/pack/action", json={"op": "add", "value": "sodium"}))
        catalog["sodium"]["required"] = ["fixture-dependency"]
        count = popen.call_count
        assert alice.post("/api/launch/start", json={"trial_profile_id": fresh["id"]}).status_code == 422
        catalog["sodium"].pop("required")
        catalog["sodium"]["conflicts"] = ["fabric-api"]
        assert alice.post("/api/launch/start", json={"trial_profile_id": fresh["id"]}).status_code == 422
        catalog["sodium"].pop("conflicts")
        downloads.side_effect = lambda url, target, size: target.write_bytes(b"bad!!!")
        failed = alice.post("/api/launch/start", json={"trial_profile_id": fresh["id"]})
        assert failed.status_code == 502 and "校验" in failed.json()["detail"], failed.text
        assert popen.call_count == count
        assert {p.name for p in (fresh_directory / "mods").iterdir()} == {"fabric-api.jar"}
        assert (fresh_directory / "mods" / "fabric-api.jar").read_bytes() == contents["fabric-api.jar"]

    print("PASS: legacy drafts, clone, isolation, stale writes, account boundary, launcher command, Mod checks and rollback")
