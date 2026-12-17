"""Isolated integration check for shader draft, Iris, mrpack, presets and game sync."""
from __future__ import annotations

import hashlib
import io
import json
import os
import tempfile
import time
import zipfile
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    os.environ["ATLAS_DATA"] = str(root / "data")
    os.environ["ATLAS_MVP_ROOT"] = str(root / "game")
    os.environ["ATLAS_ALLOW_REMOTE_LAUNCH"] = "1"

    from fastapi import HTTPException

    from atlas.launch import spec
    from atlas.packs import shaderpacks
    from scripts.seed import app, seed

    seed()
    client = TestClient(app)
    assert client.post("/api/auth/login", json={"username": "alice", "password": "Alice123!"}).is_success

    def ok(response):
        assert response.is_success, f"{response.status_code}: {response.text}"
        return response.json()

    shader_bytes = b"synthetic-shaderpack-zip-payload"
    shader_file = root / "library" / "test-shader.zip"
    shader_file.parent.mkdir(parents=True)
    shader_file.write_bytes(shader_bytes)
    shader = {
        "slug": "proj123-ver123",
        "title": "Integration Shader",
        "id": "ver123",
        "project_id": "proj123",
        "project_slug": "integration-shader",
        "version": "1.0",
        "local_path": str(shader_file),
        "file_path": str(shader_file),
        "file": {
            "path": "shaderpacks/Integration-Shader.zip",
            "hashes": {"sha1": hashlib.sha1(shader_bytes).hexdigest(),
                       "sha512": hashlib.sha512(shader_bytes).hexdigest()},
            "downloads": ["https://cdn.modrinth.com/data/proj123/versions/ver123/shader.zip"],
            "fileSize": len(shader_bytes),
            "env": {"client": "required", "server": "unsupported"},
        },
    }
    with app.state.db.connect() as db:
        db.execute(
            "INSERT INTO shader_library(uid,project_id,version_id,slug,metadata_json,file_path,filename,size,sha1,sha512,downloaded_at) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            (2, "proj123", "ver123", "integration-shader", json.dumps(shader), str(shader_file),
             "test-shader.zip", len(shader_bytes), shader["file"]["hashes"]["sha1"],
             shader["file"]["hashes"]["sha512"], "2026-12-06T00:00:00+00:00"),
        )

    # Iris is intentionally absent from resources; selection should resolve it online.
    iris_bytes = b"iris-mod-jar"
    iris = {
        "slug": "iris", "title": "Iris", "version": "1.7", "id": "s5eFLITc",
        "project_id": "YL57xq9U", "source": "https://modrinth.com/mod/iris/version/irisver123",
        "required": ["sodium"], "conflicts": [],
        "file": {"path": "mods/iris.jar", "hashes": {"sha512": hashlib.sha512(iris_bytes).hexdigest()},
                 "downloads": ["https://cdn.modrinth.com/data/YL57xq9U/versions/irisver123/iris.jar"],
                 "fileSize": len(iris_bytes), "env": {"client": "required", "server": "unsupported"}},
    }
    with patch.object(app.state.catalog_service.provider, "resolve_release", return_value=[iris]) as resolve_iris:
        selected = ok(client.post("/api/pack/shaders", json={"slugs": [shader["slug"]]}))
    assert selected["shaders"] == [shader["slug"]]
    assert selected["iris"]["available"] and selected["iris"]["installed"]
    resolve_iris.assert_called_once()
    state = ok(client.get("/api/pack"))
    assert "iris" in state["mods"]
    assert state["last"] == "加入光影包 Integration Shader"

    # A second project added from a stale browser list must not erase the first.
    second = {**shader, "slug": "proj456-ver456", "project_id": "proj456", "id": "ver456"}
    with patch("atlas.resources.shaders.resolve_shader", return_value=(second["slug"], second)):
        added = ok(client.post("/api/pack/shaders", json={"project_id": "proj456"}))
    assert added["shaders"] == [shader["slug"], second["slug"]] and "iris" in added["mods"]
    stale_remove = client.post("/api/pack/shaders", json={"expected_slugs": [shader["slug"]], "slugs": []})
    assert stale_remove.status_code == 409 and ok(client.get("/api/pack"))["shaders"] == added["shaders"]
    with patch("atlas.resources.shaders.resolve_shader", return_value=(second["slug"], second)):
        replaced = ok(client.post("/api/pack/shaders", json={"slugs": [], "project_id": "proj456"}))
    assert replaced["shaders"] == [second["slug"]]
    assert ok(client.get("/api/pack"))["last"] == "移除光影包 Integration Shader"
    ok(client.post("/api/pack/shaders", json={"expected_slugs": replaced["shaders"], "slugs": [shader["slug"]]}))

    # Removing Iris directly or within a chat command must leave the whole draft intact.
    before_remove = ok(client.get("/api/pack"))
    for op, value in (("remove", "iris"), ("chat", "加上配方查询，移除iris")):
        with patch.dict(os.environ,DEEPSEEK_MODEL="fixture",DEEPSEEK_API_KEY="fixture",GEMINI_MODEL=""), patch(
            "atlas.ai.settings.request_chat",return_value=json.dumps({"ops":[["add","jei"],["remove","iris"]]})):
            rejected = client.post("/api/pack/action", json={"op": op, "value": value})
        assert rejected.status_code == 422 and "Iris" in rejected.text
        assert ok(client.get("/api/pack")) == before_remove

    # Existing lock and pin are respected; a conflicting Iris prerequisite is rejected.
    pinned_iris = {"slug": "iris", "title": "Iris old pin", "id": "old-version",
                   "project_id": "YL57xq9U", "required": ["sodium"], "conflicts": []}
    mod_catalog = {"iris": {**iris, "id": "new-version", "required": ["fabric-api"]},
                   "sodium": {"slug": "sodium", "title": "Sodium", "required": [], "conflicts": []},
                   "fabric-api": {"slug": "fabric-api", "title": "Fabric API", "required": [], "conflicts": []}}
    kept = {"mods": ["iris"], "locks": ["iris"], "pins": {"iris": pinned_iris}}
    shaderpacks._complete_iris_dependencies(kept, mod_catalog)
    assert kept["pins"]["iris"]["id"] == "old-version"
    assert "sodium" in kept["mods"] and kept["locks"] == ["iris"]
    conflict_state = {"mods": ["conflict-mod"], "locks": [], "pins": {}}
    conflict_catalog = {"iris": {**iris, "conflicts": ["conflict-mod"], "required": []},
                        "conflict-mod": {"slug": "conflict-mod", "title": "Conflict Mod", "required": [], "conflicts": []}}
    try:
        shaderpacks._complete_iris_dependencies(conflict_state, conflict_catalog)
    except HTTPException as exc:
        assert exc.status_code == 422
    else:
        raise AssertionError("Conflicting Iris selection was accepted")

    # Preset snapshots retain the shader metadata and restore the selection.
    preset = ok(client.post("/api/pack/presets", json={"name": "shader-check"}))
    ok(client.post("/api/pack/shaders", json={"slugs": []}))
    ok(client.post("/api/pack/action", json={"op": "remove", "value": "iris"}))
    restored = ok(client.post(f"/api/pack/presets/{preset['id']}/load"))
    assert restored["shaders"] == [shader["slug"]]
    assert restored["shader_pins"][shader["slug"]]["local_path"] == str(shader_file)

    # Export includes shaderpacks metadata; importing it maps to the account library.
    exported = ok(client.post("/api/pack/export"))
    payload = client.get(exported["url"]).content
    with zipfile.ZipFile(io.BytesIO(payload)) as archive:
        manifest = json.loads(archive.read("modrinth.index.json"))
    assert any(f["path"] == shader["file"]["path"] for f in manifest["files"])
    only_shader = io.BytesIO()
    with zipfile.ZipFile(only_shader, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("modrinth.index.json", json.dumps({
            "formatVersion": 1, "game": "minecraft", "name": "Shader import",
            "dependencies": {"minecraft": "1.20.1", "fabric-loader": "0.19.4"},
            "files": [shader["file"]],
        }))
    imported = ok(client.post("/api/pack/import-mrpack", files={"file": ("shader.mrpack", only_shader.getvalue(), "application/zip")}))
    assert imported["shaders"] == [shader["slug"]]
    health = ok(client.get("/api/pack/health"))
    assert health["stats"]["missing_deps"] == 1
    assert any(issue["id"] == "missing-iris" for issue in health["issues"])
    assert ok(client.post("/api/pack/presets", json={"name": "shader-only"}))["shader_count"] == 1
    rejected = client.post("/api/pack/export")
    assert rejected.status_code == 422 and "Iris" in rejected.text

    assert client.get("/api/launch/shaders/plan").status_code == 409
    assert client.post("/api/launch/shaders/sync").status_code == 409
    from tests.support.installed import fake_runtime
    fake_runtime()
    plan = ok(client.get("/api/launch/shaders/plan"))["plan"]
    assert plan["missing_count"] == 1
    accepted = client.post("/api/launch/shaders/sync")
    assert accepted.status_code == 202, accepted.text
    for _ in range(100):
        status = ok(client.get("/api/launch/shaders/plan"))
        if status["task"]["status"] != "running":
            break
        time.sleep(0.02)
    assert status["task"]["status"] == "success", status
    installed = spec.minecraft_dir() / "shaderpacks" / "Integration-Shader.zip"
    assert installed.read_bytes() == shader_bytes
    assert ok(client.get("/api/launch/shaders/plan"))["plan"]["in_sync"]

    # Optimistic draft concurrency guard rejects a concurrent edit during Iris resolution.
    bob = TestClient(app)
    assert bob.post("/api/auth/login", json={"username": "bob", "password": "Bob12345!"}).is_success
    ok(bob.post("/api/pack/action", json={"op": "lock", "value": "sodium"}))
    with app.state.db.connect() as db:
        db.execute("DELETE FROM resources WHERE slug='iris'")
        db.execute(
            "INSERT INTO shader_library(uid,project_id,version_id,slug,metadata_json,file_path,filename,size,sha1,sha512,downloaded_at) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            (3, "proj123", "ver123", "integration-shader", json.dumps(shader), str(shader_file),
             "test-shader.zip", len(shader_bytes), shader["file"]["hashes"]["sha1"],
             shader["file"]["hashes"]["sha512"], "2026-12-06T00:00:00+00:00"),
        )

    def resolve_iris_after_concurrent_edit(_slug, _existing, auto_deps=True):
        with app.state.db.connect() as other:
            from atlas.packs.service import load_draft, save_draft
            bob_state = load_draft(other, 3)
            bob_state["last"] = "来自另一端的并发修改"
            save_draft(other, 3, bob_state)
        return [iris]

    with patch.object(app.state.catalog_service.provider, "resolve_release", side_effect=resolve_iris_after_concurrent_edit):
        raced = bob.post("/api/pack/shaders", json={"slugs": [shader["slug"]]})
    assert raced.status_code == 409, raced.text
    bob_state = ok(bob.get("/api/pack"))
    assert bob_state["last"] == "来自另一端的并发修改" and not bob_state.get("shaders")

    print("PASS: online Iris resolution, conflict/version/lock checks, optimistic concurrency, shader selection, mrpack import/export, preset restore, verified local installation.")
