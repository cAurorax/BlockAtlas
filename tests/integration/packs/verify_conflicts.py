"""Run with `python -m tests.integration.packs.verify_conflicts`.

Covers the pure graph builder (symmetrised edges, clusters, draft conflicts, risks)
and the HTTP surface against the seeded demo catalog.
"""
import os
import tempfile
from unittest.mock import patch

from fastapi import HTTPException
from fastapi.testclient import TestClient

with tempfile.TemporaryDirectory() as folder:
    os.environ["ATLAS_DATA"] = folder
    from atlas.packs.conflicts import build
    from scripts.seed import app, seed

    seed()

    # --- pure builder -------------------------------------------------------
    catalog = {
        "a": {"title": "A", "conflicts": ["b"]},
        "b": {"title": "B"},
        "c": {"title": "C", "conflicts": ["d"]},
        "d": {"title": "D"},
        "e": {"title": "E"},
    }
    graph = build(catalog, [])
    assert graph["summary"]["mods"] == 5
    assert {tuple(sorted((e["a"], e["b"]))) for e in graph["edges"]} == {("a", "b"), ("c", "d")}
    assert len(graph["clusters"]) == 2, graph["clusters"]
    assert graph["clusters"][0]["titles"] == ["A", "B"] or graph["clusters"][0]["titles"] == ["C", "D"]

    # a one-directional declaration must still show up as one edge, and only once
    assert sum(1 for e in graph["edges"] if {e["a"], e["b"]} == {"a", "b"}) == 1

    # both sides in the draft -> draft conflict with a resolution order available
    hot = build(catalog, ["a", "b"])
    assert len(hot["draft_conflicts"]) == 1
    assert hot["risks"] == []

    # one side in the draft -> the other side is a risk
    warm = build(catalog, ["a"])
    assert [r["slug"] for r in warm["risks"]] == ["b"]
    assert warm["nodes"][0]["slug"] == "a" and warm["nodes"][0]["in_draft"] is True

    # unknown conflict targets and self references are ignored, not crashed
    clean = build({"x": {"title": "X", "conflicts": ["nope", "x"]}, "y": {"title": "Y"}}, [])
    assert clean["edges"] == [] and clean["clusters"] == []

    # --- HTTP surface -------------------------------------------------------
    def client(username, password):
        c = TestClient(app)
        assert c.post("/api/auth/login", json={"username": username, "password": password}).is_success
        return c

    alice = client("alice", "Alice123!")
    live = alice.get("/api/conflicts")
    assert live.is_success, live.text
    graph = live.json()
    assert "fabric-api" not in graph["draft_mods"]
    assert all(node["slug"] != "fabric-api" and "fabric-api" not in node["required"]
               for node in graph["nodes"])
    assert all("fabric-api" not in (e["a"], e["b"]) for e in graph["deps"] + graph["edges"])
    assert any({e["a"], e["b"]} == {"xaeros-minimap", "journeymap"} for e in graph["edges"]), graph["edges"]
    for node in graph["nodes"]:
        assert node["title"] and "slug" in node

    # A remote project is previewed against this player's pinned draft, never imported.
    provider = app.state.catalog_service.provider
    original = alice.get("/api/pack").json()
    assert original["mods"] == ["sodium"]
    remote = {"slug": "quest", "title": "Quest", "required": ["core", "fabric-api"], "id": "q"}
    core = {"slug": "core", "title": "Core", "id": "c", "required": ["sodium"],
            "required_versions": {"sodium": "different"}, "conflicts": ["sodium"]}
    other_version = {"slug": "sodium", "title": "Sodium", "id": "different", "version": "replacement"}
    with patch.object(provider, "resolve_release", return_value=[other_version, core, remote]):
        view = alice.get("/api/conflicts?focus=quest").json()
    assert view["focus"]["members"] == ["quest", "core", "sodium"]
    assert view["focus"]["mismatches"] == [{"a": "core", "b": "sodium"}]
    assert any(e["a"] == "core" and e["b"] == "sodium" for e in view["edges"])
    assert {"a": "quest", "b": "core"} in view["deps"]
    assert not view["draft_conflicts"] and view["draft_mods"] == original["mods"]
    nodes = {n["slug"]: n for n in view["nodes"]}
    assert nodes["sodium"]["version"] != "replacement" and nodes["sodium"]["in_draft"]
    assert nodes["quest"]["preview_only"] and not nodes["quest"]["in_draft"]
    assert "fabric-api" not in nodes and nodes["quest"]["required"] == ["core"]
    assert alice.get("/api/conflicts").json() == graph
    assert alice.get("/api/pack").json()["mods"] == original["mods"]
    with patch.object(provider, "resolve_release", side_effect=HTTPException(502, "unavailable")):
        unavailable = alice.get("/api/conflicts?focus=quest").json()
        assert unavailable["focus"]["warning"] == "unavailable"
        assert "focus" not in alice.get("/api/conflicts?focus=fabric-api").json()
        assert alice.get("/api/conflicts?focus=bad/slug").status_code == 422

    # the normal add path refuses the pair, so the graph is the safety net for the
    # explicit override below
    assert alice.post("/api/pack/action", json={"op": "add", "value": "xaeros-minimap"}).is_success
    blocked = alice.post("/api/pack/action", json={"op": "add", "value": "journeymap"})
    assert blocked.status_code == 422, blocked.text
    assert alice.post("/api/conflicts/force", json={"slug": "journeymap"}).is_success
    flagged = alice.get("/api/conflicts").json()
    assert flagged["summary"]["draft_conflicts"] == 1, flagged["summary"]

    # one click repair drops exactly one side and keeps history for undo
    fixed = alice.post("/api/conflicts/resolve", json={"keep": "xaeros-minimap", "drop": "journeymap"})
    assert fixed.is_success, fixed.text
    after = alice.get("/api/conflicts").json()
    assert after["summary"]["draft_conflicts"] == 0
    undo = alice.post("/api/pack/action", json={"op": "undo", "value": ""})
    assert undo.is_success and "journeymap" in undo.json()["mods"]

    # refusing an unrelated pair keeps the endpoint honest
    bad = alice.post("/api/conflicts/resolve", json={"keep": "sodium", "drop": "jei"})
    assert bad.status_code == 422

    # A derived draft can override today's catalog and refer to a disappeared mod.
    pinned = {
        "mods": ["sodium", "snapshot-only", "no-metadata"],
        "pins": {
            "sodium": {"title": "Sodium", "version": "snapshot", "conflicts": ["snapshot-only"]},
            "snapshot-only": {"title": "Snapshot Mod", "required": ["sodium"]},
        },
        "locks": [], "history": [],
    }
    uid = alice.get("/api/auth/me").json()["id"]
    with app.state.db.connect() as con:
        from atlas.packs.service import save_draft
        save_draft(con, uid, pinned)
    graph = alice.get("/api/conflicts").json()
    selected = {n["slug"]: n for n in graph["nodes"] if n["in_draft"]}
    assert set(selected) == set(pinned["mods"])
    assert selected["sodium"]["version"] == "snapshot"
    assert selected["no-metadata"]["missing"]
    assert graph["summary"]["draft_conflicts"] == 1
    assert {"a": "snapshot-only", "b": "sodium"} in graph["deps"]
    pair = {"keep": "sodium", "drop": "snapshot-only"}
    assert alice.post("/api/conflicts/resolve", json=pair).is_success
    assert alice.post("/api/conflicts/resolve", json=pair).status_code == 409
    assert alice.post("/api/conflicts/force", json={"slug": "snapshot-only"}).is_success
    assert alice.get("/api/conflicts").json()["summary"]["draft_conflicts"] == 1

    print("PASS: symmetrised conflict edges, clusters, draft conflicts, risk hints, one-click repair and undo.")
