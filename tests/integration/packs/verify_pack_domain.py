"""Relational pack storage, concurrent commands and reproducible exports."""
import io
import json
import os
import tempfile
import zipfile
from pathlib import Path

from fastapi import HTTPException
from fastapi.testclient import TestClient

from atlas.packs.service import complete_dependencies, initialize, load_draft, save_draft


def verify(app):
    mods = ["a"]
    graph = {"a": {"required": ["b"]}, "b": {"required": ["c"]}, "c": {"required": ["a"]}}
    assert complete_dependencies(mods, graph) == ["b", "c"]
    assert mods == ["a", "b", "c"]
    client = TestClient(app)
    credentials = {"username": "packtester", "password": "TempPassword123"}
    assert client.post("/api/auth/register", json={**credentials, "nickname": "Pack Tester"}).is_success
    assert client.post("/api/auth/login", json=credentials).is_success
    db = app.state.db
    with db.connect() as c:
        initialize(c)
        uid = c.execute("SELECT id FROM users WHERE username=?", (credentials["username"],)).fetchone()[0]
        initial = load_draft(c, uid)
        assert not c.in_transaction
        assert initial["mods"] == ["sodium"]
        state = {**initial, "mods": ["fabric-api", "sodium"], "locks": ["sodium", "fabric-api"], "pack_tags": ["联机", "科技"],
                 "shaders": ["demo"], "shader_pins": {"demo": {"id": "release-a"}},
                 "messages": ["private"], "thread_id": "unrelated"}
        save_draft(c, uid, state, expected=initial)
        assert c.in_transaction
        assert [tuple(row) for row in c.execute(
            "SELECT kind,slug,lock_order,version_id FROM pack_draft_items WHERE uid=? ORDER BY kind,position",
            (uid,))] == [("mod", "sodium", 0, None),
                         ("shader", "demo", None, "release-a")]
        assert [row[0] for row in c.execute(
            "SELECT tag FROM pack_draft_tags WHERE uid=? ORDER BY position", (uid,))] == state["pack_tags"]
        stored = load_draft(c, uid)
        assert stored == {k: state[k] for k in initial}
        assert "private" not in str(stored)
    with db.connect() as c:
        save_draft(c, uid, initial, expected=stored)
        c.rollback()
        assert load_draft(c, uid) == stored
    with db.connect() as c:
        for candidate, expected, status in [
            (initial, initial, 409),
            ({**initial, "locks": ["missing"]}, stored, 422),
            ({**initial, "mods": ["jei", "jei"]}, stored, 422),
        ]:
            try:
                save_draft(c, uid, candidate, expected=expected)
            except HTTPException as exc:
                assert exc.status_code == status
            else:
                raise AssertionError("invalid edit accepted")
            assert load_draft(c, uid) == stored
        before = c.total_changes
        save_draft(c, uid, {**stored, "pack_tags": ["冒险"]}, expected=stored)
        assert c.total_changes - before == 3  # only two tag deletions and one insertion
        reordered = {**stored, "mods": list(reversed(stored["mods"])), "locks": stored["mods"]}
        save_draft(c, uid, reordered)
        assert load_draft(c, uid) == reordered
        save_draft(c, uid, initial, expected=reordered)

    def export():
        url = client.post("/api/pack/export").json()["url"]
        with zipfile.ZipFile(io.BytesIO(client.get(url).content)) as bundle:
            return json.loads(bundle.read("modrinth.index.json"))

    projects = "/api/pack/projects"
    revision = client.get(projects).json()["revision"]
    result = client.post(projects + "/create", json={
        "name": "林地探险", "version_name": "暑期版", "revision": revision})
    assert result.is_success, result.text
    manifest = export()
    assert manifest["name"] == "林地探险" and manifest["versionId"] == "暑期版"
    assert len(manifest["files"]) == 2
    with db.connect() as c:
        changed = load_draft(c, uid)
        changed["pack_tags"] = ["冒险"]
        save_draft(c, uid, changed)
    assert export()["versionId"] == "暑期版-draft"
    with db.connect() as c:
        changed["pins"]["sodium"].pop("file")
        save_draft(c, uid, changed)
    assert client.post("/api/pack/export").status_code == 422
    print("PASS relational pack items, pins, tags, chat isolation, rollback, stale edits and versioned exports.")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        os.environ["ATLAS_DATA"] = folder
        os.environ["ATLAS_MVP_ROOT"] = str(Path(folder) / "game")
        from atlas.server import app

        assert Path(app.state.db.path).is_relative_to(Path(folder))
        verify(app)
