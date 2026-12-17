"""Resolve Fabric releases, dependencies, locks and conflicts for Mod suggestions."""

from fastapi import HTTPException

from atlas.ai.conversations import turns as chat_turns
from atlas.packs.foundation import FABRIC_API
from atlas.packs.rules import prepare_selection
from atlas.resources.providers import resolve_selection

from .discovery import TRANSIENT, reporter
from .pool import candidate_page, defer_matches
from .ranking import rank


def fits_pack(slug, catalog, mods):
    try:
        prepare_selection([*mods, slug],catalog)
    except HTTPException:
        return False
    return True


def select_mods(
    provider,
    cfg,
    request,
    query,
    catalog,
    draft,
    limit,
    check_current_pack=True,
    *,
    searched=None,
    trace=None,
    batch=False,
    pool=None,
    observation=None,
):
    terms = query if isinstance(query, list) else [query]
    progress = reporter(trace, "recommend")
    candidates, errors = candidate_page(
        provider.search, map(provider.normalize_query, terms), searched, progress, request, limit, pool,
        exclude=[FABRIC_API, *draft["mods"]] if batch else (),
    )
    ranked = rank(cfg, request, draft, limit, candidates, errors, progress, observation=observation)
    choices = []
    failed_checks = 0
    if ranked:
        # Recommendations are independent. A single preview must also fit as a set.
        staged = {}
        for index, (slug, reason) in enumerate(ranked):
            chat_turns.check()
            if slug in staged:
                continue
            name = candidates[slug]["title"]
            progress(f"正在核对「{name[:120]}」的版本、依赖与冲突", ["Fabric 1.20.1"])
            try:
                current = {**draft, "mods": [*draft["mods"], *staged]} if staged else draft
                target, entries = resolve_selection(provider, slug, catalog | staged, current)
                resolved = {entry["slug"]: entry for entry in [*entries, target]}
                if any(staged[k]["id"] != resolved[k]["id"] for k in staged.keys() & resolved.keys()):
                    progress("与本批其他 Mod 所需版本不兼容，已跳过", [name])
                    continue
                resolved = staged | resolved
                if check_current_pack:
                    prepare_selection([*draft["mods"], *resolved],catalog | resolved)
            except HTTPException as exc:
                if exc.status_code in TRANSIENT:
                    errors.append(exc)
                    failed_checks += 1
                    progress("暂时无法核对版本，已跳过", [name])
                    if failed_checks >= 2:
                        defer_matches(pool, candidates, ranked[index + 1:])
                        break
                    continue
                if exc.status_code == 422:
                    progress("版本或依赖不可用，已跳过", [name])
                    continue
                raise
            if slug in resolved and (
                not check_current_pack or fits_pack(slug, catalog | resolved, current["mods"])
            ):
                meta = candidates[slug]
                target = {
                    **resolved[slug],
                    "downloads": meta.get("downloads"),
                    "icon": meta.get("icon") or resolved[slug].get("icon"),
                }
                choices.append((target, entries, reason))
                if batch:
                    staged = resolved
                if len(choices) == limit:
                    defer_matches(pool, candidates, ranked[index + 1:])
                    break
            else:
                progress("与当前草稿不兼容，已跳过", [name])
    if not choices and errors:
        raise errors[0]
    scope = "部分搜索或版本核验未成功。" if errors else ""
    if batch and len(choices) < limit:
        scope += f"目标 {limit} 个，找到 {len(choices)} 个符合要求且兼容的新 Mod。已在草稿中的项目和自动补齐的依赖不计入数量。"
    elif 0 < len(choices) < limit:
        scope += f"本轮目标 {limit} 项，只有 {len(choices)} 项通过资料和兼容性核验。"
    progress(f"筛选完成，匹配 {len(choices)} 项", [item["title"] for item, _, _ in choices])
    return choices, scope
