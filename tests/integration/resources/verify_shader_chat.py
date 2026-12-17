"""Isolated integration checks for shader edits through the workbench conversation."""
import json
import os
import tempfile
from unittest.mock import patch

from fastapi import HTTPException
from fastapi.testclient import TestClient


def modrinth(path):
    project = {"project_type": "shader", "id": "proj123", "title": "Forest Shaders", "slug": "forest-pack"}
    if path.startswith("search?"):
        hits = [{**project, "project_id": project["id"]}]
        if "Mirror" in path:
            hits = [{"project_id": key, "title": "Mirror Sky"} for key in ("dupA", "dupB")]
        return {"hits": hits}
    if path in ("project/proj123", "project/forest-pack"):
        return project
    if path.startswith("project/proj123/version?"):
        return [{"id": "version1", "version_type": "release", "version_number": "1.0",
                 "loaders": ["iris"], "game_versions": ["1.20.1"],
                 "files": [{"filename": "Forest.zip", "size": 1234,
                            "url": "https://cdn.modrinth.com/data/proj123/versions/version1/Forest.zip",
                            "hashes": {"sha1": "1" * 40, "sha512": "a" * 128}}]}]
    raise HTTPException(404, "Unknown project")


with tempfile.TemporaryDirectory() as tmp:
    os.environ["ATLAS_DATA"] = tmp
    os.environ["ATLAS_MVP_ROOT"] = os.path.join(tmp, "game")
    from atlas.ai import settings as ai_settings
    from atlas.resources import shaders
    from scripts.seed import app, seed

    seed()
    client = TestClient(app)
    assert client.post("/api/auth/login", json={"username": "alice", "password": "Alice123!"}).is_success
    iris = {"slug": "iris", "id": "s5eFLITc", "title": "Iris", "version": "1.7.6",
            "required": ["sodium"], "conflicts": []}
    key = "proj123-version1"
    cfg = ai_settings.Config("mock", ai_settings.DEFAULT_TEXT, "", False, "none")

    def state():
        return client.get("/api/pack").json()

    def chat(text, status=200, request_id=None):
        before = state()
        response = client.post("/api/pack/action", json={"op": "chat", "value": text, "request_id": request_id})
        assert response.status_code == status, response.text
        data = response.json()
        if status != 200:
            return data
        message = data["messages"][-1]
        plan = message[4].get("plan") if len(message) > 4 else None
        if plan and plan["state"] == "pending":
            assert all(data[k] == before[k] for k in ("mods", "shaders", "locks", "history"))
            assert client.post("/api/assistant/decision", json={"id": plan["id"], "action": "apply"}).is_success
        return state()

    with patch.object(ai_settings, "player_config", return_value=cfg), \
            patch.object(shaders, "_api", side_effect=modrinth), \
            patch.object(app.state.catalog_service.provider, "resolve_release", return_value=[iris]):
        start = state()
        chat("锁定性能优化", 409)
        assert state() == start
        cfg.enabled = True
        start = state()
        answers = [
            [["add_shader",""]], [["add_shader","Mirror Sky"]], [["add_shader","Unknown Shader"]],
            [["add_shader","Forest Shaders"],["remove","sodium"]], [["add","jei"],["remove_shader","Missing"]],
            [["add_shader","Forest Shaders"],["lock","sodium"],["add","jei"]], [["add_shader","proj123"]],
            [["remove_shader",""]], [["remove_shader","For"]], [["remove_shader","Forest Shaders"],["remove","sodium"]],
            [["remove_shader","forest-pack"],["add_shader","Mirror Sky"]], [["remove_shader","forest-pack"]],
            [["undo",""]], [["undo",""]]
        ]
        mock = patch.object(ai_settings, "request_chat", side_effect=[json.dumps({"ops": ops}) for ops in answers])
        mock.start()
        for text in ("加入光影包", "加入光影 Mirror Sky", "加入光影 Unknown Shader",
                     "加入光影 Forest Shaders，移除性能优化", "加上配方查询，移除光影 Missing"):
            chat(text, 422)
            assert state() == start

        command = "加入光影 Forest Shaders，锁定性能优化，添加配方查询"
        added = chat(command, request_id="first")
        assert added["shaders"] == [key] and added["shader_pins"][key]["project_slug"] == "forest-pack"
        assert {"iris", "jei", "sodium"} <= set(added["mods"]) and added["locks"] == ["sodium"]
        assert added["messages"][-1][4]["plan"]["state"] == "applied" and "Forest Shaders" in added["last"]
        assert chat(command, request_id="first") == added
        assert len(chat("加入光影包 proj123")["history"]) == 1
        before = state()
        for text in ("移除光影", "移除光影 For", "移除光影 Forest Shaders，移除性能优化",
                     "移除光影 forest-pack，加入光影 Mirror Sky"):
            chat(text, 422)
            assert state() == before
        with patch.object(shaders, "_api", side_effect=AssertionError("Removal must be local")):
            removed = chat("移除 forest-pack 光影包")
            assert not removed["shaders"] and not removed["shader_pins"] and removed["mods"] == added["mods"]
            assert chat("撤销")["shader_pins"] == added["shader_pins"]
        reverted = chat("撤销上一轮")
        assert reverted["mods"] == start["mods"] and not reverted["locks"] and not reverted["shaders"]
        assert not reverted.get("pins") and not reverted["shader_pins"]

        mock.stop()
        # Both model formats use the same validated staging and undo path.
        cfg.enabled = True
        with patch.object(ai_settings, "request_chat", return_value='{"ops":[["add_shader","forest-pack"]]}'):
            before = state()
            chat("不要添加 forest-pack", 422)
            chat("暂不加入光影 forest-pack", 422)
            chat("介绍一下 forest-pack 光影包", 422)
            chat("移除光影包 forest-pack", 422)
            assert state() == before
            assert chat("请把 forest-pack 这个光影包放到草稿里")["shaders"] == [key]
        cfg.url = ai_settings.GEMINI_TEXT_URL
        args = {"operations": [{"op": "remove_shader", "value": "Forest Shaders"}]}
        message = {"tool_calls": [{"function": {"name": "edit_pack", "arguments": json.dumps(args)}}]}
        with patch.object(ai_settings, "request_message", return_value=message) as request:
            before = state()
            chat("请移除另一个光影包", 422)
            chat("不要移除 Forest Shaders", 422)
            chat("保留 Forest Shaders，移除另一个光影包", 422)
            assert state() == before
            assert not chat("请把 Forest Shaders 从草稿里移除")["shaders"]
            sent = json.loads(request.call_args.args[1]["messages"][1]["content"])
            assert sent["shaders"] == {key: "Forest Shaders"}

        def tool(name, **params):
            return {"tool_calls": [{"id": "call", "function": {"name": name, "arguments": json.dumps(params)}}]}

        context = {"page": {"name": "libraryShaders"}, "online": True}

        def ask(value, status=200, **options):
            response = client.post("/api/pack/action", json={"op": "chat", "context": context, "value": value, **options})
            assert response.status_code == status, response.text
            return response.json()

        results = json.dumps({"matches": [{"slug": "forest-pack", "reason": "森林光影"}]})
        with patch.object(ai_settings, "request_message") as model, patch.object(ai_settings, "request_chat", return_value=results) as rank:
            model.return_value = {"content": "请开启联网"}
            ask("推荐光影", context={**context, "online": False})
            assert "recommend_shaders" not in str(model.call_args.args[1]["tools"])
            search = tool("recommend_shaders", query="forest", count=1)
            model.return_value = search
            found = ask("推荐一个光影")
            card, = found["recommendations"]
            assert card["kind"] == "shader" and card["slug"] == key and "file" not in card
            assert found["messages"][-1][4]["sources"][0]["project_slug"] == "forest-pack"
            ref = {"kind": "shader", "slug": key, "title": card["title"]}
            ask(key, 422, op="preview_add", context={**context, "online": False, "reference": ref})
            ask(key, 422, op="choose")
            model.return_value = tool("edit_pack", operations=[{"op": "add_shader", "value": "Forest Shaders"}])
            ask("不要加入第一款光影", 422)
            plan = ask("把第一款光影加入草稿")["messages"][-1][4]["plan"]
            assert plan["shaders"]["added"] == [key] and not state()["shaders"]
            # Simulate a thread from before private result queues existed.
            with app.state.db.connect() as c:
                c.execute("UPDATE ai_conversations SET context=json_remove(context, '$._pools')")
                c.commit()
            model.return_value = search
            previous_calls = model.call_count
            continued = ask("换一批，保留之前的要求")
            assert not continued["recommendations"] and "_pools" not in continued
            assert model.call_count == previous_calls
            assert continued["messages"][-1][3][0]["tool"] == "next_batch"
            assert rank.call_count == 1
            ask(key, 422, op="preview_add", context={**context, "reference": ref})
            assert not state()["shaders"]

    print("PASS: shader search, offline and stale picks, exact selection, ambiguity, local removal, mixed edits, Iris and undo.")
