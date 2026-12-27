"""Bounded per-conversation candidate queues. No model, storage or HTTP calls."""
import re

from .discovery import MAX_CANDIDATES, discover

MAX_TERMS = 12
MAX_SEEN = 240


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
        return (bool(item["description"]), bool(relevant), rarity if niche else 0, 0 if len(terms) > 1 else relevant)

    # Stable ties preserve the interleaved search order across keywords.
    return sorted(items, key=score, reverse=True)


def candidate_page(search, terms, searched, progress, request, limit, pool, *, shader=False, exclude=()):
    label = "正在 Modrinth 查找光影包" if shader else "正在 Modrinth 查找"
    errors = []
    size = max(6, limit + 3)
    queries = list(dict.fromkeys(q.strip().casefold() for q in terms if q.strip()))[:MAX_TERMS]
    previous = pool or {}
    offsets = previous.get("offsets", {}).copy()
    queued = previous.get("remaining", [])
    if queued:
        progress(f"继续筛选上次保留的 {len(queued)} 个候选")

    # A new preference should affect this turn even with an existing queue.
    # Ordinary follow-ups use the queue before fetching the next remote page.
    added = [q for q in queries if q not in previous.get("terms", ())]
    lookup = added if queued and len(queued) >= limit else queries
    fetched = []
    attempted = []
    if lookup:
        skip = set(exclude) | set(previous.get("seen", ())) | {item["slug"] for item in queued}
        found, errors = discover(
            search, lookup, attempted, progress, label=label, exclude=skip, offsets=offsets,
            capacity=MAX_CANDIDATES - len(queued),
        )
        # An older queue may not have cursors yet, and several terms may
        # produce the same hits. Allow one bounded skip over a duplicate page.
        if not found and not errors and not queued and any(offsets.get(q) for q in attempted):
            found, errors = discover(
                search, attempted.copy(), None, progress, label="跳过已筛选的项目，继续查找",
                exclude=skip, offsets=offsets,
            )
        fetched = [_record(item) for item in found.values()]
        if len(fetched) > size:
            fetched = _ordered(fetched, request, attempted)
    items = fetched + queued if added else queued + fetched
    active = list(dict.fromkeys([*queries, *attempted]))[:MAX_TERMS]
    if searched is not None:
        searched.extend(active if queued or not attempted else attempted)
    page = {item["slug"]: item for item in items[:size]}
    if pool is not None:
        pool["remaining"] = items[size:]
        pool["terms"] = active
        pool["offsets"] = {term: offsets.get(term, 0) for term in active}
        pool["has_more"] = any(offset is not None for offset in pool["offsets"].values())
        pool["seen"] = list(dict.fromkeys([*pool["seen"], *page]))[-MAX_SEEN:]
    if len(items) > size:
        progress(f"从 {len(items)} 个候选中预筛出 {len(page)} 个，保留其余 {len(items) - size} 个")
    return page, errors


def defer_matches(pool, candidates, remaining):
    """Keep ranked backups that were never checked because this page was full."""
    if pool is not None:
        pool["remaining"].extend(candidates[slug] for slug, _ in remaining)
