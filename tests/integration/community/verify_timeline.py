"""Isolated verification for unedited real WebM upload, multi-timestamp Mod markers, spotlight boxes, and auto video frame detection."""
import base64
import io
import os
import tempfile

from fastapi.testclient import TestClient
from PIL import Image

with tempfile.TemporaryDirectory() as directory:
    os.environ["ATLAS_DATA"] = directory
    from atlas.core.paths import FRONTEND
    from atlas.core.paths import PROJECT_ROOT as BASE
    from scripts.seed import app, seed

    seed()
    client = TestClient(app)
    r = client.post("/api/auth/login", json={"username": "alice", "password": "Alice123!"})
    assert r.status_code == 200, r.text

    # 1. Verify seeded unedited 1.20.1 JEI showcase post has WebM media and truthful JEI marker + box
    posts = client.get("/api/posts", params={"q": "JEI 实时检索", "page_size": 10})
    assert posts.status_code == 200, posts.text
    items = posts.json()["items"]
    assert len(items) == 1, items
    showcase = items[0]
    assert len(showcase["mod_markers"]) == 1, showcase["mod_markers"]
    assert showcase["mod_markers"][0]["second"] == 2
    assert showcase["mod_markers"][0]["mod_slug"] == "jei"
    assert isinstance(showcase["mod_markers"][0].get("box"), list) and len(showcase["mod_markers"][0]["box"]) == 4
    assert showcase["mod_slug"] == "jei" and showcase["effect_second"] == 2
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
                {"second": 10, "mod_slug": "jei", "label": "配方查询", "box": [0.64, 0.04, 0.99, 0.95]},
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
    assert post["mod_markers"][1]["box"] == [0.64, 0.04, 0.99, 0.95]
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

    plain = client.put(f"/api/posts/{post['id']}", json={"content": "只编辑正文", "media_ids": [media_id]})
    assert plain.json()["mod_markers"] == updated.json()["mod_markers"]

    bad = client.post(
        "/api/posts",
        json={"content": "无效模组测试", "mod_markers": [{"second": 1, "mod_slug": "not-a-real-mod", "label": "无"}]},
    )
    assert bad.status_code == 422, bad.text

    bad_box = client.post(
        "/api/posts",
        json={"content": "无效框选坐标测试", "mod_markers": [{"second": 1, "mod_slug": "sodium", "label": "坏框", "box": [0.8, 0.2, 0.3, 0.9]}]},
    )
    assert bad_box.status_code == 422, bad_box.text

    # 5. Legacy single mod_slug + effect_second compatibility
    legacy = client.post(
        "/api/posts",
        json={"content": "旧接口兼容", "mod_slug": "sodium", "effect_second": 5},
    )
    assert legacy.status_code == 201, legacy.text
    assert legacy.json()["mod_slug"] == "sodium" and legacy.json()["effect_second"] == 5

    # 6. Verify POST /api/vision/analyze-video real frame detection & strict zero-false-positive on blank frames
    def img_to_b64(img: Image.Image) -> str:
        buf = io.BytesIO()
        img.convert("RGB").save(buf, "JPEG", quality=88)
        return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()

    jei_b64 = img_to_b64(Image.open(FRONTEND / "images/jei-scene.jpg"))
    sod_b64 = img_to_b64(Image.open(FRONTEND / "images/sodium-scene.jpg"))
    detect_resp = client.post(
        "/api/vision/analyze-video",
        json={
            "online": False,
            "frames": [
                {"second": 2, "image": jei_b64},
                {"second": 7, "image": sod_b64},
            ],
        },
    )
    assert detect_resp.status_code == 200, detect_resp.text
    detect_data = detect_resp.json()
    assert detect_data["analyzed_frames"] == 2
    slugs = [m["mod_slug"] for m in detect_data["markers"]]
    assert "jei" in slugs and "sodium" in slugs, detect_data
    for m in detect_data["markers"]:
        assert isinstance(m.get("box"), list) and len(m["box"]) == 4
        assert m.get("confidence", 0) >= 0.58

    blank_dark = img_to_b64(Image.new("RGB", (640, 480), (20, 20, 20)))
    blank_grey = img_to_b64(Image.new("RGB", (640, 480), (140, 140, 140)))
    empty_resp = client.post(
        "/api/vision/analyze-video",
        json={"online": False, "frames": [{"second": 0, "image": blank_dark}, {"second": 3, "image": blank_grey}]},
    )
    assert empty_resp.status_code == 200, empty_resp.text
    assert empty_resp.json()["markers"] == [], empty_resp.json()

    bad_img = client.post(
        "/api/vision/analyze-video",
        json={"online": False, "frames": [{"second": 0, "image": "not-valid-base64-payload-123456"}]},
    )
    assert bad_img.status_code == 422, bad_img.text

    print("PASS: Unedited 1.20.1 WebM showcase, mod_markers + spotlight box CRUD, and automatic video frame Mod detection.")
