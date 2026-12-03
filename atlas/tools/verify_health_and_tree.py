"""Isolated verification for Pack Health Dashboard and Pack Fork Tree Lineage."""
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

    from atlas.seed import app, seed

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
    assert h0["mod_count"] == 2
    assert len(h0["dimensions"]) == 5
    dim_map = {d["key"]: d["score"] for d in h0["dimensions"]}
    assert dim_map["dependency"] == 100
    assert dim_map["compatibility"] == 100
    assert dim_map["performance"] >= 80

    # Inject a draft missing fabric-api and sodium, plus low manual memory & community failures
    db = app.state.db
    with db.connect() as c:
        alice_uid = c.execute("SELECT id FROM users WHERE username='alice'").fetchone()[0]
        bob_uid = c.execute("SELECT id FROM users WHERE username='bob'").fetchone()[0]
        carol_uid = c.execute("SELECT id FROM users WHERE username='carol'").fetchone()[0]
        c.execute(
            "INSERT OR REPLACE INTO drafts VALUES(?,?)",
            (
                alice_uid,
                json.dumps(
                    {
                        "mods": ["jei"],
                        "locks": [],
                        "history": [],
                        "last": "测试缺陷草稿",
                        "messages": [],
                    }
                ),
            ),
        )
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
    assert {"missing-deps", "missing-sodium", "low-memory", "risky-community-mods"} <= issue_ids, issue_ids

    # Apply one-click fixes
    f1 = ok(alice.post("/api/pack/health/fix", json={"action": "fix_deps"}))
    assert "fabric-api" in f1["draft"]["mods"]
    assert f1["health"]["stats"]["missing_deps"] == 0

    f2 = ok(alice.post("/api/pack/health/fix", json={"action": "add_perf"}))
    assert "sodium" in f2["draft"]["mods"]
    assert not any(i["id"] == "missing-sodium" for i in f2["health"]["issues"])

    f3 = ok(alice.post("/api/pack/health/fix", json={"action": "auto_memory"}))
    assert not any(i["id"] == "low-memory" for i in f3["health"]["issues"])
    assert f3["health"]["score"] > h1["score"]

    # Reset back to defective draft + low manual memory and test optimize_all
    with db.connect() as c:
        c.execute(
            "INSERT OR REPLACE INTO drafts VALUES(?,?)",
            (
                alice_uid,
                json.dumps(
                    {
                        "mods": ["jei"],
                        "locks": [],
                        "history": [],
                        "last": "测试缺陷草稿2",
                        "messages": [],
                    }
                ),
            ),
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
    opt = ok(alice.post("/api/pack/health/fix", json={"action": "optimize_all"}))
    assert "fabric-api" in opt["draft"]["mods"] and "sodium" in opt["draft"]["mods"]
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
        s = json.loads(c.execute("SELECT data FROM drafts WHERE uid=?", (alice_uid,)).fetchone()[0])
        s["mods"].append("conflict-x")
        c.execute("INSERT OR REPLACE INTO drafts VALUES(?,?)", (alice_uid, json.dumps(s)))

    h_conflict = ok(alice.get("/api/pack/health"))
    assert any(i["id"] == "declared-conflicts" for i in h_conflict["issues"])
    compat_score = next(d["score"] for d in h_conflict["dimensions"] if d["key"] == "compatibility")
    assert compat_score <= 60

    # ------------------------------------------------------------------ #
    # 2. Pack Fork Tree Lineage
    # ------------------------------------------------------------------ #
    trees_res = ok(alice.get("/api/packs/tree"))
    assert trees_res["trees"], trees_res
    main_tree = trees_res["trees"][0]
    assert main_tree["total_nodes"] == 4, main_tree
    nodes_by_author_title = {(n["author"], n["title"][:4]): n for n in main_tree["nodes"]}
    bob_node = next(n for n in main_tree["nodes"] if "林场日志" in n["title"])
    alice_root = next(n for n in main_tree["nodes"] if "水下光照" in n["title"])
    assert bob_node["parent_vid"] == alice_root["id"]
    assert "FallingTree" in bob_node["diff_from_parent"]["added"]

    # Derive from bob's pack, add appleskin, publish public post -> appears in tree
    ok(alice.post(f"/api/posts/{bob_node['pid']}/packs/{bob_node['id']}/derive"))
    ok(alice.post("/api/pack/action", json={"op": "add", "value": "appleskin"}))
    pub_post = ok(alice.post("/api/posts", json={"content": "基于林场日志拓展饱食显示", "attach_pack": True}))
    new_vid = pub_post["pack"]["id"]

    t_after = ok(alice.get(f"/api/posts/{pub_post['id']}/packs/{new_vid}/tree"))
    child_node = next(n for n in t_after["nodes"] if n["id"] == new_vid)
    assert child_node["parent_vid"] == bob_node["id"]
    assert "AppleSkin" in child_node["diff_from_parent"]["added"]

    # Compare two nodes in the tree
    cmp = ok(alice.get(f"/api/packs/compare?a={new_vid}&b={alice_root['id']}"))
    assert {m["slug"] for m in cmp["only_a"]} >= {"fallingtree", "appleskin"}
    assert cmp["only_b"] == []

    # Private derived post is visible to owner, hidden from other users
    ok(alice.post(f"/api/posts/{bob_node['pid']}/packs/{bob_node['id']}/derive"))
    ok(alice.post("/api/pack/action", json={"op": "add", "value": "jei"}))
    priv_post = ok(
        alice.post(
            "/api/posts",
            json={"content": "我的私有派生包", "visibility": "private", "attach_pack": True},
        )
    )
    priv_vid = priv_post["pack"]["id"]

    t_owner = ok(alice.get(f"/api/posts/{bob_node['pid']}/packs/{bob_node['id']}/tree"))
    assert any(n["id"] == priv_vid for n in t_owner["nodes"])

    t_bob = ok(bob.get(f"/api/posts/{bob_node['pid']}/packs/{bob_node['id']}/tree"))
    assert all(n["id"] != priv_vid for n in t_bob["nodes"])
    assert bob.get(f"/api/packs/compare?a={priv_vid}&b={bob_node['id']}").status_code == 404

    print("PASS: pack health scoring, one-click fixes, conflict detection, fork tree lineage, diff, and privacy gates.")
