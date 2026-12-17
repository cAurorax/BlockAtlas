"""Run with `python -m tests.integration.community.verify_chat`.

Friend chat end to end: friendship gate, text messages, unread counters, whole-draft
sharing with immutable per-player presets, and co-op invites with a single decision.
"""
import json
import os
import tempfile

from fastapi.testclient import TestClient

with tempfile.TemporaryDirectory() as folder:
    os.environ["ATLAS_DATA"] = folder
    from scripts.seed import app, seed

    seed()

    def client(username, password):
        c = TestClient(app)
        assert c.post("/api/auth/login", json={"username": username, "password": password}).is_success
        return c

    alice = client("alice", "Alice123!")   # id 2
    bob = client("bob", "Bob12345!")       # id 3
    carol = client("carol", "Carol123!")   # id 4

    # seeded: alice <-> bob accepted, carol -> alice pending
    assert carol.get("/api/chat/2").status_code == 403
    assert carol.post("/api/chat/2", json={"body": "hi"}).status_code == 403
    assert alice.post("/api/chat/2", json={"body": "self"}).status_code == 422

    # text message and unread accounting
    sent = alice.post("/api/chat/3", json={"body": "晚上一起试试新包？"})
    assert sent.is_success, sent.text
    assert sent.json()["kind"] == "text" and sent.json()["mine"] is True

    threads = bob.get("/api/chat/threads").json()
    mine = [t for t in threads if t["user"]["id"] == 2]
    assert mine and mine[0]["unread"] == 1, threads

    history = bob.get("/api/chat/2").json()
    assert len(history["messages"]) == 1
    assert history["messages"][0]["body"] == "晚上一起试试新包？"
    assert history["messages"][0]["mine"] is False
    assert bob.get("/api/chat/threads").json()[0]["unread"] == 0  # reading clears unread

    # share whole draft (alice adds something bob does not have yet)
    assert alice.post("/api/pack/action", json={"op": "add", "value": "appleskin"}).is_success
    shared = alice.post("/api/chat/3/pack")
    assert shared.is_success, shared.text
    payload = shared.json()["payload"]
    assert payload["mods"] and payload["mods"][0]["title"], payload
    mid = shared.json()["id"]

    before = bob.get("/api/pack").json()
    sender = history["friend"]["nickname"]
    accepted = bob.post(f"/api/chat/2/pack/{mid}/import")
    assert accepted.is_success, accepted.text
    first = accepted.json()
    assert first["name"] == sender and first["note"] == ""
    assert first["mods"] == [m["slug"] for m in payload["mods"]]
    assert bob.get("/api/pack").json() == before

    # Retries are idempotent. Another share gets its own unambiguous name.
    again = bob.post(f"/api/chat/2/pack/{mid}/import")
    assert again.is_success and again.json() == first
    assert bob.get("/api/chat/2").json()["messages"][-1]["preset_id"] == first["id"]
    mid2 = alice.post("/api/chat/3/pack").json()["id"]
    assert bob.post(f"/api/chat/2/pack/{mid2}/import").json()["name"] == sender + "(1)"
    assert bob.get("/api/pack").json() == before

    # Personal preset metadata and the pinned shader survive the sender's next edit.
    with app.state.db.connect() as c:
        from atlas.packs.service import load_draft, save_draft
        old = load_draft(c, 2)
        draft = dict(old)
        draft.update(shaders=["shader-v1"], shader_pins={"shader-v1": {
            "title": "Sky", "version": "1.2", "local_path": "private", "file_path": "private",
            "file": {"path": "shaderpacks/sky.zip", "hashes": {"sha512": "fixture"}},
        }})
        save_draft(c, 2, draft)
    metadata = {"name": "周末生存", "note": "先启用光影"}
    saved = alice.post("/api/pack/presets", json=metadata).json()
    assert saved["shader_count"] == 1
    shared = alice.post("/api/chat/3/pack").json()
    assert shared["payload"]["shaders"][0]["title"] == "Sky"
    assert "private" not in json.dumps(shared)
    assert shared["payload"]["label"] == saved["name"]
    assert shared["payload"]["note"] == saved["note"]
    with app.state.db.connect() as c:
        save_draft(c, 2, old)
    changed = alice.post("/api/chat/3/pack").json()["payload"]
    assert changed["label"] != saved["name"] and not changed.get("note")
    assert alice.delete(f"/api/pack/presets/{saved['id']}").is_success
    sid = shared["id"]
    diff = bob.get(f"/api/chat/2/pack/{sid}/compare").json()
    assert diff["their_shaders"][0]["title"] == "Sky" and diff["my_shaders"] == []
    received = bob.post(f"/api/chat/2/pack/{sid}/import").json()
    assert received["name"] == saved["name"] and received["note"] == saved["note"]
    assert received["shaders"] == ["shader-v1"] and received["mods"] == saved["mods"]
    assert bob.get("/api/pack").json() == before
    assert alice.post(f"/api/pack/presets/{received['id']}/load").status_code == 404
    loaded = bob.post(f"/api/pack/presets/{received['id']}/load").json()
    assert loaded["shaders"] == received["shaders"] and loaded["mods"] == received["mods"]
    assert loaded["shader_pins"]["shader-v1"]["file"]["hashes"]["sha512"] == "fixture"
    assert "private" not in json.dumps(loaded)
    assert bob.delete(f"/api/pack/presets/{received['id']}").is_success
    assert not bob.get("/api/chat/2").json()["messages"][-2]["preset_id"]
    assert bob.post(f"/api/chat/2/pack/{sid}/import").json()["name"] == saved["name"]

    long_reply = "分析结果\n" * 1000
    assert alice.post("/api/chat/3", json={"body": long_reply}).json()["body"] == long_reply.strip()

    # only the receiver can import, and only a pack message
    assert alice.post(f"/api/chat/2/pack/{mid}/import").status_code in (404, 422)
    assert bob.post(f"/api/chat/3/pack/{mid}/import").status_code in (404, 422)

    # Legacy cards still accept into a preset. Shader-only drafts are shareable.
    with app.state.db.connect() as c:
        legacy_mid = c.execute("INSERT INTO chat(sender,receiver,kind,payload,created_at) "
                               "VALUES(2,3,'pack',?,?)", (json.dumps({"mods": payload["mods"]}), "now")).lastrowid
        draft.update(mods=[], locks=[])
        save_draft(c, 2, draft)
    recovered = bob.post(f"/api/chat/2/pack/{legacy_mid}/import").json()
    assert recovered["mods"] == first["mods"] and recovered["name"] == sender + "(2)"
    shaders_only = alice.post("/api/chat/3/pack").json()
    only = bob.post(f"/api/chat/2/pack/{shaders_only['id']}/import").json()
    assert only["mods"] == [] and only["shaders"] == ["shader-v1"]
    with app.state.db.connect() as c:
        save_draft(c, 2, old)

    # co-op invite lifecycle
    invite = alice.post("/api/chat/3/invite", json={"address": "127.0.0.1:25565", "note": "测试服"})
    assert invite.is_success, invite.text
    assert invite.json()["status"] == "pending"
    iid = invite.json()["id"]
    assert bob.post(f"/api/chat/2/invite/{iid}/respond", json={"action": "accept"}).is_success
    assert bob.post(f"/api/chat/2/invite/{iid}/respond", json={"action": "accept"}).status_code == 409
    assert carol.post(f"/api/chat/2/invite/{iid}/respond", json={"action": "accept"}).status_code == 403

    # the invite state travels with the message history
    card = [m for m in alice.get("/api/chat/3").json()["messages"] if m["kind"] == "invite"][0]
    assert card["status"] == "accepted", card
    assert card["payload"]["address"] == "127.0.0.1:25565"

    # ---------------- 群聊 ----------------
    assert bob.post("/api/rooms", json={"name": "x", "members": [4]}).status_code == 403  # 与 carol 不是好友
    room = alice.post("/api/rooms", json={"name": "周末生存小队", "members": [3]})
    assert room.status_code == 201, room.text
    rid = room.json()["id"]

    assert carol.get(f"/api/rooms/{rid}").status_code == 403  # 非成员
    rooms = bob.get("/api/rooms").json()
    assert [r["id"] for r in rooms] == [rid] and rooms[0]["members"] and rooms[0]["unread"] == 0

    assert alice.post(f"/api/rooms/{rid}", json={"body": "周六晚上八点开服"}).is_success
    assert bob.get("/api/rooms").json()[0]["unread"] == 1
    history = bob.get(f"/api/rooms/{rid}").json()
    assert history["messages"][-1]["body"] == "周六晚上八点开服"
    assert history["messages"][-1]["mine"] is False
    assert bob.get("/api/rooms").json()[0]["unread"] == 0  # 读过就清

    assert alice.post("/api/pack/presets", json=metadata).is_success
    shared_room = alice.post(f"/api/rooms/{rid}/pack")
    assert shared_room.is_success, shared_room.text
    rmid = shared_room.json()["id"]
    assert shared_room.json()["payload"]["mods"], shared_room.json()
    joined = bob.post(f"/api/rooms/{rid}/pack/{rmid}/import")
    assert joined.is_success and joined.json()["mods"], joined.text
    assert joined.json()["name"] == metadata["name"] + "(1)"
    assert joined.json()["note"] == metadata["note"]
    assert saved["note"] not in str(shared_room.json())
    assert alice.post(f"/api/rooms/{rid}/pack/{rmid}/import").status_code == 404
    assert carol.post(f"/api/rooms/{rid}/pack/{rmid}/import").status_code == 403

    assert alice.post(f"/api/rooms/{rid}/invite", json={"address": "mc.example.com:25565"}).is_success
    assert carol.post(f"/api/rooms/{rid}/invite", json={"address": "x"}).status_code == 403
    assert bob.post(f"/api/rooms/{rid}/members", json={"uid": 4}).status_code == 403  # 非群主
    assert alice.post(f"/api/rooms/{rid}/members", json={"uid": 4}).status_code == 403  # carol 不是好友

    # A room member who is not the sender's friend only inherits their nickname.
    with app.state.db.connect() as c:
        c.execute("INSERT INTO room_members(room,uid,joined_at) VALUES(?,?,?)", (rid, 4, "now"))
    outsider = carol.post(f"/api/rooms/{rid}/pack/{rmid}/import").json()
    assert outsider["name"] == sender and outsider["note"] == ""

    assert bob.post(f"/api/rooms/{rid}/leave").is_success
    assert bob.get(f"/api/rooms/{rid}").status_code == 403
    assert alice.post(f"/api/rooms/{rid}/leave").status_code == 422  # 群主不能直接退

    print("PASS: friendship gate, text + unread, immutable Mod + shader snapshots, preset names and idempotency, invite accept/409/403, group chat.")
