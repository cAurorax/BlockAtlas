"""Headless shader recommendations. --opencode-go opts into live model and Modrinth."""
import argparse
import json
import os
from urllib.parse import parse_qs, urlsplit

from tests.support.browser import run_browser


def fixture(app):
    from atlas.ai import settings
    from atlas.resources import shaders

    if live:
        from scripts.dev_server import use_opencode_go
        use_opencode_go()
        return
    settings.development_defaults["text"] = settings.Config("fixture", "https://example.invalid", "", True, "env")

    def model(cfg, payload, **kwargs):
        assert "recommend_shaders" in {t["function"]["name"] for t in payload["tools"]}
        question = json.loads(payload["messages"][1]["content"])["request"]
        if "更轻量" in question:
            assert "next_batch" in {t["function"]["name"] for t in payload["tools"]}
            tool, args = "next_batch", {"kind": "shader"}
        elif "加入" in question:
            tool, args = "edit_pack", {"operations": [{"op": "choose", "value": "1"}]}
        else:
            tool, args = "recommend_shaders", {"query": "low", "alternatives": ["vanilla"], "count": 2}
        return {"tool_calls": [{"id": "tool", "function": {"name": tool, "arguments": json.dumps(args)}}]}

    def rank(cfg, payload, **kwargs):
        items = json.loads(payload["messages"][1]["content"])["candidates"]
        assert 1 <= len(items) <= 6 and "Iris" in payload["messages"][0]["content"]
        return json.dumps({"matches": [{"slug": hit["slug"], "reason": "原版风格"} for hit in items]})

    projects = {pid: {"id": pid, "project_type": "shader", "title": pid + " Shaders", "slug": pid + "-pack"}
                for pid in ("beta", "forest", "pond", "lake", "city", "cave", "trees", "hills", "ocean", "sun")}

    def api(path):
        if path.startswith("search?"):
            params = parse_qs(urlsplit(path).query)
            facets = json.loads(params["facets"][0])
            assert all([f] in facets for f in ("project_type:shader", "versions:1.20.1", "categories:iris"))
            assert ["categories:low"] in facets or params["query"] == ["vanilla"]
            return {"hits": [{"project_id": pid, **item} for pid, item in projects.items()]}
        pid = path.split("/")[1]
        if "/version?" not in path:
            return projects[pid]
        return [{"id": "ver1", "version_type": "beta" if pid == "beta" else "release", "version_number": "1.0",
                 "loaders": ["iris"], "game_versions": ["1.20.1"],
                 "files": [{"filename": pid + ".zip", "size": 1000, "url": "https://cdn.modrinth.com/" + pid + ".zip",
                            "hashes": {"sha1": "1" * 40, "sha512": "a" * 128}}]}]

    settings.request_message = model
    settings.request_chat = rank
    shaders._api = api
    app.state.catalog_service.provider.resolve_release = lambda *a, **k: [
        {"slug": "iris", "id": "s5eFLITc", "title": "Iris", "version": "1.7.6", "required": ["sodium"], "conflicts": []}]


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--opencode-go", action="store_true")
    live = parser.parse_args().opencode_go
    if not live:
        os.environ["ATLAS_TEST_SHADER_BATCH"] = "1"
    run_browser("ai/shader-search.cjs", prepare=fixture)
