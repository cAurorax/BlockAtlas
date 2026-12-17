"""Real route, message persistence and navigation with deterministic external data."""
import json

from tests.support.assistant_fixture import fixture as base
from tests.support.browser import run_browser


def fixture(app):
    from atlas.ai import settings as ai_settings
    base(app)
    provider = app.state.catalog_service.provider
    slug = "the-twilight-forest-unofficial"
    forest = {"slug": slug, "title": "The Twilight Forest Unofficial",
              "description": "Twilight Forest", "body": "Forest overview"}
    search = provider.search

    def lookup(query, *args, **kwargs):
        if provider.normalize_query(query) == "the twilight forest":
            return [{"slug": "other", "title": "Another forest"}, forest]
        return search(query, *args, **kwargs)

    provider.search = lookup
    provider.project_info = lambda key: forest if key == slug else {"slug": key, "body": "catalog"}
    provider.release_summary = lambda key: {"availability": "preview", "display_version": "demo"}
    original = ai_settings.request_message

    def invoke(cfg, body, **kwargs):
        request = json.loads(body["messages"][1]["content"])["request"]
        if "暮色森林" not in request:
            return original(cfg, body, **kwargs)
        results = [json.loads(m["content"]) for m in body["messages"] if m["role"] == "tool"]
        if not results:
            name, args = "search_web", {"query":"暮色森林"}
        elif len(results) == 1:
            assert results[0][1]["slug"] == slug
            name, args = "read_project", {"slug": slug}
        else:
            return {"content": "找到了非官方版本。 [错误地址](javascript:alert(1))"}
        return {"tool_calls": [{"id":name, "function":{"name":name,"arguments":json.dumps(args)}}]}

    ai_settings.request_message = invoke


if __name__ == "__main__":
    run_browser("resources/mod-links.cjs", prepare=fixture)
