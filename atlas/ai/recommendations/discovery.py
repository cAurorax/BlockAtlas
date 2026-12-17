"""Parallel keyword search, one broadening pass and ordered deduplication."""

from concurrent.futures import ThreadPoolExecutor, as_completed
from itertools import zip_longest

from fastapi import HTTPException

from atlas.ai import settings as ai_settings
from atlas.ai.conversations import turns as chat_turns

PAGE_SIZE = 12
MAX_CANDIDATES = 24
TRANSIENT = {502, 503, 504}


def reporter(trace, tool):
    def progress(label, items=()):
        step = {"label": label, "items": [str(x)[:120] for x in items], "tool": tool}
        if trace is not None:
            trace.append(step)
        emit = ai_settings.live_events.get()
        if emit:
            emit({"progress": step})

    return progress


def _merge(queries, results, offsets, exclude, capacity):
    """Advance only past consumed hits, including duplicates but not truncated tails."""
    candidates = {}
    consumed = dict.fromkeys(queries, 0)
    for row in zip_longest(*(hits for hits, _ in results)):
        for term, item in zip(queries, row):
            if item is None or len(candidates) >= capacity:
                continue
            consumed[term] += 1
            if item["slug"] not in exclude:
                candidates.setdefault(item["slug"], item)
    for term, (hits, error) in zip(queries, results):
        if error:
            continue
        if consumed[term] == len(hits) < PAGE_SIZE:
            offsets[term] = None
        else:
            offsets[term] = offsets.get(term, 0) + consumed[term]
    return candidates


def discover(search_projects, terms, searched, progress, *, label="正在 Modrinth 查找", exclude=(),
             offsets=None, capacity=MAX_CANDIDATES):
    offsets = {} if offsets is None else offsets
    queries = [term for term in dict.fromkeys(terms) if offsets.get(term, 0) is not None][:5]

    def search(term):
        try:
            offset = offsets.get(term, 0)
            if offset:
                return search_projects(term, limit=PAGE_SIZE, offset=offset), None
            return search_projects(term, limit=PAGE_SIZE), None
        except HTTPException as exc:
            if exc.status_code not in TRANSIENT:
                raise
            return [], exc

    with ThreadPoolExecutor(max_workers=3) as pool:

        def batch_search(terms, label):
            if not terms:
                return []
            chat_turns.check()
            progress(
                f"{label}「{terms[0]}」" + (f" 等 {len(terms)} 组关键词" if len(terms) > 1 else ""), terms
            )
            tasks = {pool.submit(search, term): term for term in terms}
            ordered = {}
            for task in as_completed(tasks):
                chat_turns.check()
                term = tasks[task]
                hits, error = ordered[term] = task.result()
                progress(
                    f"「{term}」搜索失败" if error else f"「{term}」找到 {len(hits)} 个候选",
                    [x["title"] for x in hits[:5]],
                )
            return [ordered[term] for term in terms]

        results = batch_search(queries, label)
        # Compound queries can be too narrow for Modrinth. Broaden once before ranking.
        fresh = {m["slug"] for hits, _ in results for m in hits if m["slug"] not in exclude}
        if len(fresh) < 6 and any(not err for _, err in results):
            broader = list(
                dict.fromkeys(
                    term
                    for q in queries
                    for term in q.split()
                    if len(term) >= 4 and term not in queries and term not in ("mods", "shader", "shaders")
                    and offsets.get(term, 0) is not None
                )
            )[:2]
            results.extend(batch_search(broader, "候选不足，扩大搜索范围至"))
            queries.extend(broader)
    if searched is not None:
        searched.extend(queries)
    candidates = _merge(queries, results, offsets, exclude, capacity)
    return candidates, [err for _, err in results if err]
