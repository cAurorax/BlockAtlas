"""Offline contract checks for the public log API and the model boundary."""

from __future__ import annotations

import json
from types import SimpleNamespace

from atlas.launch import log_analysis as logs


def main():
    from atlas.launch import log_evidence, log_model, log_parser, log_rules

    for name in logs.__all__:
        assert any(
            getattr(module, name, None) is getattr(logs, name)
            for module in (log_evidence, log_model, log_parser, log_rules)
        ), name

    text = "[12:00:00] [main/ERROR]: X-BlockAtlas-Game: fixture-secret"
    parsed = logs.parse(text)
    evidence = logs.build_evidence(text, parsed=parsed)
    queries = [
        {"type": "read", "from_line": 1, "to_line": 1},
        {"type": "grep", "pattern": "X-BlockAtlas-Game"},
    ]
    calls = []

    def chat(cfg, payload, *, timeout):
        assert "fixture-secret" not in json.dumps(payload)
        calls.append(json.loads(payload["messages"][-1]["content"]))
        # Even a repeated request for more context must stop after round two.
        assert len(calls) <= 2
        return json.dumps({"summary": "ok", "need_more": True, "queries": queries})

    cfg = SimpleNamespace(enabled=True, model="stub")
    result = logs.analyze(evidence, cfg, chat=chat, parsed=parsed)
    assert len(calls) == 2
    fetched = calls[1]["query_results"]
    assert len(fetched) == 2 and all(item["lines"] for item in fetched)
    assert fetched == result["followup"]["results"]
    calls.clear()
    result = logs.analyze(evidence, cfg, chat=chat, parsed=parsed, allow_followup=False)
    assert len(calls) == 1 and result["followup"] is None
    print("PASS: public log exports, redacted read/grep payloads, followup cap and opt-out")


if __name__ == "__main__":
    main()
