"""Bind isolated recommendation queues to one numbered list in the current thread."""

from copy import deepcopy

from fastapi import HTTPException

from atlas.ai.conversations import memory, turns
from atlas.ai.tools.recommendation_batch import Search

from .recommendations import recommend


def _kind(search):
    if search.operation == "next_batch":
        return search.terms[0]
    return "shader" if search.operation == "recommend_shaders" else "mod"


def run_search(op, value, limit, provider, cfg, question, catalog, state, trace, agent):
    searches = value if op == "recommend_both" else [Search(op, value, limit)]
    cards, notices, keywords, failures = [], [], [], []
    more = None
    for search in searches:
        turns.check()
        kind = _kind(search)
        label = "光影包" if kind == "shader" else "Mod"
        if search.operation == "next_batch" and agent:
            agent.progress("换一批" + label, tool="next_batch")
        # Stage each queue separately so a partial failure never consumes its candidates.
        local = dict(state)
        for key in ("_pools", "_memory"):
            if key in state:
                local[key] = deepcopy(state[key])
        observation = memory.visual_context(
            local, search.operation, search.terms, agent.visual_observation() if agent else None
        )
        try:
            reply, listed = recommend(
                search.operation, provider, cfg, question, search.terms, catalog, local,
                search.limit, trace, observation=observation,
            )
        except HTTPException as exc:
            if len(searches) == 1 or exc.status_code not in (429, 502, 503, 504):
                raise
            failures.append(exc)
            notices.append(f"{label} 暂时无法核验，请稍后重试。")
            continue
        for key in ("_pools", "_memory"):
            state[key] = local[key]
        pool = local["_pools"][kind]
        if not listed and (pool["remaining"] or pool.get("has_more")):
            more = kind
        cards.extend(local["recommendations"])
        keywords.extend(local["search_terms"])
        notice = local["search_notice"] if listed else reply
        if notice:
            notices.append(f"{label} · {notice}" if len(searches) > 1 else notice)
    if len(failures) == len(searches):
        raise failures[0]
    if agent and more and not cards:
        agent.meta["more_candidates"] = more
    state["recommendations"] = cards
    state.pop("recommendation", None)
    if cards:
        state["recommendation"] = cards[0]
    state["search_terms"] = list(dict.fromkeys(keywords))
    if len(searches) == 1:
        state["search_notice"] = local["search_notice"]
        return reply, listed
    state["search_notice"] = "\n".join(notices)
    lines = [f"{i}. {c['title']}：{c['reason']}" for i, c in enumerate(cards, 1)]
    return "\n".join(lines + notices), bool(cards)
