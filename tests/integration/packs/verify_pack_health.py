"""Verify pack health, version snapshots, independent comparisons and access control."""
from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

from fastapi.testclient import TestClient

with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    os.environ["ATLAS_DATA"] = str(root / "data")
    os.environ["ATLAS_MVP_ROOT"] = str(root / "mvp")
    os.environ["ATLAS_ALLOW_REMOTE_LAUNCH"] = "1"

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
    # 1. Pack Health Dashboard
    # ------------------------------------------------------------------ #
    h0 = ok(alice.get("/api/pack/health"))
    assert h0["mod_count"] == 1
    assert len(h0["dimensions"]) == 5
    dim_map = {d["key"]: d["score"] for d in h0["dimensions"]}
    assert dim_map["dependency"] == 100
    assert dim_map["compatibility"] == 100
    assert dim_map["performance"] >= 80

    # A Fabric API dependency is managed, but Sodium is optional and missing, plus low manual memory & community failures
    db = app.state.db
    with db.connect() as c:
        alice_uid = c.execute("SELECT id FROM users WHERE username='alice'").fetchone()[0]
        bob_uid = c.execute("SELECT id FROM users WHERE username='bob'").fetchone()[0]
        carol_uid = c.execute("SELECT id FROM users WHERE username='carol'").fetchone()[0]
        from atlas.packs.service import load_draft, save_draft
        save_draft(c, alice_uid, {"mods": ["jei"], "last": "测试缺陷草稿"})
        jei_ver = json.loads(c.execute("SELECT data FROM resources WHERE slug='jei'").fetchone()[0])["version"]
        c.execute(
            "INSERT OR REPLACE INTO fieldtests VALUES(?,?,?,?,?,?)",
            (bob_uid, "jei", jei_ver, "异常", "测试异常 1", "2026-12-03T00:00:00Z"),
        )
        c.execute(
            "INSERT OR REPLACE INTO fieldtests VALUES(?,?,?,?,?,?)",
            (carol_uid, "jei", jei_ver, "未启动", "测试异常 2", "2026-12-03T00:01:00Z"),
        )

    ok(
        alice.put(
            "/api/launch/settings",
            json={
                "memory_mode": "manual",
                "memory_mb": 1024,
                "width": 1280,
                "height": 720,
                "jvm_args": "",
                "java_path": "",
                "username": "Alice",
            },
        )
    )

    h1 = ok(alice.get("/api/pack/health"))
    issue_ids = {i["id"] for i in h1["issues"]}
    assert "missing-deps" not in issue_ids
    assert {"missing-sodium", "low-memory", "risky-community-mods"} <= issue_ids, issue_ids

    # Apply one-click fixes
    f1 = ok(alice.post("/api/pack/health/fix", json={"action": "fix_deps"}))
    assert "fabric-api" not in f1["draft"]["mods"]
    assert f1["health"]["stats"]["missing_deps"] == 0

    f2 = ok(alice.post("/api/pack/health/fix", json={"action": "add_perf"}))
    assert "sodium" in f2["draft"]["mods"]
    assert not any(i["id"] == "missing-sodium" for i in f2["health"]["issues"])

    f3 = ok(alice.post("/api/pack/health/fix", json={"action": "auto_memory"}))
    assert not any(i["id"] == "low-memory" for i in f3["health"]["issues"])
    assert f3["health"]["score"] > h1["score"]

    # Reset back to defective draft + low manual memory and test optimize_all
    with db.connect() as c:
        save_draft(c, alice_uid, {"mods": ["jei"], "last": "测试缺陷草稿2"})
    ok(
        alice.put(
            "/api/launch/settings",
            json={
                "memory_mode": "manual",
                "memory_mb": 1024,
                "width": 1280,
                "height": 720,
                "jvm_args": "",
                "java_path": "",
                "username": "Alice",
            },
        )
    )
    opt = ok(alice.post("/api/pack/health/fix", json={"action": "optimize_all"}))
    assert "fabric-api" not in opt["draft"]["mods"] and "sodium" in opt["draft"]["mods"]
    assert opt["health"]["stats"]["missing_deps"] == 0
    assert not any(i["id"] == "low-memory" for i in opt["health"]["issues"])

    # Conflict drops compatibility score and creates declared-conflicts issue
    with db.connect() as c:
        c.execute(
            "INSERT OR REPLACE INTO resources VALUES(?,?)",
            (
                "conflict-x",
                json.dumps(
                    {
                        "slug": "conflict-x",
                        "title": "Conflict X",
                        "version": "1.0",
                        "id": "cx",
                        "source": "https://modrinth.com/mod/conflict-x",
                        "required": [],
                        "conflicts": ["sodium"],
                        "file": {"path": "mods/cx.jar", "hashes": {}, "downloads": []},
                    }
                ),
            ),
        )
        s = load_draft(c, alice_uid)
        s["mods"].append("conflict-x")
        save_draft(c, alice_uid, s)

    h_conflict = ok(alice.get("/api/pack/health"))
    assert any(i["id"] == "declared-conflicts" for i in h_conflict["issues"])
    compat_score = next(d["score"] for d in h_conflict["dimensions"] if d["key"] == "compatibility")
    assert compat_score <= 60

    # ------------------------------------------------------------------ #
    # 2. Copying versions is independent of loading. Only related posts are exposed.
    # ------------------------------------------------------------------ #
    posts = ok(alice.get("/api/posts"))["items"]
    bob_post = next(p for p in posts if "林场日志" in p["content"])
    original = bob_post["pack"]["id"]
    source = f"/api/posts/{bob_post['id']}/packs/{original}"
    assert alice.get("/api/packs/tree").status_code == 404
    tree = ok(alice.get(source + "/tree"))
    assert tree["current_id"] == original and len(tree["nodes"]) >= 3
    assert "parent_vid" not in ok(alice.get(source))
    assert ok(bob.get(source))["can_update"] and not ok(alice.get(source))["can_update"]
    assert alice.put(f"/api/posts/{bob_post['id']}",json={"attach_pack":True,"content":"不可编辑"}).status_code == 403
    before = ok(alice.get("/api/pack"))
    copied = ok(alice.post(source + "/preset"))
    assert ok(alice.post(source + "/derive"))["id"] == copied["id"]
    assert before == ok(alice.get("/api/pack"))
    assert ok(alice.get(source))["saved"] == copied["name"] and not ok(bob.get(source))["saved"]
    derived = ok(alice.post(f"/api/pack/presets/{copied['id']}/load"))
    assert derived["origin"]["version_id"] == original
    assert derived["diff"] == {"added": [], "removed": []}
    ok(alice.post("/api/pack/action", json={"op": "add", "value": "appleskin"}))
    assert ok(alice.get("/api/pack"))["diff"]["added"] == ["appleskin"]
    data = {"content": "基于林场日志拓展饱食显示", "attach_pack": True}
    published = ok(alice.post("/api/posts", json=data))
    url = f"/api/posts/{published['id']}"
    first = published["pack"]["id"]
    compare = ok(alice.get(f"/api/packs/compare?a={first}&b={original}"))
    assert [m["slug"] for m in compare["only_a"]] == ["appleskin"]
    assert not compare["only_b"]
    assert "parent_vid" not in compare["a"] and "diff_from_parent" not in compare["a"]

    # A new post branches off a copied version; updates extend the new post.
    assert ok(alice.put(url, json=data))["pack"]["id"] == first
    ok(alice.post("/api/pack/action", json={"op": "add", "value": "jei"}))
    second = ok(alice.put(url, json=data))["pack"]["id"]
    with db.connect() as c:
        assert c.execute("SELECT parent_vid FROM pack_versions WHERE id=?", (first,)).fetchone()[0] == original
        assert c.execute("SELECT parent_vid FROM pack_versions WHERE id=?", (second,)).fetchone()[0] == first
    chain = {v["id"]:v["parent_vid"] for v in ok(bob.get(source+"/tree"))["nodes"]}
    assert chain[second] == first and chain[first] == original
    v1 = ok(bob.get(f"{url}/packs/{first}"))
    assert [v["id"] for v in v1["versions"]] == [second, first]
    assert "jei" not in {m["slug"] for m in v1["mods"]}
    diff = ok(bob.get(f"/api/packs/compare?a={first}&b={second}"))
    assert [m["slug"] for m in diff["only_b"]] == ["jei"]
    assert diff["a"]["rev"] == 1 and diff["b"]["rev"] == 2
    ok(alice.put(url, json={**data, "visibility": "private"}))
    assert bob.get(f"{url}/packs/{first}").status_code == 404
    assert bob.get(f"{url}/packs/{first}/tree").status_code == 404
    assert bob.post(f"{url}/packs/{first}/preset").status_code == 404
    assert not {first,second}.intersection(x["id"] for x in ok(bob.get(source+"/tree"))["nodes"])
    assert bob.get(f"/api/packs/compare?a={first}&b={original}").status_code == 404
    assert bob.get(f"/api/packs/compare?a={original}&b={second}").status_code == 404
    assert ok(alice.get(f"{url}/packs/{second}"))["id"] == second
    # A published, copied and explicitly loaded version must include the original shader,
    # locks and labels without exposing paths, even if the sender has changed their draft.
    with db.connect() as c:
        state = load_draft(c, alice_uid)
        state.update(locks=["sodium"], shaders=["sky-1"], pack_tags=["科技","光影"],
                     shader_pins={"sky-1":{"title":"Sky","version":"1","local_path":"C:/private/path"}})
        save_draft(c, alice_uid, state)
    third = ok(alice.put(url, json={**data, "visibility":"public"}))["pack"]["id"]
    assert third != second
    release = f"{url}/packs/{third}"
    copied = ok(bob.post(release + "/preset"))
    assert copied["pack_tags"] == ["科技","光影"]
    assert ok(bob.get(release))["shaders"][0]["title"] == "Sky"
    loaded = ok(bob.post(f"/api/pack/presets/{copied['id']}/load"))
    assert loaded["shaders"] == ["sky-1"] and loaded["locks"] == ["sodium"]
    assert "private/path" not in str(loaded)
    # Both ends can be public while the post connecting them is friends-only.
    child = ok(bob.post("/api/posts", json={"content":"公开分支","attach_pack":True}))
    child_id = child["pack"]["id"]
    branch = f"/api/posts/{child['id']}/packs/{child_id}"
    ok(alice.put(url, json={**data, "visibility":"friends"}))
    carol = login("carol", "Carol123!")
    assert third in {n["id"] for n in ok(bob.get(branch+"/tree"))["nodes"]}
    assert carol.get(release).status_code == 404
    assert carol.get(release + "/tree").status_code == 404
    assert carol.post(release + "/preset").status_code == 404
    detached = ok(carol.get(branch+"/tree"))
    assert detached["root_id"] == child_id and detached["nodes"][0]["parent_vid"] is None
    assert len(detached["nodes"]) == 1 and "基于林场日志" not in str(detached)
    assert child_id not in {n["id"] for n in ok(carol.get(source+"/tree"))["nodes"]}
    assert carol.get(f"/api/packs/compare?a={child_id}&b={third}").status_code == 404
    with db.connect() as c:
        c.execute("UPDATE posts SET hidden=1 WHERE id=?", (published["id"],))
    assert bob.get(release + "/tree").status_code == 404
    assert ok(bob.get(branch+"/tree"))["root_id"] == child_id
    with db.connect() as c:
        c.execute("UPDATE posts SET hidden=0 WHERE id=?", (published["id"],))
    assert ok(alice.delete(url))["ok"]
    assert ok(bob.post(f"/api/pack/presets/{copied['id']}/load"))["shaders"] == ["sky-1"]
    print("PASS: immutable releases, preset copies, lineage, labels, shader pins, comparison and privacy.")
