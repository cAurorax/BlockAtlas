"""Isolated regression tests for player profile settings, preset avatars, and custom avatar upload."""
from __future__ import annotations

import io
import os
import tempfile
from pathlib import Path

from fastapi.testclient import TestClient
from PIL import Image

with tempfile.TemporaryDirectory() as tmp:
    os.environ["ATLAS_DATA"] = str(Path(tmp) / "data")
    os.environ["ATLAS_MVP_ROOT"] = str(Path(tmp) / "mvp")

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

    # 1. Default profile & presets list
    me = ok(alice.get("/api/me/profile"))
    assert me["username"] == "alice"
    assert me["avatar_url"].startswith("/static/images/player-")
    assert len(me["presets"]) == 20
    for i, preset in enumerate(me["presets"]):
        url = preset["url"]
        assert url == f"/static/images/player-{i}.png"
        image = Image.open(io.BytesIO(alice.get(url).content))
        assert image.width == image.height and image.format == "PNG"
        assert ok(alice.put("/api/me/profile", json={"avatar": url}))["avatar_url"] == url
    assert ok(alice.get("/api/me/profile"))["avatar_url"] == "/static/images/player-19.png"
    assert alice.put("/api/me/profile", json={"avatar": "/static/images/player-20.png"}).status_code == 422
    assert me["default_visibility"] == "public"

    # 2. Update nickname, bio, mc_id, playstyle, default_visibility, preset avatar
    updated = ok(
        alice.put(
            "/api/me/profile",
            json={
                "nickname": "星夜林地巡游者",
                "bio": "专注生存与光影整合包研究。",
                "mc_id": "Alice_MC20",
                "playstyle": "光影摄影",
                "default_visibility": "friends",
                "avatar": "/static/images/player-3.png",
            },
        )
    )
    assert updated["nickname"] == "星夜林地巡游者"
    assert updated["bio"] == "专注生存与光影整合包研究。"
    assert updated["mc_id"] == "Alice_MC20"
    assert updated["playstyle"] == "光影摄影"
    assert updated["default_visibility"] == "friends"
    assert updated["avatar_url"] == "/static/images/player-3.png"

    # 3. Validation checks
    bad_mc = alice.put("/api/me/profile", json={"mc_id": "bad id!"})
    assert bad_mc.status_code == 422, bad_mc.text
    bad_av = alice.put("/api/me/profile", json={"avatar": "/static/images/other.png"})
    assert bad_av.status_code == 422, bad_av.text

    # 4. Upload custom avatar -> normalized 256x256 PNG and served cleanly
    buf = io.BytesIO()
    Image.new("RGB", (400, 240), (36, 168, 112)).save(buf, format="PNG")
    up = ok(
        alice.post(
            "/api/me/avatar",
            files={"file": ("my_avatar.png", buf.getvalue(), "image/png")},
        )
    )
    av_url = up["avatar_url"]
    assert av_url.startswith("/api/avatars/") and av_url.endswith(".png"), av_url

    img_resp = alice.get(av_url)
    assert img_resp.status_code == 200
    with Image.open(io.BytesIO(img_resp.content)) as stored:
        assert stored.size == (256, 256), stored.size

    # 5. Bad image upload rejected
    bad_img = alice.post(
        "/api/me/avatar",
        files={"file": ("not_img.png", b"not-an-image", "image/png")},
    )
    assert bad_img.status_code == 422, bad_img.text

    # 6. Profiles map reflects updated avatar & metadata to other players
    pmap = ok(bob.get("/api/profiles/map"))
    alice_entry = pmap[str(me["id"])]
    assert alice_entry["avatar_url"] == av_url
    assert alice_entry["mc_id"] == "Alice_MC20"
    assert alice_entry["playstyle"] == "光影摄影"
    assert alice_entry["bio"] == "专注生存与光影整合包研究。"

print("verify_profiles: ALL PASSED")
