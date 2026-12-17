"""Tool scheduling, private budgets and recovery without real model or catalog calls."""

import json
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest
from fastapi import HTTPException

from atlas.ai.conversations import budget, turns
from atlas.ai.limits import MAX_BATCH_CALLS, MAX_MODEL_CALLS, MAX_OUTPUT_TOKENS
from atlas.ai.tools.lookups import resolve_reads
from atlas.ai.tools.runtime import dispatch


def call(name, **args):
    return {"function": {"name": name, "arguments": json.dumps(args)}}


def test_budget_is_private_to_one_turn():
    body = {"max_tokens": 50000}
    with budget.turn_budget():
        for _ in range(MAX_MODEL_CALLS):
            payload, timeout = budget.reserve(body, 90)
            assert payload["max_tokens"] == MAX_OUTPUT_TOKENS and timeout == 90
        with pytest.raises(HTTPException, match="预算"):
            budget.reserve(body, 90)
    assert budget.reserve(body, 90)[0] == {"max_tokens": 50000}


def test_image_transport_length_does_not_consume_text_allowance():
    image = {"type": "image_url", "image_url": {"url": "x" * 600000}}
    with budget.turn_budget():
        body, _ = budget.reserve({"messages": [{"content": [image]}], "max_tokens": 750}, 90)
        assert body["max_tokens"] == 750
        with pytest.raises(HTTPException, match="预算"):
            budget.reserve({"messages": [{"content": "文" * 100000}]}, 90)


def test_deadline_blocks_late_commit():
    with patch.object(budget, "monotonic", return_value=0) as clock, budget.turn_budget():
        clock.return_value = budget.TURN_SECONDS - 4
        assert budget.reserve({}, 90)[1] == 4
        clock.return_value += 5
        with pytest.raises(HTTPException, match="等待上限"), turns.commit():
            pytest.fail("late draft commit")


def test_catalog_failure_does_not_cancel_sibling_or_duplicate_query():
    def find(query, limit):
        if query == "bad":
            raise HTTPException(503, "private")
        return ["ok"]

    session = SimpleNamespace(results={}, progress=Mock(), read=Mock(return_value={"title": "ok"}),
                              provider=SimpleNamespace(normalize_query=str, search=Mock(side_effect=find)),
                              search_results=lambda term, items: items)
    calls = [("read_project", {"slug": "ok"}), ("search_web", {"query": "bad"}),
             ("search_web", {"query": "ok"}), ("search_web", {"query": "ok"})]
    results = resolve_reads(session, [(call(name, **args), args) for name, args in calls])
    assert session.provider.search.call_count == 2
    assert results[0][1]["title"] == "ok" and "error" in results[1][1] and "private" not in str(results)
    assert results[2][1] == results[3][1] == ["ok"]


def test_many_calls_are_bounded_and_repeated_reads_end_in_text():
    def lookup(name, args):
        return args

    session = SimpleNamespace(prepare=lambda _: ({"lookup": {"required": ["id"]}}, {}),
                              context=SimpleNamespace(wiki=False), results={}, read=Mock(side_effect=lookup))
    calls = [call("lookup", id=str(i)) for i in range(MAX_BATCH_CALLS)]
    payload = {"messages": []}
    with patch("atlas.ai.settings.request_message", side_effect=[{"tool_calls": calls}] * 2 + [{"content": "ok"}]):
        assert dispatch(session, None, payload)["content"] == "ok"
    assert payload["tool_choice"] == "none" and session.read.call_count == MAX_BATCH_CALLS
    with patch("atlas.ai.settings.request_message", return_value={"tool_calls": calls + calls[:1]}):
        with pytest.raises(HTTPException, match="工具过多"):
            dispatch(session, None, {"messages": []})
    assert session.read.call_count == MAX_BATCH_CALLS
