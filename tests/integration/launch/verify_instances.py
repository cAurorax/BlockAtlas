"""Temporary installations, same-name world isolation, and durable task recovery."""
import os
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from tests.support.installed import fake_runtime


def ok(response):
    assert response.is_success, (response.status_code, response.text[:300])
    return response.json()


def verify(tmp):
    from atlas.application import create_application
    from atlas.launch import mods_sync, runtime, spec
    from atlas.packs.service import save_draft
    from scripts.seed import app, seed

    seed()
    assert app.state.db.path.is_relative_to(tmp)
    assert spec.minecraft_dir().is_relative_to(tmp)
    launch = "/api/launch/"
    instances, tasks = launch + "instances", launch + "tasks"
    snapshots = "/api/worlds/atlas-pine-bay/snapshots"

    def login(service, username="alice", password="Alice123!"):
        client = TestClient(service, client=("127.0.0.1", 1234))
        ok(client.post("/api/auth/login", json={"username": username, "password": password}))
        return client

    def select(key):
        return ok(client.post(f"{instances}/{key}/select"))["state"]["instance_id"]

    def wait(kind):
        for _ in range(150):
            task = ok(client.get(launch + kind))["task"]
            if task["status"] not in runtime.InstallTask.ACTIVE:
                return task
            time.sleep(.03)
        raise AssertionError("task did not finish")

    client = login(app)
    fake_runtime()
    first = ok(client.get(instances))["active_id"]
    ok(client.put(launch + "settings", json={"width": 1911}))
    ok(client.post("/api/worlds/demo"))
    sid = ok(client.post(snapshots, json={"note": "first"}))["id"]
    sibling = spec.root_dir() / "another"
    body = {"name": "第二个安装", "path": str(sibling / ".minecraft")}
    other = ok(client.post(instances, json=body))["id"]
    assert first != other and first == spec.instance_id()
    assert ok(client.post(instances, json={"path": str(sibling)}))["id"] == other
    assert len(ok(client.get(instances))["items"]) == 2
    assert select(other) == other
    fake_runtime()
    assert ok(client.get(launch + "settings"))["settings"]["width"] == 1280
    ok(client.put(launch + "settings", json={"width": 1555}))
    ok(client.post("/api/worlds/demo"))
    assert ok(client.get(snapshots)) == []
    assert ok(client.get("/api/worlds"))["stats"]["snapshots"] == 0
    assert client.get(f"{snapshots}/{sid}/download").status_code == 404
    assert client.post(f"{snapshots}/{sid}/restore").status_code == 404
    assert client.delete(f"{snapshots}/{sid}").status_code == 404
    ok(client.post(snapshots, json={"note": "second"}))
    assert select(first) == first
    assert ok(client.get(launch + "settings"))["settings"]["width"] == 1911
    assert [s["note"] for s in ok(client.get(snapshots))] == ["first"]

    # Simulate a worker shutdown between two writes. Do not start a real download.
    journal = app.state.launch_tasks.journal(2, "install")
    journal.record({"task_id": journal.id, "status": "paused", "percent": 53})
    client.close()
    restarted = create_application(tmp / "data")
    client = login(restarted)
    stopped = wait("install")
    assert stopped["status"] == "interrupted" and stopped["percent"] == 53
    assert select(other) == other
    assert ok(client.get(tasks))["items"] == []
    assert client.post(f"{tasks}/{journal.id}/retry").status_code == 404
    assert select(first) == first
    with patch("atlas.launch.downloads.download_runtime", return_value=lambda: None) as job:
        ok(client.post(f"{tasks}/{journal.id}/retry"))
        done = wait("install")
        assert done["status"] == "success" and done["task_id"] != journal.id
        job.assert_called_once()
    assert ok(client.get(tasks))["items"][0]["retry_of"] == journal.id
    assert client.post(f"{tasks}/{done['task_id']}/retry").status_code == 409

    with restarted.state.db.connect() as c:
        save_draft(c, 2, {"mods": [], "shaders": [], "origin": {"commit_id": 9}})
    mods = spec.minecraft_dir() / "mods"
    mods.mkdir(exist_ok=True)
    from tests.support.installed import mod_jar, test_fabric
    mods_sync.fabric_release = test_fabric
    (mods.parent / test_fabric()["file"]["path"]).write_bytes(mod_jar("fabric-api"))
    unwanted = mods / "obsolete.jar"
    unwanted.write_bytes(b"test")
    sync = launch + "sync"
    revision = ok(client.get(sync + "/plan"))["revision"]
    with patch.object(mods_sync.Batch, "_publish", side_effect=OSError("fixture failure")):
        ok(client.post(sync, json={"revision": revision, "confirm_removal": True}))
        failed = wait("sync")
        assert failed["status"] == "failed" and unwanted.is_file()
    url = f"{tasks}/{failed['task_id']}/retry"
    assert client.post(url).status_code == 409 and unwanted.is_file()
    ok(client.post(url, json={"revision": revision, "confirm_removal": True}))
    assert wait("sync")["status"] == "success" and not unwanted.exists()
    assert ok(client.get(instances))["items"][0]["pack"]["source"]["commit_id"] == 9
    assert client.post(url, json={"revision": revision, "confirm_removal": True}).status_code == 409
    bob = login(restarted, "bob", "Bob12345!")
    assert ok(bob.get(instances))["items"][0]["pack"] is None
    assert ok(bob.get(tasks))["items"] == []
    assert ok(bob.get(sync))["task"]["status"] == "idle"
    assert ok(bob.get(launch + "install"))["task"]["status"] == "idle"
    assert bob.post(url).status_code == 404
    bob.close()
    client.close()
    print("PASS instance identity, settings, snapshots, interrupted install, sync retry and pack binding.")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory).resolve()
        with patch.dict(os.environ, ATLAS_DATA=str(root / "data"), ATLAS_MVP_ROOT=str(root / "game"),
                        ATLAS_MODE="standalone"):
            verify(root)
