"""Validate local tool batches before dispatch and pair results with calls."""

import json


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
        if name in ("edit_pack", "suggest_post", "suggest_jvm") and len(calls) != 1:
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
    assistant["tool_calls"].append({"id": call_id, "type": "function", "function": call["function"]})
    messages.append(
        {"role": "tool", "tool_call_id": call_id, "content": json.dumps(result, ensure_ascii=False)}
    )
