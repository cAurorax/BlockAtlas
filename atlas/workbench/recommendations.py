"""Map ranked releases to conversation cards and recheck a pinned shader on preview."""

from atlas.ai.conversations import memory
from atlas.ai.recommendations.mods import select_mods
from atlas.ai.recommendations.queries import search_term
from atlas.ai.recommendations.shaders import select_shaders
from atlas.packs.drafts import fail
from atlas.resources import shaders


def restore_pool(state):
    """Older threads have cards and keywords but no queued search results."""
    if state.get("_pools"):
        return
    cards = state.get("recommendations") or []
    if not cards or not state.get("search_terms"):
        return
    try:
        terms = [search_term(term) for term in state["search_terms"][:5]]
    except ValueError:
        return
    kind = "shader" if cards[0].get("kind") == "shader" else "mod"
    request = next((m[0] for m in reversed(state["messages"]) if m[2:3] == ["recommendations"]), "")
    state["_pools"] = {
        "last": kind,
        kind: {
            "request": request or " ".join(terms),
            "remaining": [],
            "seen": [card.get("project_slug") or card["slug"] for card in cards],
            "terms": terms,
            "limit": min(10, len(cards)),
        },
    }


def recommend(op, provider, cfg, request, terms, catalog, state, limit, trace, *, observation=None):
    pools = state.setdefault("_pools", {})
    if op == "next_batch":
        kind, extra = terms
        pool = pools[kind]
        terms = list(dict.fromkeys([*extra, *pool["terms"]]))
        preferences = pool.setdefault("preferences", {})
        memory.update_preferences(preferences, request)
        labels = "、".join(preferences.values())
        refinement = f"\n后续偏好：{labels}" if labels else ""
        request = f"原始需求：{pool['request']}{refinement}\n本次追问：{request}"
    else:
        kind = "shader" if op == "recommend_shaders" else "mod"
        pool = pools[kind] = {"request": request, "remaining": [], "seen": [], "terms": []}
    pools["last"] = kind
    pool["limit"] = limit
    searched = []
    if kind == "shader":
        matches, scope = select_shaders(
            cfg, request, terms, state, limit, searched=searched, trace=trace, pool=pool, observation=observation
        )
        empty = "没找到符合要求且适配 Iris 和 1.20.1 的正式版光影包。请换个关键词或放宽条件。"
    else:
        matches, scope = select_mods(
            provider, cfg, request, terms, catalog, state, limit, searched=searched, trace=trace, pool=pool,
            observation=observation,
        )
        empty = "本轮没有找到有资料支持且兼容的 Mod。"
    if pool["remaining"]:
        scope += f"还有 {len(pool['remaining'])} 个候选待核验。"
    elif pool.get("has_more") and not matches:
        scope += "可以换一批继续检索。"
    elif op == "next_batch" and not matches:
        empty = "这组条件下暂时没有更多可用项目，可以换个玩法或风格继续找。"
    return _show_recommendations(state, scope, searched, matches, empty + scope)


def _show_recommendations(s: dict, scope: str, searched: list, matches, no_match: str) -> tuple[str, bool]:
    s["search_notice"] = scope
    s["search_terms"] = searched
    cards = [
        {
            "icon": item.get("icon"),
            "downloads": item.get("downloads"),
            "version": item.get("version"),
            "slug": item["slug"],
            "title": item["title"],
            "reason": reason,
            "description": (item.get("description") or "")[:800],
            **(
                {
                    "kind": "shader",
                    "project_slug": item["project_slug"],
                    "project_id": item["project_id"],
                    "version_id": item["id"],
                }
                if item.get("kind") == "shader"
                else {}
            ),
        }
        for item, _, reason in matches
    ]
    listed = bool(cards)
    s["recommendations"] = cards
    s.pop("recommendation", None)
    if cards:
        s["recommendation"] = cards[0]
    reply = (
        "\n".join(f"{n}. {card['title']}：{card['reason']}" for n, card in enumerate(cards, 1)) + scope
        if cards
        else no_match
    )
    return reply, listed


def card_sources(cards):
    # The active recommendation list changes on the next search. Keep the
    # project identity with this turn for history, copying and sharing.
    return [{k: item[k] for k in ("slug", "title", "kind", "project_slug") if k in item} for item in cards]


def verify_shader_choice(card, context):
    if not card:
        fail("光影推荐列表已更新，请重新选择")
    if not context.online:
        fail("联网搜索已关闭，请先开启联网后重试。")
    key, entry = shaders.resolve_shader(card["project_id"], card["version_id"])
    if key != card["slug"] or "1.20.1" not in entry["game_versions"]:
        fail("光影包版本已变更，请重新搜索")
    return key, entry
