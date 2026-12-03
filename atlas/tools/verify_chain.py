"""Run with `python -m atlas.tools.verify_chain`.

Cross-feature chain: conflict graph -> conflict report card in chat -> receiver
imports with automatic pre-check -> pack compare/fill -> group-chat parity.
"""
import os
import tempfile

from fastapi.testclient import TestClient

with tempfile.TemporaryDirectory() as folder:
    os.environ["ATLAS_DATA"] = folder
    from atlas.seed import app, seed

    seed()

    def client(username, password):
        c = TestClient(app)
        assert c.post("/api/auth/login", json={"username": username, "password": password}).is_success
        return c

    alice = client("alice", "Alice123!")  # id 2
    bob = client("bob", "Bob12345!")      # id 3
    carol = client("carol", "Carol123!")  # id 4

    # Alice builds a real draft conflict, then reports it from the graph.
    assert alice.post("/api/pack/action", json={"op": "add", "value": "xaeros-minimap"}).is_success
    assert alice.post("/api/conflicts/force", json={"slug": "journeymap"}).is_success
    graph = alice.get("/api/conflicts").json()
    assert graph["summary"]["draft_conflicts"] == 1, graph["summary"]
    edge = graph["draft_conflicts"][0]
    report = {
        "title": "冲突报告 · 1 组",
        "detail": "测试用冲突报告",
        "mods": [
            {
                "slug": node["slug"],
                "title": node["title"],
                "version": node.get("version", ""),
                "icon": node.get("icon", ""),
            }
            for node in graph["nodes"]
            if node["in_draft"]
        ],
        "issues": [{**edge, "drop": edge["b"], "drop_title": edge["b_title"]}],
        "summary": graph["summary"],
    }

    sent = alice.post("/api/chat/3/conflict", json=report)
    assert sent.is_success, sent.text
    assert sent.json()["kind"] == "conflict"
    mid = sent.json()["id"]

    # Pin state lives in payload, so the chat table structure is untouched.
    pinned = bob.post(f"/api/chat/2/pin/{mid}")
    assert pinned.is_success and pinned.json()["payload"]["pinned"] is True
    unpinned = bob.post(f"/api/chat/2/pin/{mid}")
    assert unpinned.is_success and unpinned.json()["payload"]["pinned"] is False

    # Compare and fill endpoints now accept conflict cards as well as pack cards.
    diff = bob.get(f"/api/chat/2/pack/{mid}/compare")
    assert diff.is_success, diff.text
    assert {m["slug"] for m in diff.json()["only_theirs"]} >= {edge["a"], edge["b"]}, diff.json()
    assert diff.json()["risks"], diff.json()

    imported = bob.post(f"/api/chat/2/conflict/{mid}/import")
    assert imported.is_success, imported.text
    assert imported.json()["check"]["draft_conflicts"] == 0, imported.json()
    assert edge["b"] not in imported.json()["mods"], imported.json()
    assert edge["a"] in imported.json()["mods"], imported.json()
    assert bob.get("/api/conflicts").json()["summary"]["draft_conflicts"] == 0

    # Group chat has the same report flow.
    room = alice.post("/api/rooms", json={"name": "冲突小组", "members": [3]})
    assert room.is_success, room.text
    rid = room.json()["id"]
    room_sent = alice.post(f"/api/rooms/{rid}/conflict", json=report)
    assert room_sent.is_success, room_sent.text
    rmid = room_sent.json()["id"]
    room_diff = bob.get(f"/api/rooms/{rid}/pack/{rmid}/compare")
    assert room_diff.is_success, room_diff.text
    room_import = bob.post(f"/api/rooms/{rid}/conflict/{rmid}/import")
    assert room_import.is_success, room_import.text
    assert room_import.json()["check"]["draft_conflicts"] == 0, room_import.json()

    # Gates: only the receiver can import a DM report, and only a friend can send one.
    assert alice.post(f"/api/chat/2/conflict/{mid}/import").status_code in (404, 422)
    assert carol.post(f"/api/chat/2/conflict/{mid}/import").status_code == 403
    assert carol.post("/api/chat/2/conflict", json=report).status_code == 403

    print("PASS: conflict report -> chat card -> safe import with pre-check -> compare/fill -> group parity.")
