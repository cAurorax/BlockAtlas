"""Offline checks for fragmented SSE and local assistant dispatch."""

import json
from types import SimpleNamespace
from unittest import TestCase, main
from unittest.mock import Mock, patch

from atlas.ai import settings as ai_settings
from atlas.ai.providers import transport as ai_transport
from atlas.ai.tools.assistant import Assistant
from atlas.ai.tools.recommendation_batch import plan_searches


def packet(**delta):
    return b"data: " + json.dumps({"choices": [{"delta": delta}]}).encode()


def tool(name, args):
    return {"function": {"name": name, "arguments": args}}


class ProtocolTests(TestCase):
    def test_combined_lookups_validate_before_dispatch(self):
        functions = {"recommend": {}, "search_web": {"required": ["query"]}, "read_selection": {"required": []}}
        calls = [tool("read_selection", "{}"), tool("recommend", '{"query":"recipe"}')]
        for extra in [tool("search_web", '{"query":"Bearer hidden"}'), tool("unavailable", "{}"),
                      tool("search_web", '{"query":"recipe","unexpected":1}')]:
            with self.assertRaises(ValueError):
                plan_searches([*calls, extra], functions, "看看有没有类似的mod", {})
        group, reads = plan_searches([*calls, tool("search_web", '{"query":"crafting"}')],
                                   functions, "类似的 Mod", {})
        self.assertEqual([c for c, _ in reads], calls[:1])
        self.assertEqual(group.operations(), ([("recommend", ["recipe", "crafting"])], 3))

    def test_fragments_remain_private(self):
        events = []
        stream = [
            packet(
                content="ok",
                reasoning_content="private",
                tool_calls=[dict(tool("read_", '{"key":'), index=0, id="original")],
            ),
            packet(tool_calls=[dict(tool("project", '"secret"}'), index=0)]),
        ]
        with self.assertRaises(ValueError):
            ai_transport.read_deltas(stream, events.append)
        message = ai_transport.read_deltas([*stream, b"data: [DONE]"], events.append)
        self.assertEqual(message["reasoning_content"], "private")
        self.assertEqual(
            message["tool_calls"], [dict(tool("read_project", '{"key":"secret"}'), id="original")]
        )
        self.assertNotIn("secret", str(events))
        self.assertNotIn("private", str(events))
        self.assertIn({"delta": "ok"}, events)

    def run_batch(self, calls, read):
        payload = {"messages": []}
        session = SimpleNamespace(
            prepare=lambda _: ({"lookup": {"required": ["key"]}}, {}),
            context=SimpleNamespace(wiki=False),
            results={},
            read=read,
        )
        with patch.object(
            ai_settings,
            "request_message",
            side_effect=[{"tool_calls": calls, "reasoning_content": "internal"}, {"content": "answer"}],
        ):
            self.assertEqual(Assistant.run(session, None, payload), {"content": "answer"})
        return payload["messages"]

    def test_invalid_second_call_prevents_first_lookup(self):
        read = Mock(return_value={})
        with self.assertRaises(ValueError):
            self.run_batch([tool("lookup", '{"key":"a"}'), tool("lookup", '{"key":2}')], read)
        read.assert_not_called()

    def test_cached_result_still_answers_each_call(self):
        read = Mock(return_value={"value": 3})
        call = tool("lookup", '{"key":"a"}')
        assistant, first, second = self.run_batch([dict(call, id="remote"), call], read)
        read.assert_called_once_with("lookup", {"key": "a"})
        self.assertEqual(assistant["reasoning_content"], "internal")
        self.assertEqual([item["id"] for item in assistant["tool_calls"]], ["remote", "call_0_1"])
        self.assertEqual([first["tool_call_id"], second["tool_call_id"]], ["remote", "call_0_1"])
        self.assertEqual(first["content"], second["content"])


if __name__ == "__main__":
    main()
