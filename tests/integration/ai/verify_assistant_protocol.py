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
        sig = {"google": {"thought_signature": "sig-abc"}}
        stream = [
            packet(
                content="ok",
                reasoning_content="private",
                tool_calls=[dict(tool("read_", '{"key":'), index=0, id="original", extra_content=sig)],
            ),
            packet(tool_calls=[dict(tool("project", '"secret"}'), index=0)]),
        ]
        with self.assertRaises(ValueError):
            ai_transport.read_deltas(stream, events.append)
        message = ai_transport.read_deltas([*stream, b"data: [DONE]"], events.append)
        self.assertEqual(message["reasoning_content"], "private")
        self.assertEqual(
            message["tool_calls"],
            [dict(tool("read_project", '{"key":"secret"}'), id="original", extra_content=sig)],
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
        sig = {"google": {"thought_signature": "sig-xyz"}}
        call = tool("lookup", '{"key":"a"}')
        assistant, first, second = self.run_batch([dict(call, id="remote", extra_content=sig), call], read)
        read.assert_called_once_with("lookup", {"key": "a"})
        self.assertEqual(assistant["reasoning_content"], "internal")
        self.assertEqual([item["id"] for item in assistant["tool_calls"]], ["remote", "call_0_1"])
        self.assertEqual(assistant["tool_calls"][0]["extra_content"], sig)
        self.assertNotIn("extra_content", assistant["tool_calls"][1])
        self.assertEqual([first["tool_call_id"], second["tool_call_id"]], ["remote", "call_0_1"])
        self.assertEqual(first["content"], second["content"])

    def test_non_streaming_preserves_extra_content(self):
        import io
        import urllib.request

        sig = {"google": {"thought_signature": "sig-ns"}}
        body = json.dumps(
            {
                "choices": [
                    {
                        "message": {
                            "content": None,
                            "tool_calls": [dict(tool("lookup", '{"key":"a"}'), id="c1", extra_content=sig)],
                        }
                    }
                ]
            }
        ).encode()
        cfg = ai_settings.Config("gemini-3.5-flash-lite", ai_settings.GEMINI_TEXT_URL, "k", True, "env")
        with patch.object(urllib.request.OpenerDirector, "open", return_value=io.BytesIO(body)):
            message = ai_settings.request_message(cfg, {"messages": [], "tools": [{}]})
        self.assertEqual(message["tool_calls"][0]["extra_content"], sig)

    def test_parallel_tool_calls_without_index(self):
        events = []
        sig = {"google": {"thought_signature": "sig-par"}}
        # Gemini OpenAI-compatible SSE emits parallel tool_calls without an index field.
        stream = [
            packet(
                tool_calls=[
                    dict(tool("recommend", '{"query":"appleskin"}'), id="call_a", extra_content=sig),
                    dict(tool("recommend", '{"query":"fallingtree"}'), id="call_b"),
                ]
            ),
            # Subsequent chunk without index, matching an existing id or continuing without id/name.
            packet(
                tool_calls=[
                    dict(tool("recommend_shaders", '{"query":"comp'), id="call_c"),
                ]
            ),
            packet(
                tool_calls=[
                    tool("", 'lementary"}'),
                ]
            ),
            b"data: [DONE]",
        ]
        message = ai_transport.read_deltas(stream, events.append)
        self.assertEqual(
            message["tool_calls"],
            [
                dict(tool("recommend", '{"query":"appleskin"}'), id="call_a", extra_content=sig),
                dict(tool("recommend", '{"query":"fallingtree"}'), id="call_b"),
                dict(tool("recommend_shaders", '{"query":"complementary"}'), id="call_c"),
            ],
        )

        # Repeated index=0 with distinct ids must not be merged into one call.
        dup_events = []
        dup_stream = [
            packet(
                tool_calls=[
                    dict(tool("recommend", '{"query":"appleskin"}'), index=0, id="dup_a", extra_content=sig),
                    dict(tool("recommend", '{"query":"fallingtree"}'), index=0, id="dup_b"),
                ]
            ),
            b"data: [DONE]",
        ]
        dup_message = ai_transport.read_deltas(dup_stream, dup_events.append)
        self.assertEqual(
            dup_message["tool_calls"],
            [
                dict(tool("recommend", '{"query":"appleskin"}'), id="dup_a", extra_content=sig),
                dict(tool("recommend", '{"query":"fallingtree"}'), id="dup_b"),
            ],
        )


if __name__ == "__main__":
    main()
