"""Run against a temporary account. Only --opencode-go invokes a paid model."""
import argparse
import json

from tests.support.browser import run_browser


def fixture(app):
    from atlas.ai import settings
    from scripts.dev_server import use_opencode_go

    if live:
        use_opencode_go()
    else:
        settings.development_defaults["text"] = settings.Config("fixture", "https://example.invalid", "", True, "env")
    request = settings.request_message

    def invoke(cfg, payload, **kwargs):
        messages = payload["messages"]
        query = json.loads(messages[1]["content"])["request"]
        assert "search_workshop_guide" in {t["function"]["name"] for t in payload["tools"]}
        results = [json.loads(m["content"]) for m in messages if m["role"] == "tool"]
        if results and results[-1].get("results"):
            titles = [entry["title"] for entry in results[-1]["results"]]
            if any(("快照" if "存档" in query else "用量") in title for title in titles):
                found.add(query)
        if live:
            assert cfg.url == settings.OPENCODE_GO and cfg.model == "deepseek-v4.1-flash"
            return request(cfg, payload, **kwargs)
        if not results:
            return {"tool_calls": [{"id": "guide", "function": {"name": "search_workshop_guide",
                                   "arguments": json.dumps({"query": query})}}]}
        return {"content": "点备份快照" if "存档" in query else "点用量统计，选择最近 30 天"}

    settings.request_message = invoke


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--opencode-go", action="store_true")
    live = parser.parse_args().opencode_go
    found = set()
    run_browser("ai/assistant-guide.cjs", prepare=fixture)
    assert len(found) == 2, found
