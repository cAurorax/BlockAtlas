"""Bounded, lazy backtracking over entire selections. No writes during search."""

from time import monotonic

from fastapi import HTTPException

from ..foundation import FABRIC_API
from .engine import analyze, errors


def solve(initial, candidates, *, locks=(), fixed=(), repair=False, auto=True, limit=6):
    locked = set(locks)
    immutable = locked | set(fixed) | {FABRIC_API, "minecraft", "java", "fabricloader"}
    seen = set()
    deadline = monotonic() + 30
    first = None
    exhausted = False
    attempts = 0
    pools = {}

    def options(key):
        nonlocal attempts, exhausted
        if key not in pools:
            pools[key] = ([], iter(candidates(key)))
        previous, stream = pools[key]
        yield from previous
        while len(previous) < 8:
            if attempts >= 36 or monotonic() > deadline:
                exhausted = True
                return
            attempts += 1
            try:
                option = next(stream)
            except StopIteration:
                return
            except HTTPException as exc:
                if exc.status_code != 422:
                    raise
                return
            previous.append(option)
            yield option

    def visit(selected, budget, trail):
        nonlocal first, exhausted
        signature = (budget, tuple(sorted((k, e.get("id")) for k, e in selected.items())))
        if signature in seen:
            return
        if len(seen) >= 256 or len(trail) > limit + 4:
            exhausted = True
            return
        seen.add(signature)
        problems = errors(analyze(selected, selected))
        if not problems:
            return selected
        # Resolve known project references before relying on Fabric IDs. A project
        # may expose a different runtime id or several aliases.
        referenced = [p for p in problems if p["target"] in selected[p["source"]].get("required", ())]
        row = next((i for i in problems if i["kind"] == "version"), (referenced or problems)[0])
        first = first or row
        if not auto:
            return
        keys = [row["target"]]
        if repair or row["source"] not in initial:
            keys.append(row["source"])
        if repair and row["kind"] == "version":
            keys.reverse()
        for key in dict.fromkeys(keys):
            if key in immutable or key in trail:
                continue
            cost = int(key in initial)
            if cost > budget or (key not in selected and len(selected) - len(initial) >= limit):
                continue
            for option in options(key):
                if option["slug"] != key or option["id"] == selected.get(key, {}).get("id"):
                    continue
                if selected.get(key, {}).get("fabric") and not option.get("fabric"):
                    # Losing evidence is not a repair of an established conflict.
                    continue
                branch = {**selected, key: option}
                result = visit(branch, budget - cost, trail | {key})
                if result is not None:
                    return result

    for max_changes in range(min(len(initial), 4) + 1):
        found = visit(initial, max_changes, set())
        if found is not None:
            return found
        if exhausted:
            break
    message = first["message"] if first else "未找到满足要求的组合"
    if first and locked.intersection((first["source"], first["target"])):
        message += "。相关组件已锁定，请先解锁。"
    if exhausted:
        message += "。已达到本次搜索上限，可指定版本重试。"
    raise HTTPException(422, message)
