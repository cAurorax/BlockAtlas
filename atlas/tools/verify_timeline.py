"""Isolated verification for WebM real-video upload, multi-timestamp Mod markers with spotlight boxes, and seeded showcase post."""
import os
import tempfile
from fastapi.testclient import TestClient

with tempfile.TemporaryDirectory() as directory:
    os.environ["ATLAS_DATA"] = directory
    from atlas.seed import BASE, app, seed

    seed()
    client = TestClient(app)
    r = client.post("/api/auth/login", json={"username": "alice", "password": "Alice123!"})
    assert r.status_code == 200, r.text

    # 1. Verify seeded real Minecraft gameplay showcase post has 4 frame-aligned sorted markers with boxes and WebM media
    posts = client.get("/api/posts", params={"q": "实机漫游实录", "page_size": 10})
    assert posts.status_code == 200, posts.text
    items = posts.json()["items"]
    assert len(items) == 1, items
    showcase = items[0]
    assert len(showcase["mod_markers"]) == 4, showcase["mod_markers"]
    assert [m["second"] for m in showcase["mod_markers"]] == [4, 6, 9, 11]
    assert [m["mod_slug"] for m in showcase["mod_markers"]] == ["jei", "fallingtree", "sodium", "appleskin"]
    assert all(isinstance(m.get("box"), list) and len(m["box"]) == 4 for m in showcase["mod_markers"]), showcase["mod_markers"]
    assert showcase["mod_slug"] == "jei" and showcase["effect_second"] == 4
    assert showcase["media"][0]["kind"] == "video"

    media_url = showcase["media"][0]["url"]
    full_resp = client.get(media_url)
    assert full_resp.status_code == 200 and "video/webm" in full_resp.headers.get("content-type", "")
    range_resp = client.get(media_url, headers={"Range": "bytes=0-1023"})
    assert range_resp.status_code == 206 and len(range_resp.content) == 1024

    # 2. Verify uploading real WebM video via POST /api/media
    webm_bytes = (BASE / "mc-demo/assets/minecraft-showcase.webm").read_bytes()
    up = client.post("/api/media", files={"file": ("gameplay.webm", webm_bytes, "video/webm")})
    assert up.status_code == 201, up.text
    media_id = up.json()["id"]
    assert up.json()["kind"] == "video"

    # 3. Create a post with unsorted mod_markers + spotlight boxes and verify sorting, deduplication & enrichment
    created = client.post(
        "/api/posts",
        json={
            "content": "多时间点测试视频",
            "media_ids": [media_id],
            "visibility": "public",
            "mod_markers": [
                {"second": 10, "mod_slug": "jei", "label": "配方查询", "box": [0.3, 0.15, 0.7, 0.8]},
                {"second": 2, "mod_slug": "fallingtree", "label": "连锁伐木", "box": [0.05, 0.2, 0.45, 0.6]},
                {"second": 2, "mod_slug": "fallingtree", "label": "重复忽略"},
            ],
        },
    )
    assert created.status_code == 201, created.text
    post = created.json()
    assert len(post["mod_markers"]) == 2
    assert [m["second"] for m in post["mod_markers"]] == [2, 10]
    assert [m["mod_slug"] for m in post["mod_markers"]] == ["fallingtree", "jei"]
    assert post["mod_markers"][0]["label"] == "连锁伐木"
    assert post["mod_markers"][0]["title"] == "FallingTree"
    assert post["mod_markers"][0]["box"] == [0.05, 0.2, 0.45, 0.6]
    assert post["mod_markers"][1]["box"] == [0.3, 0.15, 0.7, 0.8]
    assert post["mod_slug"] == "fallingtree" and post["effect_second"] == 2

    # 4. Update mod_markers via PUT, reject invalid mod_slug and invalid box coordinates
    updated = client.put(
        f"/api/posts/{post['id']}",
        json={
            "content": "多时间点测试视频（已更新）",
            "media_ids": [media_id],
            "visibility": "public",
            "mod_markers": [{"second": 6, "mod_slug": "appleskin", "label": "饱食度显示", "box": [0.3, 0.8, 0.7, 0.99]}],
        },
    )
    assert updated.status_code == 200, updated.text
    assert len(updated.json()["mod_markers"]) == 1
    assert updated.json()["mod_slug"] == "appleskin" and updated.json()["effect_second"] == 6
    assert updated.json()["mod_markers"][0]["box"] == [0.3, 0.8, 0.7, 0.99]

    bad = client.post(
        "/api/posts",
        json={
            "content": "无效模组测试",
            "mod_markers": [{"second": 1, "mod_slug": "not-a-real-mod", "label": "无"}],
        },
    )
    assert bad.status_code == 422, bad.text

    bad_box = client.post(
        "/api/posts",
        json={
            "content": "无效框选坐标测试",
            "mod_markers": [{"second": 1, "mod_slug": "sodium", "label": "坏框", "box": [0.8, 0.2, 0.3, 0.9]}],
        },
    )
    assert bad_box.status_code == 422, bad_box.text

    bad_box_range = client.post(
        "/api/posts",
        json={
            "content": "越界框选坐标测试",
            "mod_markers": [{"second": 1, "mod_slug": "sodium", "label": "越界", "box": [0.1, 0.2, 1.2, 0.9]}],
        },
    )
    assert bad_box_range.status_code == 422, bad_box_range.text

    # 5. Legacy single mod_slug + effect_second compatibility
    legacy = client.post(
        "/api/posts",
        json={"content": "旧接口兼容", "mod_slug": "sodium", "effect_second": 5},
    )
    assert legacy.status_code == 201, legacy.text
    assert legacy.json()["mod_slug"] == "sodium" and legacy.json()["effect_second"] == 5
    assert len(legacy.json()["mod_markers"]) == 1 and legacy.json()["mod_markers"][0]["second"] == 5

    print("PASS: WebM upload/range playback, multi-timestamp mod_markers + spotlight box CRUD, sorting, enrichment, and legacy fallback.")
