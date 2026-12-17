"""Radar composition, stale tag edits and round-trips through all pack snapshots."""
import os
import tempfile
from concurrent.futures import ThreadPoolExecutor

from fastapi.testclient import TestClient

with tempfile.TemporaryDirectory() as tmp:
    os.environ["ATLAS_DATA"] = tmp
    os.environ["ATLAS_MVP_ROOT"] = tmp + "/game"
    from atlas.packs.radar import profile
    from scripts.seed import app, seed

    seed()
    alice, bob = TestClient(app), TestClient(app)

    def ok(response):
        assert response.is_success, response.text
        return response.json()

    for client, name, password in ((alice, "alice", "Alice123!"), (bob, "bob", "Bob12345!")):
        ok(client.post("/api/auth/login", json={"username": name, "password": password}))

    mixed = {"mods": ["fabric-api", "a", "b", "c", "d", "e"], "locks": [], "history": [],
             "pins": {
                 "a": {"categories": ["adventure", "worldgen"], "conflicts": ["b"], "required": ["lib"]},
                 "b": {"categories": ["adventure", "technology"]},
                 "c": {"categories": ["mobs"]},
                 "d": {"categories": ["optimization"]},
                 "e": {"categories": ["library"]},
             }}
    radar = profile(mixed, {"a": {"categories": ["technology"]}})
    assert [a["percent"] for a in radar["axes"]] == [62.5, 12.5, 0, 0, 25, 0]
    assert radar["suggested"] == ["冒险", "优化"]
    assert radar["excluded"] == ["fabric-api", "e"]
    assert radar["stats"]["missing"] == ["lib"] and radar["stats"]["conflict_pairs"] == 1
    mixed["mods"] = ["a", "create", "sodium"]
    assert profile(mixed, {})["suggested"][0] == "水槽"
    mixed["mods"] = []
    assert not profile(mixed, {})["suggested"]

    original = ok(alice.get("/api/pack/radar"))
    assert original["suggested"] == ["优化"]
    assert original["stats"]["recommended_mb"] >= 1024

    def save(revision, tags):
        return alice.put("/api/pack/tags", json={"revision": revision, "pack_tags": tags})

    for invalid in ([""], ["#"], ["a\nb"], ["a"*21], ["a"]*6):
        assert save(original["revision"], invalid).status_code == 422
    labels = ["优化", "周末联机"]
    changed = ok(save(original["revision"], [" #优化 ", "优化", "周末联机"]))
    assert changed["pack_tags"] == labels
    assert save(original["revision"], []).status_code == 409
    assert not ok(bob.get("/api/pack/radar"))["pack_tags"]
    preset = ok(alice.post("/api/pack/presets", json={"name": "朋友服"}))
    assert preset["pack_tags"] == labels
    share = ok(alice.post("/api/chat/3/pack"))
    assert share["payload"]["pack_tags"] == labels
    post = ok(alice.post("/api/posts", json={"content": "周末见", "attach_pack": True}))
    url = f"/api/posts/{post['id']}/packs/{post['pack']['id']}"
    ok(save(changed["revision"], []))
    assert ok(bob.get(url))["pack_tags"] == labels
    copied = ok(bob.post(url + "/preset"))
    assert copied["pack_tags"] == labels
    received = ok(bob.post(f"/api/chat/2/pack/{share['id']}/import"))
    assert received["pack_tags"] == labels and not ok(bob.get("/api/pack/radar"))["pack_tags"]
    for client, item in ((alice, preset), (bob, copied), (bob, received)):
        restored = ok(client.post(f"/api/pack/presets/{item['id']}/load"))
        assert restored["pack_tags"] == labels
    ok(alice.post("/api/pack/action", json={"op": "undo"}))
    assert not ok(alice.get("/api/pack/radar"))["pack_tags"]
    revision = ok(alice.get("/api/pack/radar"))["revision"]
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(lambda name: save(revision, [name]), ["冒险", "科技"]))
    assert sorted(r.status_code for r in responses) == [200, 409]
    winner = next(r.json() for r in responses if r.is_success)
    assert ok(alice.get("/api/pack/radar"))["pack_tags"] == winner["pack_tags"]
    print("PASS radar proportions, pins, memory, category and custom tags, saved drafts, friend and post snapshots.")
