"""Validate explicit edits and bind ordinals to the current thread's displayed list."""

import re

from fastapi import HTTPException

from atlas.ai.recommendations.queries import NUMERALS, search_term
from atlas.ai.validation import ModelResultError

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


def _check_shader_intent(text, op, term=None):
    clauses = (
        [text]
        if term is None
        else [part for part in re.split(r"[，,；;。]|然后|并且", text) if term.casefold() in part.casefold()]
    )
    if term is not None and (not 0 < len(term) <= 120 or not clauses):
        raise HTTPException(422, "请在本次指令中写明光影包的准确名称")
    if any(
        re.search(
            r"不要|别|暂不|不想|不用|不(?:移除|删|加|添加|去掉)|能否|可不可以|可以吗|[?？]|don't|do not",
            part,
            re.I,
        )
        for part in clauses
    ):
        raise HTTPException(422, "光影包操作意图不明确，草稿未变更")
    intent = (
        r"移除|删除|去掉|删掉|移出|\b(?:remove|delete)\b"
        if op == "remove_shader"
        else r"加入|添加|加上|加到|加进|放到|放进|装上|安装|\b(?:add|install|include)\b"
    )
    if not any(re.search(intent, part, re.I) for part in clauses):
        raise HTTPException(422, "请明确指定要加入或移除的光影包，草稿未变更")


def parse_edits(data, text, catalog, shown, *, projects=None):
    ops = data["ops"]
    if set(data) != {"ops"} or not isinstance(ops, list) or not 0 < len(ops) <= 24:
        raise ValueError()
    result = []
    # Some models expand a displayed ordinal into a name or version key.
    # Bind the preview to the player's explicit index in this thread.
    ordinal = None
    if projects is not None and len(ops) == 1 and shown and shown[0].get("kind") == "shader":
        indices = list(re.finditer(r"第\s*(\d{1,4}|[一二两三四五六七八九十])\s*(?:个|款|项|包)", text))
        if len(indices) == 1:
            ordinal = indices[0]
    for op, value in ops:
        if op not in EDIT_OPS or not isinstance(value, str):
            raise ValueError()
        if ordinal and op in ("add_shader", "choose"):
            if re.search(r"(?:mod\b|模组)", text, re.I) and "光影" not in text:
                return [("reply", "当前列表是光影包，请告诉我想加入的 Mod 名称。")], 0
            op, value = "choose", str(NUMERALS.get(ordinal[1], ordinal[1]))
        if op == "choose":
            if not value.isascii() or not value.isdigit() or not 1 <= int(value) <= len(shown):
                return [("reply", "你指的是哪一项？请告诉我名称。")], 0
            if shown[int(value) - 1].get("kind") == "shader":
                _check_shader_intent(text, "add_shader", ordinal[0] if ordinal else None)
            value = shown[int(value) - 1]["slug"]
        elif op in SHADER_OPS:
            value = value.strip()
            _check_shader_intent(text, op, value)
        elif op == "search_add":
            value = search_term(value)
        elif op == "undo":
            if len(ops) != 1 or value:
                raise ValueError()
        elif value not in catalog and not (projects is not None and op == "add" and value in projects):
            raise ModelResultError(
                "模型指定了未核实的 Mod，草稿未修改。请先搜索该项目，或从资源页选取后再试。"
            )
        result.append((op, value))
    if sum(op == "search_add" for op, _ in result) > 4:
        raise HTTPException(
            422,
            "模型拆出了超过 4 次独立搜索，草稿未修改。请指定一个玩法和数量，例如“按冒险主题批量加入 10 个 Mod”。",
        )
    return result, 1
