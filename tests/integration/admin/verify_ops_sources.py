"""Probe real job registries with isolated data and no game, network or AI provider."""
import json
import os
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event
from unittest.mock import patch

from fastapi.testclient import TestClient


def verify_chat(app, sources):
    from atlas.ai.conversations import turns as chat_turns

    ready, release = Event(), Event()

    def hold_worker():
        ready.set()
        assert release.wait(5)
        raise chat_turns.TurnStopped()

    with TestClient(app) as client, ThreadPoolExecutor(1) as pool:
        account = {"username": "chat_probe", "password": "Temporary123!"}
        assert client.post("/api/auth/register", json={**account, "nickname": "Probe"}).is_success
        assert client.post("/api/auth/login", json=account).is_success
        key = {"thread_id": "main", "request_id": "private-request"}
        with patch.object(chat_turns, "check", hold_worker):
            pending = pool.submit(client.post, "/api/pack/chat-stream", json={**key, "value": "private-question"})
            try:
                assert ready.wait(5)
                job, = sources.tasks()["items"]
                assert job["kind"] == "chat" and job["status"] == "running" and job["started_at"]
                assert "private" not in json.dumps(job)
                assert client.post("/api/pack/chat-stop", json=key).json()["stopped"]
                assert sources.tasks()["items"][0]["status"] == "cancelling"
            finally:
                release.set()
            assert pending.result(timeout=5).is_success
    assert sources.tasks()["items"] == []


def verify_cache(cache, sources):
    from atlas.resources.cache import Content

    release = Event()

    def refresh(signal):
        signal.set()
        assert release.wait(5)
        return Content(b"new")

    cache.ttl["search"] = 0
    try:
        # Occupy all three refresh workers. The fourth job must remain queued.
        for index in range(4):
            ready = Event()
            key = f"private-search-{index}"
            cache.get("search", key, lambda: Content(b"old"))
            assert cache.get("search", key, lambda event=ready: refresh(event)).data == b"old"
            if index < 3:
                assert ready.wait(5)
        jobs = sources.tasks()["items"]
        assert all(job["kind"] == "cache" and job["started_at"] for job in jobs)
        assert sorted(job["status"] for job in jobs) == ["queued", "running", "running", "running"]
        assert "private" not in json.dumps(jobs)
    finally:
        release.set()
    for _ in range(100):
        if not sources.tasks()["items"]:
            break
        time.sleep(.01)
    assert not sources.tasks()["items"]
    stats = sources.server()["cache"]
    assert stats["used_bytes"] == 12 and stats["entries"] == 4 and stats["refreshes"] == 4
    assert stats["hits"] == stats["misses"] == 4


def verify(root):
    from atlas.admin.ops_sources import SystemSources
    from atlas.application import create_application
    from backend.auth.security import now

    cloud = create_application(root / "community", mode="cloud")
    cloud_sources = SystemSources(cloud)
    assert cloud_sources.tasks() == {"local_enabled": False, "items": [], "unavailable": []}
    verify_chat(cloud, cloud_sources)
    verify_cache(cloud.state.resource_cache, cloud_sources)
    assert not (root / "game").exists()

    app = create_application(root / "data")
    sources = SystemSources(app)
    with patch.object(sources, "_started", sources._started - 5):
        server = sources.server()
        assert server["uptime_seconds"] >= 5
    assert server["threads"] > 0 and server["database"]["ok"] and server["database"]["size_bytes"] > 0
    assert server["disk"]["total_bytes"] > 0 and root.name not in json.dumps(server)
    with patch("atlas.admin.ops_sources.psutil", None):
        assert sources.server()["memory"]["used_bytes"] is None
    time.sleep(.26)
    assert 0 <= sources.server()["cpu_percent"] <= 100
    journal = app.state.launch_tasks.journal(2, "install")
    journal.record(dict(status="paused", started_at=now(), percent=53, detail="private-path"))
    sync = app.state.launch_tasks.journal(2, "sync")
    sync.record(dict(status="failed", started_at="private", finished_at=now(), percent="private", error="private"))
    tasks = sources.tasks()
    assert tasks["local_enabled"] and not tasks["unavailable"] and "private" not in json.dumps(tasks)
    running, failed = tasks["items"]
    assert running["kind"] == "install" and running["progress"] == 53 and running["started_at"]
    assert failed["kind"] == "sync" and failed["progress"] is None and failed["finished_at"]
    missing = root / "does-not-exist.sqlite3"
    with patch.object(app.state.launch_tasks.db, "path", missing), patch.object(app.state.db, "path", missing):
        assert sources.tasks()["unavailable"] == ["launcher"]
        assert not sources.server()["database"]["ok"]
        assert not missing.exists()
    print("PASS server probes, private launcher records, active chat cancellation, cache refresh and cloud isolation")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder).resolve()
        with patch.dict(os.environ, ATLAS_DATA=str(root / "data"), ATLAS_MVP_ROOT=str(root / "game"),
                        ATLAS_MODE="standalone"):
            verify(root)
