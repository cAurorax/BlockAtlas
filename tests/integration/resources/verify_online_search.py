"""Isolated verification for OOP ModProvider, online search, auto-dependencies, and transparent cache."""
import io
import json
import os
import tempfile
import urllib.request
import zipfile
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from fastapi.testclient import TestClient


def _entry(slug: str, title: str, required: list[str] | None = None):
    return {
        "slug": slug,
        "title": title,
        "description": f"{title} test mod",
        "icon": "",
        "version": f"1.20.1-{slug}",
        "id": f"ver-{slug}",
        "source": f"https://modrinth.com/mod/{slug}/version/ver-{slug}",
        "required": required or [],
        "conflicts": [],
        "file": {
            "path": f"mods/{slug}-1.20.1.jar",
            "hashes": {"sha1": f"sha1-{slug}", "sha512": f"sha512-{slug}"},
            "downloads": [f"https://cdn.modrinth.com/data/{slug}/mods/{slug}.jar"],
            "fileSize": 12345,
            "env": {"client": "required", "server": "optional"},
        },
    }


with tempfile.TemporaryDirectory() as tmp:
    os.environ["ATLAS_DATA"] = tmp
    from atlas.ai import settings as ai_settings
    from atlas.resources.providers import CatalogService, ModProvider, ModrinthProvider
    from scripts.seed import app, seed

    seed()

    # 1. Keyword normalization tests on real ModrinthProvider
    real_provider = ModrinthProvider()
    assert real_provider.normalize_query("小地图") == "minimap"
    assert real_provider.normalize_query("光影") == "iris shaders"
    assert real_provider.normalize_query("实体优化") == "entity culling"

    # Include a full run of server-only mods at a raw page boundary. Filtering
    # these on the client would leave a sparse page and inflate the page count.
    hits = [{"slug": f"mod-{i}", "client_side": side}
            for i, side in enumerate(["optional"] * 8 + ["unsupported"] * 12 +
                                     ["required"] * 12 + ["unknown"] * 5)]

    def search_page(path):
        params = parse_qs(urlsplit(path).query)
        facets = json.loads(params["facets"][0])
        assert ["client_side!=unsupported"] in facets
        assert ["categories:fabric"] in facets and ["versions:1.20.1"] in facets
        if "query" in params:
            assert ["categories:utility"] in facets
        applicable = [row for row in hits if row["client_side"] != "unsupported"]
        start, size = int(params["offset"][0]), int(params["limit"][0])
        return {"hits": applicable[start:start + size], "total_hits": len(applicable)}

    with patch.object(real_provider, "_remote", side_effect=search_page) as remote:
        with app.state.db.connect() as db:
            for term, cat in (("", ""), ("map", "utility")):
                catalog = CatalogService(real_provider)
                pages = [catalog.search_online(db, term, 12, cat, offset) for offset in (0, 12, 24, 12)]
                assert [len(p["items"]) for p in pages] == [12, 12, 1, 12]
                assert all(p["total_hits"] == 25 for p in pages)
                assert pages[1] == pages[3]
                assert len({item["slug"] for p in pages for item in p["items"]}) == 25
        assert remote.call_count == 6

    class FakeProvider(ModProvider):
        def __init__(self):
            self.search_calls = []

        def project_info(self, slug: str):
            assert slug == "demo-hud"
            return {"slug": slug, "title": "Demo HUD", "body": "Full body"}

        def normalize_query(self, raw: str) -> str:
            return real_provider.normalize_query(raw)

        def search(self, query: str, limit: int = 8) -> list[dict]:
            q = self.normalize_query(query).lower()
            self.search_calls.append(q)
            if "minimap" in q:
                return [
                    {
                        "slug": "demo-minimap",
                        "title": "Demo Minimap",
                        "description": "Minimap overlay",
                        "icon": "",
                        "downloads": 5000000,
                        "author": "tester",
                        "source": "https://modrinth.com/mod/demo-minimap",
                        "categories": ["fabric", "utility"],
                    }
                ]
            if "shader" in q or "iris" in q:
                return [
                    {
                        "slug": "demo-iris",
                        "title": "Demo Iris Shaders",
                        "description": "Shader loader",
                        "icon": "",
                        "downloads": 8000000,
                        "author": "tester",
                        "source": "https://modrinth.com/mod/demo-iris",
                        "categories": ["fabric", "optimization"],
                    }
                ]
            return []

        def discover(self, category: str = "", limit: int = 12) -> tuple[list[dict], int]:
            pool = [
                {
                    "slug": "demo-iris",
                    "title": "Demo Iris Shaders",
                    "description": "Shader loader",
                    "icon": "",
                    "downloads": 8000000,
                    "author": "tester",
                    "source": "https://modrinth.com/mod/demo-iris",
                    "categories": ["fabric", "optimization"],
                },
                {
                    "slug": "demo-minimap",
                    "title": "Demo Minimap",
                    "description": "Minimap overlay",
                    "icon": "",
                    "downloads": 5000000,
                    "author": "tester",
                    "source": "https://modrinth.com/mod/demo-minimap",
                    "categories": ["fabric", "utility"],
                },
            ]
            items = [x for x in pool if not category or category in x["categories"]]
            return items[:limit], len(items)

        def resolve_release(self, slug_or_url: str, existing: dict[str, dict], auto_deps: bool = True) -> list[dict]:
            key = slug_or_url.strip().rstrip("/").split("/")[-1]
            if key == "demo-minimap":
                entries = []
                if "demo-core-lib" not in existing:
                    entries.append(_entry("demo-core-lib", "Demo Core Lib"))
                if "demo-minimap" not in existing:
                    entries.append(_entry("demo-minimap", "Demo Minimap", required=["demo-core-lib", "fabric-api"]))
                return entries or [existing["demo-minimap"]]
            if key == "demo-iris":
                if "demo-iris" in existing:
                    return [existing["demo-iris"]]
                return [_entry("demo-iris", "Demo Iris Shaders", required=["sodium"])]
            if key == "demo-hud":
                if "demo-hud" in existing:
                    return [existing["demo-hud"]]
                return [_entry("demo-hud", "Demo HUD")]
            raise AssertionError(f"Unexpected slug resolution: {slug_or_url}")

    fake = FakeProvider()
    app.state.catalog_service = CatalogService(fake)

    client = TestClient(app)
    assert client.post("/api/auth/login", json={"username": "alice", "password": "Alice123!"}).is_success

    # 2. Cloud discovery (empty q + category filter) and online search endpoint
    d_all = client.get("/api/library/search")
    assert d_all.status_code == 200, d_all.text
    assert d_all.json()["mode"] == "discover"
    assert d_all.json()["total_hits"] == 2
    assert [x["slug"] for x in d_all.json()["items"]] == ["demo-iris", "demo-minimap"]

    d_opt = client.get("/api/library/search", params={"category": "optimization"})
    assert d_opt.status_code == 200, d_opt.text
    assert d_opt.json()["mode"] == "discover"
    assert [x["slug"] for x in d_opt.json()["items"]] == ["demo-iris"]

    r = client.get("/api/library/search", params={"q": "小地图"})
    assert r.status_code == 200, r.text
    payload = r.json()
    assert payload["mode"] == "search"
    assert payload["translated"] == "minimap"
    assert payload["items"][0]["slug"] == "demo-minimap"
    assert payload["items"][0]["cached"] is False

    # 3. Quick-add with recursive auto-dependency caching & draft addition
    qa = client.post("/api/library/quick-add", json={"slug": "demo-minimap"})
    assert qa.status_code == 200, qa.text
    qa_data = qa.json()
    assert "demo-minimap" in qa_data["mods"] and "demo-core-lib" in qa_data["mods"]
    assert qa_data["auto_deps"] == ["Demo Core Lib"]

    # Confirm transparent cache now marks demo-minimap as cached
    r2 = client.get("/api/library/search", params={"q": "小地图"})
    assert r2.json()["items"][0]["cached"] is True

    # No provider means no chat mutations, including known local aliases.
    search_count_before = len(fake.search_calls)
    local_chat = client.post("/api/pack/action", json={"op": "chat", "value": "加上配方查询"})
    assert local_chat.status_code == 409, local_chat.text
    assert len(fake.search_calls) == search_count_before

    # Asking for a shader cannot authorize a Mod search. A loader Mod is a distinct request.
    bob = TestClient(app)
    assert bob.post("/api/auth/login", json={"username": "bob", "password": "Bob12345!"}).is_success
    with patch.dict(os.environ,DEEPSEEK_MODEL="fixture",DEEPSEEK_API_KEY="fixture",GEMINI_MODEL=""), patch.object(
        ai_settings, "request_chat", side_effect=['{"ops":[["search_add","iris"]]}',
            '{"matches":[{"slug":"demo-iris","reason":"Shader loader"}]}']):
        chat_online = bob.post("/api/pack/action", json={"op": "chat", "value": "加上光影加载器 Mod"})
    assert chat_online.status_code == 200, chat_online.text
    with patch.dict(os.environ, DEEPSEEK_MODEL="fixture", DEEPSEEK_API_KEY="fixture", GEMINI_MODEL=""), patch.object(
        ai_settings, "request_chat", return_value='{"ops":[["search_add","iris"]]}'
    ):
        searches = len(fake.search_calls)
        denied = bob.post("/api/pack/action", json={"op": "chat", "value": "加上光影"})
        assert denied.status_code == 422 and len(fake.search_calls) == searches
    def confirm(response):
        preview = response.json()
        plan = preview["messages"][-1][4]["plan"]
        assert plan["state"] == "pending"
        assert not set(plan["mods"]["added"]) & set(preview["mods"])
        assert bob.post("/api/assistant/decision", json={"id": plan["id"], "action": "apply"}).is_success
        return bob.get("/api/pack").json()

    applied = confirm(chat_online)
    assert "demo-iris" in applied["mods"]
    assert "联网匹配并加入 Demo Iris Shaders" in applied["last"]

    # The model may omit its optional count or return its default. Never
    # confuse a version, a player's hardware, or an ordinal with a list size.
    from atlas.ai.recommendations.queries import recommendation_limit
    for query, expected in [
        ("请帮我搜索两个适用于 Fabric 1.20.1 的轻量小地图 Mod", 2),
        ("推荐 1 款优化 Mod", 1), ("找三种地牢", 3),
        ("看第二个，4 GB 内存能用吗", 3), ("推荐两个地图，再推荐一个光影", 3),
    ]:
        assert recommendation_limit(query, 3) == expected
    assert recommendation_limit("探索类 Mod", 9) == 5

    # 5. Exercise the full Gemini-compatible transport and both model decisions.
    request_text = "帮我找一个只显示小地图的 Mod，不要世界地图"
    candidates = [
        {"slug": "world-atlas", "title": "Atlas", "description": "Minimap plus a world map"},
        {"slug": "demo-minimap", "title": "Demo Minimap", "description": "Minimap overlay only"},
    ]
    selected_slugs = []

    def mock_chat_response(req, timeout):
        body = json.loads(req.data)
        assert req.full_url == ai_settings.GEMINI_TEXT_URL
        assert req.get_header("Authorization") == "Bearer fixture"
        assert body["model"] == "fixture-model"
        content = json.loads(body["messages"][1]["content"])
        if "tools" in body:
            assert "catalog" not in content
            op = "edit_pack" if "并加入" in content["request"] else "recommend"
            args = {"operations":[{"op":"search_add","value":"minimap"}]} if op == "edit_pack" else {"query":"minimap"}
            message = {"tool_calls": [{"function": {"name": op, "arguments": json.dumps(args)}}]}
            return io.BytesIO(json.dumps({"choices": [{"message": message}]}).encode())
        else:
            assert request_text in content["request"]
            assert content["candidates"][0]["slug"] == "world-atlas"
            matches = [item for item in content["candidates"] if item["description"] == "Minimap overlay only"]
            selected_slugs.extend(item["slug"] for item in matches)
            answer = {"matches": [{"slug": item["slug"], "reason": "简介说明仅提供小地图。"} for item in matches]}
        return io.BytesIO(json.dumps({"choices": [{"message": {"content": json.dumps(answer)}}]}).encode())

    with patch.dict(os.environ, {"GEMINI_API_KEY": "fixture", "GEMINI_MODEL": "fixture-model"}), patch.object(
        urllib.request.OpenerDirector, "open", side_effect=mock_chat_response
    ), patch.object(fake, "search", return_value=candidates):
        def action(op, value):
            return bob.post("/api/pack/action", json={"op": op, "value": value})

        before = bob.get("/api/pack").json()
        for op in ("recommend", "chat"):
            recommendation = action(op, request_text)
            assert recommendation.is_success, recommendation.text
            state = recommendation.json()
            assert state["recommendation"]["slug"] == "demo-minimap"
            assert "仅提供小地图" in state["messages"][-1][1]
            assert all(state[key] == before[key] for key in ("mods", "locks", "history", "last"))

        candidates.pop()
        no_match = action("recommend", request_text).json()
        assert "没有找到" in no_match["messages"][-1][1]
        assert no_match["mods"] == before["mods"] and "recommendation" not in no_match
        assert action("chat", request_text + "并加入").status_code == 422
        candidates.append({"slug": "demo-minimap", "title": "Demo Minimap", "description": "Minimap overlay only"})
        with patch.object(ai_settings, "request_chat", return_value='{"matches":[{"slug":"invented","reason":"x"}]}') as invalid:
            assert action("recommend", request_text).status_code == 502
            assert invalid.call_count == 2
        with patch.object(ai_settings, "request_message", return_value={"content":"hello"}):
            assert action("recommend", request_text).status_code == 502
        assert bob.get("/api/pack").json()["mods"] == before["mods"]
        added = action("chat", request_text + "并加入")
        assert added.is_success, added.text
        assert selected_slugs == ["demo-minimap"] * 3
        applied = confirm(added)
        assert "demo-minimap" in applied["mods"] and "demo-core-lib" in applied["mods"]
        assert "world-atlas" not in applied["mods"]
        assert "仅提供小地图" in applied["last"]

    # If the model ranks a conflicting or beta-only project first, try its next match.
    from fastapi import HTTPException

    from atlas.ai.recommendations.mods import select_mods

    ranked = [{"slug": slug, "reason": "地图功能符合要求"} for slug in ("beta-only", "conflicting", "demo-minimap")]
    catalog = {item["slug"]: item for item in bob.get("/api/library").json()}
    conflict = _entry("conflicting", "Conflicting map")
    conflict["conflicts"] = ["demo-core-lib"]
    draft = {"mods": ["demo-core-lib"], "messages": []}
    hits = [{"slug": item["slug"], "title": item["slug"], "description": "Mini map"} for item in ranked]
    with patch.object(fake, "search", return_value=hits), patch.object(
        fake, "resolve_release", side_effect=[HTTPException(422, "no release"), [conflict]]
    ), patch.object(ai_settings, "request_chat", return_value=json.dumps({"matches": ranked})):
        matches, _ = select_mods(fake, None, request_text, "minimap", catalog, draft, 3)
        target = matches[0][0]
        assert target["slug"] == "demo-minimap"

    # Duplicate terms and hits collapse, and narrow phrases get one broader pass.
    trace = []
    searched = []
    with patch.object(fake, "search", return_value=[catalog["jei"]]) as search, patch.object(
        ai_settings, "request_chat", return_value='{"matches":[]}'
    ) as model:
        select_mods(fake, None, "recipes", ["food recipes","Food recipes","crafting"], catalog,
                    draft, 3, searched=searched, trace=trace)
        assert trace[0]["items"] == ["food recipes","crafting"]
        assert all(step["tool"] == "recommend" for step in trace)
        assert "查找「food recipes」" in trace[0]["label"]
        assert any("「crafting」找到 1 个候选" in step["label"] for step in trace)
        assert any("去重候选" in step["label"] and catalog["jei"]["title"] in step["items"] for step in trace)
        assert "匹配 0 项" in trace[-1]["label"]
        assert searched == ["food recipes","crafting","food","recipes"], searched
        assert search.call_count == 4
        evidence = json.loads(model.call_args.args[1]["messages"][1]["content"])["candidates"]
        assert sum(item["slug"] == "jei" for item in evidence) == 1

    # A local-only hit must never enter the model's ranking request, including
    # after a failed network lookup. Draft compatibility checks remain local.
    with patch.object(fake, "search", return_value=[]), patch.object(ai_settings, "request_chat") as model:
        matches, _ = select_mods(fake, None, "查找配方", "jei", catalog, draft, 3)
        assert not matches
        model.assert_not_called()
    with patch.object(fake, "search", side_effect=HTTPException(502, "offline")), patch.object(
        ai_settings, "request_chat"
    ) as model:
        try:
            select_mods(fake, None, "查找配方", "jei", catalog, draft, 3)
        except HTTPException as error:
            assert error.status_code == 502
        else:
            raise AssertionError("An offline search fell back to the local catalog")
        model.assert_not_called()

    # Several real catalog IDs survive a conversational follow-up and an idempotent edit.
    def tool(name, **args):
        return {"tool_calls": [{"function": {"name":name, "arguments":json.dumps(args)}}]}

    two = ["appleskin", "jei"]
    hits = [catalog[slug] for slug in two]
    before = bob.get("/api/pack").json()
    with patch.dict(os.environ, {"GEMINI_API_KEY":"test", "GEMINI_MODEL":"test"}), patch.object(
        fake, "search", return_value=hits
    ), patch.object(ai_settings, "request_chat", return_value=json.dumps({
        "matches":[{"slug":slug, "reason":catalog[slug]["description"]} for slug in two]
    })), patch.object(ai_settings, "request_message", side_effect=[
        {"content":"你好！"}, tool("recommend", query="utility", count=3),
        {"content":"第二个可以查看配方。"}, tool("edit_pack", operations=[{"op":"choose","value":"2"}])
    ]) as model:
        plain = action("chat", "你好").json()
        assert plain["messages"][-1][1] == "你好！" and plain["mods"] == before["mods"]
        suggested = action("chat", "推荐三个实用工具").json()
        assert [x["slug"] for x in suggested["recommendations"]] == two
        followup = action("chat", "第二个有什么优势？").json()
        assert followup["recommendations"] == suggested["recommendations"] and followup["mods"] == before["mods"]
        payload = {"op":"chat","value":"把第二个加进去","request_id":"same-turn"}
        pending = bob.post("/api/pack/action", json=payload)
        assert bob.post("/api/pack/action", json=payload).json() == pending.json()
        applied = confirm(pending)
        assert applied["mods"] == before["mods"] + ["jei"]
        assert bob.post("/api/pack/action",json=payload).json()["mods"] == applied["mods"]
        assert action("undo", "").json()["mods"] == before["mods"]
        assert bob.post("/api/pack/action",json=payload).json()["mods"] == before["mods"]
        assert model.call_count == 4
    with patch.dict(os.environ, {"GEMINI_API_KEY":"test", "GEMINI_MODEL":"test"}), patch.object(
        ai_settings, "request_message", side_effect=[tool("unknown"), tool("edit_pack", operations=[{"op":"choose","value":"7"}])]
    ):
        missing = action("chat", "选第七个").json()
        assert "名称" in missing["messages"][-1][1] and missing["mods"] == before["mods"]

    # 6. A project bookmark does not import any release into the shared catalog.
    bm = client.put("/api/library/demo-hud/bookmark")
    assert bm.status_code == 200, bm.text
    assert bm.json()["saved"] is True
    assert "demo-hud" in client.get("/api/bookmarks").json()
    cards = client.get("/api/bookmarks?details=true").json()
    hud = next(item for item in cards if item["slug"] == "demo-hud")
    assert hud["title"] == "Demo HUD" and hud["project_only"]
    assert not {"body", "file", "id"}.intersection(hud)
    assert "demo-hud" not in [item["slug"] for item in client.get("/api/library").json()]
    assert "demo-hud" not in bob.get("/api/bookmarks").json()
    assert client.post("/api/library/quick-add", json={"slug": "demo-hud"}).is_success
    assert client.get("/api/library/demo-hud/notes").json()["saved"]
    assert client.put("/api/library/demo-hud/bookmark").json() == {"saved": False}
    assert "demo-hud" not in client.get("/api/bookmarks").json()

    # 7. Export .mrpack contains online-resolved mod & auto-resolved dependency
    exp = bob.post("/api/pack/export")
    assert exp.status_code == 200, exp.text
    dl = bob.get(exp.json()["url"])
    assert dl.status_code == 200
    with zipfile.ZipFile(io.BytesIO(dl.content)) as z:
        manifest = json.loads(z.read("modrinth.index.json"))
        paths = {f["path"] for f in manifest["files"]}
        assert "mods/demo-iris-1.20.1.jar" in paths
        assert "mods/demo-minimap-1.20.1.jar" in paths
        assert "mods/demo-core-lib-1.20.1.jar" in paths

    print("PASS: OOP ModProvider, cloud discovery, category filtering, cloud bookmarking, Chinese query mapping, online search, auto-dependency resolution, model-only search_add, ranked recommendations, explicit add, no match, unknown IDs, conflicts, Gemini transport and .mrpack export.")
