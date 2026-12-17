"""Offline Wiki sample by default. --local-index uses the installed Wiki. Only --opencode-go makes real, billable model calls."""
import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from tests.support.browser import run_browser


def fixture(app):
    from atlas import wiki as vanilla_wiki
    from atlas.ai import settings as ai_settings
    if not vanilla_wiki.available():
        raise RuntimeError("请检查 Java 1.20.1 原版 Wiki 资料库。")
    if args.local_index:
        # Verify native inference on the same worker thread that serves requests.
        def verify_index():
            assert vanilla_wiki._index().encoder is not None, "向量检索未启用"
            assert vanilla_wiki._lookup("推荐一些新手技巧")
        vanilla_wiki._worker.submit(verify_index).result(timeout=20)
    if live:
        from scripts.dev_server import use_opencode_go
        use_opencode_go()
    else:
        ai_settings.development_defaults["text"] = ai_settings.Config(
            "fixture", "https://example.invalid", "", True, "env")
    request = ai_settings.request_message

    def invoke(cfg, payload, **kwargs):
        messages = payload["messages"]
        names = {t["function"]["name"] for t in payload["tools"]}
        assert "search_vanilla_wiki" in names and "search_web" not in names
        question = json.loads(messages[1]["content"])["request"]
        mode = "explicit" if names == {"search_vanilla_wiki"} else "auto"
        evidence = [json.loads(m["content"]) for m in messages if m["role"] == "tool"]
        if any(row.get("results") for row in evidence):
            received.add(mode)
        if live:
            result = request(cfg, payload, **kwargs)
        elif not evidence:
            result = {"tool_calls": [{"id": "wiki", "function": {"name": "search_vanilla_wiki",
                      "arguments": json.dumps({"query": question})}}]}
        else:
            result = {"content": evidence[-1]["results"][0]["content"]}
        for call in result.get("tool_calls") or []:
            if call["function"]["name"] == "search_vanilla_wiki":
                called.add(mode)
                print(cfg.model, mode, "called search_vanilla_wiki", flush=True)
        return result
    ai_settings.request_message = invoke


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--opencode-go", action="store_true")
    parser.add_argument("--local-index", action="store_true")
    args = parser.parse_args()
    live = args.opencode_go
    called, received = set(), set()
    if live or args.local_index:
        run_browser("ai/assistant-wiki.cjs", prepare=fixture)
    else:
        from atlas import wiki as vanilla_wiki
        from tests.support.wiki_sample import build_sample
        with TemporaryDirectory() as folder:
            lookup = build_sample(Path(folder))
            with patch.object(vanilla_wiki, "available", return_value=True), \
                 patch.object(vanilla_wiki, "_lookup", lookup):
                run_browser("ai/assistant-wiki.cjs", prepare=fixture)
    assert called == received == {"explicit", "auto"}, (called, received)
