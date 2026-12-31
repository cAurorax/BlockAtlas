"""Plan one search per resource kind before any I/O. Never execute a model write here."""

import json
import re
from dataclasses import dataclass

from atlas.ai.conversations.intent import wants_batch_add
from atlas.ai.recommendations.queries import (
    MAX_ALTERNATIVES,
    SEARCH_TOOLS,
    next_request,
    search_request,
    search_term,
)

from .protocol import validated_calls

WRITES = {"edit_pack", "suggest_post", "suggest_jvm", "suggest_game_commands"}
KIND = {"recommend": "mod", "preview_mod_batch": "mod", "recommend_shaders": "shader"}


@dataclass(frozen=True)
class Search:
    operation: str
    terms: list | tuple
    limit: int


@dataclass(frozen=True)
class SearchPlan:
    groups: tuple[Search, ...]

    def operations(self):
        if len(self.groups) == 1:
            item = self.groups[0]
            return [(item.operation, item.terms)], item.limit
        return [("recommend_both", self.groups)], 0


def _target(question):
    mod = bool(re.search(r"(?<![a-z])mods?(?![a-z])|模组", question, re.I))
    shader = bool(re.search(r"shader|光影", question, re.I))
    if mod != shader:
        return "mod" if mod else "shader"


def plan_searches(calls, functions, question, pools):
    """A continuation wins over a fresh search of the same kind.

    Only affirmative batch requests can yield a preview. Ignore spurious edits
    in a recommendation turn, including when the sole search was a batch tool.
    """
    names = {c["function"]["name"] for c in calls}
    if not names <= functions.keys():
        raise ValueError()
    reads = [c for c in calls if c["function"]["name"] not in SEARCH_TOOLS | WRITES]
    parsed = validated_calls(reads, functions)
    web = [search_term(a["query"]) for c, a in parsed if c["function"]["name"] == "search_web"]
    groups = {}
    followups = {}
    preview = "preview_mod_batch" in names and wants_batch_add(question)
    for call in calls:
        fn = call["function"]
        name = fn["name"]
        if name not in SEARCH_TOOLS:
            continue
        args = json.loads(fn["arguments"])
        if name == "next_batch":
            ops, count = next_request(pools, args)
            kind, extra = ops[0][1]
            saved = followups.setdefault(kind, ([], count))
            saved[0].extend(extra)
        else:
            # Validate even discarded groups, before any reads are scheduled.
            search_request("", [args], operation=name)
            groups.setdefault(KIND[name], []).append(args)

    kinds = list(dict.fromkeys([*followups, *groups]))
    target = _target(question)
    if preview:
        kinds = ["mod"]
    elif len(kinds) > 1 and target:
        kinds = [target]
    if "mod" in kinds and "read_project" not in names:
        parsed = [(c, a) for c, a in parsed if c["function"]["name"] != "search_web"]

    result = []
    for kind in kinds:
        entries = groups.get(kind, [])
        keywords = web if kind == "mod" else []
        if kind in followups and not preview:
            extra, count = followups[kind]
            additional = [term for a in entries for term in [a["query"], *a.get("alternatives", [])]]
            terms = list(dict.fromkeys([*extra, *additional, *keywords]))[:MAX_ALTERNATIVES]
            result.append(Search("next_batch", (kind, terms), count))
            continue
        operation = "preview_mod_batch" if preview else "recommend_shaders" if kind == "shader" else "recommend"
        ops, count = search_request(question if len(kinds) == 1 else "", entries, operation=operation)
        terms = list(dict.fromkeys([*ops[0][1], *keywords]))
        result.append(Search(operation, terms, count))
    if len(result) == 2 and sum(item.limit for item in result) > 10:
        # Reserve room for both kinds within the turn-wide card cap.
        first = max(10 - result[1].limit, min(result[0].limit, 5))
        result = [Search(item.operation, item.terms, n) for item, n in zip(result, (first, 10 - first))]
    return SearchPlan(tuple(result)), parsed
