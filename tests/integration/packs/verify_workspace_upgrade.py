"""Isolated regression tests for Mod sync, presets/.mrpack import, vision cloud search, and notifications."""
from __future__ import annotations

import hashlib
import io
import json
import os
import tempfile
import time
import urllib.request
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    data_dir = root / "data"
    game_root = root / "mvp"
    os.environ["ATLAS_DATA"] = str(data_dir)
    os.environ["ATLAS_MVP_ROOT"] = str(game_root)
    os.environ["ATLAS_ALLOW_REMOTE_LAUNCH"] = "1"

    from atlas.ai import vision
    from atlas.launch import mods_sync
    from scripts.seed import app, seed

    seed()

    def login(username: str, password: str) -> TestClient:
        c = TestClient(app)
        resp = c.post("/api/auth/login", json={"username": username, "password": password})
        assert resp.is_success, resp.text
        return c

    def ok(resp):
        assert resp.is_success, f"{resp.status_code}: {resp.text}"
        return resp.json()

    alice = login("alice", "Alice123!")
    bob = login("bob", "Bob12345!")

    # ------------------------------------------------------------------ #
    # 1. Draft-to-game .minecraft/mods sync
    # ------------------------------------------------------------------ #
    from tests.support.installed import fake_runtime
    assert alice.post("/api/launch/mods/sync", json={}).status_code == 409
    from tests.support.installed import mod_jar, test_fabric
    mods_sync.fabric_release = lambda: test_fabric(mod_jar("fabric-api"))
    mods_dir = fake_runtime() / "mods"
    mods_dir.mkdir(parents=True, exist_ok=True)
    extra_jar = mods_dir / "old-mod.jar"
    extra_jar.write_bytes(b"stale-jar")

    plan = ok(alice.get("/api/launch/mods/plan"))["plan"]
    assert plan["total_selected"] == 2
    assert plan["missing_count"] == 2
    assert plan["extra_count"] == 1
    assert not plan["in_sync"]

    # Loopback guard rejects remote callers when ATLAS_ALLOW_REMOTE_LAUNCH is unset
    with patch.dict(os.environ, {"ATLAS_ALLOW_REMOTE_LAUNCH": "0"}):
        denied = alice.post("/api/launch/mods/sync", json={"remove_extra": False})
        assert denied.status_code == 403

    # Direct unit test: hash mismatch fails safely without writing the target jar
    fake_bytes = mod_jar("test-sync-mod")
    good_sha512 = hashlib.sha512(fake_bytes).hexdigest()
    test_entry = {
        "slug": "test-sync-mod",
        "title": "Test Sync Mod",
        "version": "1.0.0",
        "file": {
            "path": "mods/test-sync-mod-1.0.0.jar",
            "hashes": {"sha512": good_sha512},
            "downloads": ["https://cdn.modrinth.com/data/test/versions/1/test-sync-mod-1.0.0.jar"],
            "fileSize": len(fake_bytes),
        },
    }
    with patch.object(mods_sync, "verify_downloads"):
        bad_task = mods_sync.SyncTask()
        bad_res = mods_sync.sync_mods_to_dir(
            [test_entry],
            remove_extra=False,
            task=bad_task,
            downloader=lambda _url: b"corrupted",
        )
        assert bad_res["status"] == "failed"
        assert not (mods_dir / "test-sync-mod-1.0.0.jar").exists()

        # Valid download succeeds and removes extra jars when requested
        good_task = mods_sync.SyncTask()
        good_res = mods_sync.sync_mods_to_dir(
            [test_entry],
            remove_extra=True,
            task=good_task,
            downloader=lambda url: mod_jar("fabric-api") if "/P7dR8mSH/" in url else fake_bytes,
        )
        assert good_res["status"] == "success"
        assert good_res["downloaded"] == 2
        assert good_res["removed"] == 1
        assert (mods_dir / "test-sync-mod-1.0.0.jar").is_file()
        assert not extra_jar.exists()

    # HTTP route syncs alice's draft using mocked CDN stream + matching hashes in DB
    db = app.state.db
    jar_map = {}
    with db.connect() as c:
        for slug in ("fabric-api", "sodium"):
            row = json.loads(c.execute("SELECT data FROM resources WHERE slug=?", (slug,)).fetchone()[0])
            payload = mod_jar(slug)
            row["file"]["fileSize"] = len(payload)
            row["file"]["hashes"] = {"sha512": hashlib.sha512(payload).hexdigest()}
            jar_map[row["file"]["downloads"][0]] = payload
            c.execute("UPDATE resources SET data=? WHERE slug=?", (json.dumps(row), slug))

    with patch.object(mods_sync, "verify_downloads"), patch.object(mods_sync, "_open_download", side_effect=lambda u: io.BytesIO(jar_map[u])):
        assert alice.post("/api/launch/mods/sync", json={"remove_extra": True}).status_code == 409
        revision = ok(alice.get("/api/launch/sync/plan"))["revision"]
        sync_resp = alice.post("/api/launch/sync", json={"revision": revision, "confirm_removal": True})
        assert sync_resp.status_code == 202, sync_resp.text
        for _ in range(40):
            polled = ok(alice.get("/api/launch/mods/plan"))
            if polled["task"]["status"] != "running":
                break
            time.sleep(0.05)
    assert polled["task"]["status"] == "success", polled
    assert polled["plan"]["in_sync"] is True
    assert polled["plan"]["synced_count"] == 2

    # ------------------------------------------------------------------ #
    # 2. Multi-pack presets & .mrpack import
    # ------------------------------------------------------------------ #
    p1 = ok(alice.post("/api/pack/presets", json={"name": "轻量基础", "note": "基础帧率"}))
    assert p1["count"] == 1
    ok(alice.post("/api/pack/action", json={"op": "add", "value": "jei"}))
    p2 = ok(alice.post("/api/pack/presets", json={"name": "配方增强"}))
    assert p2["count"] == 2
    presets = ok(alice.get("/api/pack/presets"))["items"]
    assert {item["name"] for item in presets} >= {"轻量基础", "配方增强"}

    loaded = ok(alice.post(f"/api/pack/presets/{p1['id']}/load"))
    assert len(loaded["mods"]) == 1
    undone = ok(alice.post("/api/pack/action", json={"op": "undo"}))
    assert "jei" in undone["mods"]

    ok(alice.delete(f"/api/pack/presets/{p2['id']}"))
    assert alice.post(f"/api/pack/presets/{p2['id']}/load").status_code == 404

    # Export current draft as .mrpack and re-import via /api/pack/import-mrpack
    exported = ok(alice.post("/api/pack/export"))
    mrpack_bytes = alice.get(exported["url"]).content
    ok(alice.post("/api/pack/action", json={"op": "remove", "value": "jei"}))
    imported = ok(
        alice.post(
            "/api/pack/import-mrpack",
            files={"file": ("BlockAtlas.mrpack", mrpack_bytes, "application/zip")},
        )
    )
    assert set(imported["draft"]["mods"]) == {"sodium", "jei"}

    # Import uncached Modrinth CDN item via mocked catalog_service.ensure_cached
    uncached_entry = {
        "slug": "zoomify",
        "title": "Zoomify",
        "description": "Zoom mod",
        "icon": "",
        "version": "2.11.2",
        "id": "verZoom1",
        "source": "https://modrinth.com/mod/zoomify/version/verZoom1",
        "required": ["fabric-api"],
        "conflicts": [],
        "file": {
            "path": "mods/Zoomify-2.11.2.jar",
            "hashes": {"sha512": "abcd" * 32},
            "downloads": ["https://cdn.modrinth.com/data/w7ThoJFB/versions/verZoom1/Zoomify-2.11.2.jar"],
            "fileSize": 1000,
        },
    }
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr(
            "modrinth.index.json",
            json.dumps(
                {
                    "formatVersion": 1,
                    "game": "minecraft",
                    "name": "Zoom Pack",
                    "dependencies": {"minecraft": "1.20.1", "fabric-loader": "0.19.4"},
                    "files": [uncached_entry["file"]],
                }
            ),
        )
    with patch.object(
        app.state.catalog_service,
        "ensure_cached",
        return_value=(uncached_entry, [uncached_entry]),
    ):
        imp2 = ok(
            alice.post(
                "/api/pack/import-mrpack",
                files={"file": ("zoom.mrpack", buf.getvalue(), "application/zip")},
            )
        )
    assert set(imp2["draft"]["mods"]) == {"zoomify"}

    # Reject wrong Minecraft version
    bad_ver_buf = io.BytesIO()
    with zipfile.ZipFile(bad_ver_buf, "w") as zf:
        zf.writestr(
            "modrinth.index.json",
            json.dumps(
                {
                    "formatVersion": 1,
                    "game": "minecraft",
                    "name": "Old Pack",
                    "dependencies": {"minecraft": "1.19.4", "fabric-loader": "0.15.0"},
                    "files": [uncached_entry["file"]],
                }
            ),
        )
    bad_imp = alice.post(
        "/api/pack/import-mrpack",
        files={"file": ("old.mrpack", bad_ver_buf.getvalue(), "application/zip")},
    )
    assert bad_imp.status_code == 422

    # Reject conflicting mods inside .mrpack without altering draft
    with db.connect() as c:
        sodium_row = json.loads(c.execute("SELECT data FROM resources WHERE slug='sodium'").fetchone()[0])
        c.execute(
            "INSERT OR REPLACE INTO resources VALUES(?,?)",
            (
                "conflict-a",
                json.dumps(
                    {
                        "slug": "conflict-a",
                        "title": "Conflict A",
                        "version": "1.0",
                        "id": "cA",
                        "source": "https://modrinth.com/mod/conflict-a",
                        "required": [],
                        "conflicts": ["sodium"],
                        "file": {
                            "path": "mods/conflict-a.jar",
                            "hashes": {"sha1": "aaa111"},
                            "downloads": ["https://cdn.modrinth.com/data/cA/versions/v1/conflict-a.jar"],
                        },
                    }
                ),
            ),
        )
    conflict_buf = io.BytesIO()
    with zipfile.ZipFile(conflict_buf, "w") as zf:
        zf.writestr(
            "modrinth.index.json",
            json.dumps(
                {
                    "formatVersion": 1,
                    "game": "minecraft",
                    "name": "Bad Conflict Pack",
                    "dependencies": {"minecraft": "1.20.1", "fabric-loader": "0.19.4"},
                    "files": [
                        {"path": "mods/conflict-a.jar", "hashes": {"sha1": "aaa111"}, "downloads": []},
                        {
                            "path": "mods/sodium.jar",
                            "hashes": sodium_row["file"]["hashes"],
                            "downloads": [],
                        },
                    ],
                }
            ),
        )
    conflict_resp = alice.post(
        "/api/pack/import-mrpack",
        files={"file": ("conflict.mrpack", conflict_buf.getvalue(), "application/zip")},
    )
    assert conflict_resp.status_code == 422
    assert set(ok(alice.get("/api/pack"))["mods"]) == {"zoomify"}

    # ------------------------------------------------------------------ #
    # 3. Vision cloud search
    # ------------------------------------------------------------------ #
    img_bytes = (vision.ART / "jei-scene.jpg").read_bytes()

    def fake_vision(req, timeout):
        return io.BytesIO(
            json.dumps(
                {
                    "choices": [
                        {
                            "message": {
                                "content": json.dumps(
                                    {
                                        "observation": "右上角有小地图雷达",
                                        "matches": [{"slug": "jei", "reason": "配方"}],
                                        "search_queries": ["minimap"],
                                    }
                                )
                            }
                        }
                    ]
                }
            ).encode()
        )

    fake_cloud = {
        "query": "minimap",
        "translated": "minimap",
        "items": [
            {
                "slug": "xaeros-minimap",
                "title": "Xaero's Minimap",
                "description": "Minimap mod",
                "source": "https://modrinth.com/mod/xaeros-minimap",
                "icon": "",
                "downloads": 99999,
            }
        ],
    }
    with (
        patch.dict(
            os.environ,
            {"ATLAS_VISION_KEY": "k", "ATLAS_VISION_MODEL": "m", "ATLAS_VISION_URL": "https://example.invalid/v"},
        ),
        patch.object(urllib.request.OpenerDirector, "open", side_effect=fake_vision),
        patch.object(app.state.catalog_service, "search_online", return_value=fake_cloud),
    ):
        vres = ok(
            alice.post(
                "/api/vision/search",
                files={"image": ("s.jpg", img_bytes, "image/jpeg")},
                data={"box": "[0,0,1,1]", "online": "true", "cloud": "true"},
            )
        )
        assert vres["suggested_queries"] == ["minimap"]
        assert vres["cloud_matches"][0]["slug"] == "xaeros-minimap"
        lookup = ok(alice.get("/api/vision/cloud-lookup?q=minimap"))
        assert lookup["items"][0]["slug"] == "xaeros-minimap"

    # ------------------------------------------------------------------ #
    # 4. Global notification center
    # ------------------------------------------------------------------ #
    alice_id = ok(alice.get("/api/auth/me"))["id"]

    # Seeded data includes a pending friend request from carol -> alice and accepted alice <-> bob
    n1 = ok(alice.get("/api/notifications"))
    assert n1["counts"]["friends"] >= 1
    assert any(item["kind"] == "friend_request" for item in n1["items"])

    ok(bob.post(f"/api/chat/{alice_id}", json={"body": "一起测试新功能"}))
    ok(bob.post(f"/api/chat/{alice_id}/invite", json={"address": "127.0.0.1:25565", "note": "进服"}))

    post_alice = ok(alice.post("/api/posts", json={"content": "我的新整合包实测", "attach_pack": True}))
    ok(bob.post(f"/api/posts/{post_alice['id']}/comments", json={"content": "效果很棒"}))
    ok(
        bob.post(
            f"/api/posts/{post_alice['id']}/packs/{post_alice['pack']['id']}/trials",
            json={"outcome": "成功", "note": "稳定 120 FPS"},
        )
    )

    n2 = ok(alice.get("/api/notifications"))
    kinds = {item["kind"] for item in n2["items"]}
    assert {"friend_request", "dm", "invite", "comment", "trial"} <= kinds, kinds
    assert n2["counts"]["activity"] >= 2

    # Demo comments can include fractions of the second in which we mark them read.
    stamp = datetime.now(timezone.utc).replace(microsecond=500000)
    with db.connect() as c:
        c.execute("UPDATE comments SET created_at=? WHERE post_id=?", (stamp.isoformat(), post_alice["id"]))
    with patch("backend.auth.security.datetime") as clock:
        clock.now.return_value = stamp.replace(microsecond=999999)
        ok(alice.post("/api/notifications/read-all"))
    n3 = ok(alice.get("/api/notifications"))
    assert n3["counts"]["activity"] == 0

    print("PASS: mod sync, pack presets & .mrpack import, vision cloud search, and global notification center.")
