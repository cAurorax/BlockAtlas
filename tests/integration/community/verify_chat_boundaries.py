"""Regression checks for notification lifetimes and conversation isolation."""

import os
import tempfile
from concurrent.futures import ThreadPoolExecutor

from fastapi.testclient import TestClient

with tempfile.TemporaryDirectory() as folder:
    os.environ["ATLAS_DATA"] = folder
    from scripts.seed import app, seed

    seed()

    def login(username, password):
        client = TestClient(app)
        client.post("/api/auth/login", json={"username": username, "password": password}).raise_for_status()
        return client

    alice = login("alice", "Alice123!")
    bob = login("bob", "Bob12345!")
    other_session = login("bob", "Bob12345!")

    def notifications():
        return bob.get("/api/notifications").raise_for_status().json()["counts"]

    invite = alice.post("/api/chat/3/invite", json={"address": "localhost"}).json()["id"]
    assert alice.post(f"/api/chat/3/invite/{invite}/respond", json={"action": "accept"}).status_code == 404
    assert bob.get(f"/api/chat/2/pack/{invite}/compare").status_code == 404
    bob.get("/api/chat/2").raise_for_status()
    assert notifications()["invites"] == 1

    def reply(client, action):
        return client.post(f"/api/chat/2/invite/{invite}/respond", json={"action": action}).status_code

    with ThreadPoolExecutor(2) as pool:
        results = pool.map(reply, [bob, other_session], ["accept", "decline"])
        assert sorted(results) == [200, 409]
    assert notifications()["invites"] == 0

    def room(name):
        rid = alice.post("/api/rooms", json={"name": name, "members": [3, 3]}).json()["id"]
        return f"/api/rooms/{rid}"

    first, second = room("first"), room("second")
    for path, payload in (
        ("/api/chat/3", {"body": "   "}),
        ("/api/chat/3/invite", {"address": "   "}),
        (first, {"body": "   "}),
        (f"{first}/invite", {"address": "   "}),
    ):
        bad = alice.post(path, json=payload)
        assert bad.status_code == 422 and isinstance(bad.json().get("detail"), list)
    message = alice.post(first, json={"body": "hello"}).json()["id"]
    assert bob.post(f"{second}/pin/{message}").status_code == 404
    alice.post("/api/chat/3", json={"body": "hello"}).raise_for_status()
    bob.post("/api/notifications/read-all").raise_for_status()
    assert notifications()["chat"] == 2
    bob.get(first).raise_for_status()
    assert notifications()["chat"] == 1
    bob.get("/api/chat/2").raise_for_status()
    assert notifications()["chat"] == 0
    bob.post(first + "/leave").raise_for_status()
    assert bob.post(f"{first}/pin/{message}").status_code == 403
    print("PASS: invite decisions, notification lifetimes and room isolation")
