"""Bounded per-conversation candidate queues. No model, storage or HTTP calls."""
import re

from .discovery import discover


def _record(item):
    # Persist only the fields used for sorting, display and release resolution.
    record = {k: item[k] for k in ("slug", "project_id", "title", "icon", "icon_url", "downloads", "follows")
              if k in item}
    record["description"] = (item.get("description") or "")[:800]
    record["categories"] = (item.get("categories") or [])[:24]
    return record


def _ordered(items, request, terms):
    niche = re.search(r"冷门|小众|宝藏|underrated|hidden gem", request, re.I)
    words = {word.casefold() for term in terms for word in term.split()}

    def score(item):
        title = item["title"].casefold()
        tags = {tag.casefold() for tag in item["categories"]}
        relevant = sum(word in title or word in tags for word in words)
        downloads = item.get("downloads")
        # Interest is not a review score. Missing data must not look like zero downloads.
        rarity = -downloads if isinstance(downloads, int) else float("-inf")
        return (bool(item["description"]), bool(relevant), rarity if niche else 0, relevant)

    # Stable ties preserve the interleaved search order across keywords.
    return sorted(items, key=score, reverse=True)


def candidate_page(search, terms, searched, progress, request, limit, pool, *, shader=False, exclude=()):
    label = "正在 Modrinth 查找光影包" if shader else "正在 Modrinth 查找"
    errors = []
    size = max(6, limit + 3)
    if pool and pool["remaining"]:
        items = pool["remaining"]
        searched.extend(pool["terms"])
        progress(f"继续筛选上次保留的 {len(items)} 个候选")
    else:
        skip = set(exclude)
        if pool:
            skip.update(pool["seen"])
        found, errors = discover(search, terms, searched, progress, label=label, exclude=skip)
        items = [_record(item) for item in found.values()]
        if len(items) > size:
            items = _ordered(items, request, searched or [])
    page = {item["slug"]: item for item in items[:size]}
    if pool is not None:
        pool["remaining"] = items[size:]
        pool["terms"] = list(searched)
        pool["seen"] = list(dict.fromkeys([*pool["seen"], *page]))[-240:]
    if len(items) > size:
        progress(f"从 {len(items)} 个候选中预筛出 {len(page)} 个，保留其余 {len(items) - size} 个")
    return page, errors


def defer_matches(pool, candidates, remaining):
    """Keep ranked backups that were never checked because this page was full."""
    if pool is not None:
        pool["remaining"].extend(candidates[slug] for slug, _ in remaining)
