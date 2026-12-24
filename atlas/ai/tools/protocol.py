"""Validate local tool batches before dispatch and pair results with calls."""

import json

from atlas.ai.recommendations.queries import search_term


def function(name, description, **params):
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {
                "type": "object",
                "properties": {
                    key: {"type": "string", "description": value} for key, value in params.items()
                },
                "required": list(params),
                "additionalProperties": False,
            },
        },
    }


def validated_calls(calls, functions):
    """Search groups and edit operations have their own conversation validators."""
    batch = []
    for call in calls:
        fn = call["function"]
        name = fn["name"]
        args = json.loads(fn["arguments"])
        if name not in functions or not isinstance(args, dict):
            raise ValueError()
        if name == "search_web":
            search_term(args["query"])
        if name in ("search_vanilla_wiki", "search_workshop_guide") and not 1 <= len(args["query"].strip()) <= 400:
            raise ValueError()
        if name == "edit_pack":
            if set(args) != {"operations"} or not isinstance(args["operations"], list) or not 1 <= len(args["operations"]) <= 24:
                raise ValueError()
            for op in args["operations"]:
                if not isinstance(op, dict) or set(op) != {"op", "value"} or not all(isinstance(v, str) for v in op.values()):
                    raise ValueError()
        if name == "suggest_post":
            args.setdefault("title", "")
        if name != "edit_pack":
            if set(args) != set(functions[name]["required"]) or not all(
                isinstance(x, str) for x in args.values()
            ):
                raise ValueError()
        batch.append((call, args))
    return batch


def append_result(messages, assistant, call, result, *, fallback_id):
    call_id = call.get("id") or fallback_id
    used = {c["id"] for c in assistant["tool_calls"]}
    if call_id in used:
        call_id = fallback_id
        while call_id in used:
            call_id += "_1"
    entry = {"id": call_id, "type": "function", "function": call["function"]}
    if call.get("extra_content") is not None:
        entry["extra_content"] = call["extra_content"]
    assistant["tool_calls"].append(entry)
    messages.append(
        {"role": "tool", "tool_call_id": call_id, "content": json.dumps(result, ensure_ascii=False)}
    )
