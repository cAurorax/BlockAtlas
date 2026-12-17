"""Validate explicit edits and bind ordinals to the current thread's displayed list."""

import re

from fastapi import HTTPException

from atlas.ai.recommendations.queries import NUMERALS, search_term
from atlas.ai.validation import ModelResultError

from .intent import EditIntent

SHADER_OPS = ("add_shader", "remove_shader")
EDIT_OPS = ("add", "remove", "lock", "unlock", "undo", "search_add", "choose", *SHADER_OPS)
EDIT_TOOL = {
    "type": "function",
    "function": {
        "name": "edit_pack",
        "description": "玩家明确要求修改草稿时使用。",
        "parameters": {
            "type": "object",
            "properties": {
                "operations": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "op": {"type": "string", "enum": list(EDIT_OPS)},
                            "value": {"type": "string"},
                        },
                        "required": ["op", "value"],
                    },
                }
            },
            "required": ["operations"],
        },
    },
}


_INDEX = re.compile(r"第\s*(\d{1,4}|[一二两三四五六七八九十])\s*(?:个|款|项|包|条|号)")
_UNKNOWN = "你指的是哪一项？请告诉我名称。"


def _choose(text, value, shown, indices, intent):
    if not re.fullmatch(r"[0-9]{1,4}", value) or not 1 <= int(value) <= len(shown):
        return None
    if indices and value not in indices:
        return None
    card = shown[int(value) - 1]
    shader = card.get("kind") == "shader"
    if intent.wrong_card_kind(value if indices else None, shader):
        return None
    names = [indices[value]] if indices else [card["slug"], card.get("title") or card["slug"]]
    if not indices and len(shown) > 1 and not any(name.casefold() in text.casefold() for name in names):
        return None
    intent.require("choose", card["slug"], shader=shader, ordinal=value if indices else None)
    return card["slug"]


def parse_edits(data, text, catalog, shown, *, projects=None, sources=(), selection=None):
    ops = data["ops"]
    if set(data) != {"ops"} or not isinstance(ops, list) or not 0 < len(ops) <= 24:
        raise ValueError()
    result = []
    indices = {str(NUMERALS.get(m[1], m[1])): m[0] for m in _INDEX.finditer(text)}
    intent = EditIntent(text, catalog, shown, projects, sources, indices, selection)
    for op, value in ops:
        if op not in EDIT_OPS or not isinstance(value, str):
            raise ValueError()
        # Some models expand an ordinal into a name or version key. Bind it
        # to the player's global index in the actual list for this thread.
        if len(ops) == len(indices) == 1 and op in ("add", "add_shader", "choose", "search_add"):
            op, value = "choose", next(iter(indices))
        if op == "choose":
            value = _choose(text, value, shown, indices, intent)
            if value is None:
                return [("reply", _UNKNOWN)], 0
        elif op in SHADER_OPS:
            value = value.strip()
            if not 0 < len(value) <= 120 or value.casefold() not in text.casefold():
                raise HTTPException(422, "请在本次指令中写明光影包的准确名称")
            intent.require(op, value, shader=True)
        elif op == "search_add":
            value = search_term(value)
            op, value = intent.require(op, value)
            if op == "add" and value not in catalog and value not in (projects or ()):
                raise HTTPException(422, "请先核实该项目，草稿未修改。")
        elif op == "undo":
            if len(ops) != 1 or value:
                raise ValueError()
            intent.require(op, value)
        elif value not in catalog and not (projects is not None and op == "add" and value in projects):
            raise ModelResultError(
                "模型指定了未核实的 Mod，草稿未修改。请先搜索该项目，或从资源页选取后再试。"
            )
        else:
            intent.require(op, value)
        result.append((op, value))
    if sum(op == "search_add" for op, _ in result) > 4:
        raise HTTPException(
            422,
            "模型拆出了超过 4 次独立搜索，草稿未修改。请指定一个玩法和数量，例如“按冒险主题批量加入 10 个 Mod”。",
        )
    return result, 1
