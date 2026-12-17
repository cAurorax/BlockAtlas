"""Verify official Iris releases for the ranked shader packs."""

from fastapi import HTTPException

from atlas.ai.conversations import turns as chat_turns
from atlas.resources import shaders

from .discovery import TRANSIENT, reporter
from .pool import candidate_page, defer_matches
from .ranking import rank


def select_shaders(cfg, request, terms, draft, limit, *, searched, trace, pool=None, observation=None):
    progress = reporter(trace, "recommend_shaders")
    candidates, errors = candidate_page(
        shaders.search_candidates, terms, searched, progress, request, limit, pool, shader=True
    )
    ranked = rank(cfg, request, draft, limit, candidates, errors, progress, shader=True, observation=observation)
    choices = []
    failed_checks = 0
    for index, (slug, reason) in enumerate(ranked[: limit + 5]):
        chat_turns.check()
        item = candidates[slug]
        progress(f"正在核对「{item['title'][:120]}」的正式版", ["Iris · 1.20.1"])
        try:
            _, entry = shaders.resolve_shader(item["project_id"])
        except HTTPException as exc:
            if exc.status_code not in (404, 413, 422) and exc.status_code not in TRANSIENT:
                raise
            if exc.status_code in TRANSIENT:
                errors.append(exc)
                failed_checks += 1
            progress("核验失败，已跳过", [item["title"], exc.detail])
            if failed_checks >= 2:
                defer_matches(pool, candidates, ranked[index + 1:])
                break
            continue
        if entry["project_id"] != item["project_id"] or "1.20.1" not in entry["game_versions"]:
            progress("项目或游戏版本不符，已跳过", [item["title"]])
            continue
        choices.append(({**entry, "kind": "shader", "icon": entry.get("thumbnail_url")}, [], reason))
        if len(choices) == limit:
            defer_matches(pool, candidates, ranked[index + 1:])
            break
    if not choices and errors:
        raise errors[0]
    scope = "部分搜索或版本核验未成功。" if errors else ""
    if 0 < len(choices) < limit:
        scope += f"本轮目标 {limit} 项，只有 {len(choices)} 项通过资料和兼容性核验。"
    progress(f"筛选完成，匹配 {len(choices)} 款光影包", [item["title"] for item, _, _ in choices])
    return choices, scope
