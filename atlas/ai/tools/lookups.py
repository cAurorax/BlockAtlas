"""Execute independent network reads concurrently. Only the owner updates UI and evidence."""

import json
from concurrent.futures import ThreadPoolExecutor

from fastapi import HTTPException

from atlas.ai.conversations import turns
from atlas.ai.limits import MAX_DISTINCT_READS
from atlas.ai.recommendations.queries import search_term


def _searches(session, queries):
    if len(queries) < 2:
        return {}
    # Workers use the catalog client only. Keep selection, session and events on this thread.
    with ThreadPoolExecutor(max_workers=3) as pool:
        tasks = {}
        for query in queries:
            turns.check()
            term = session.provider.normalize_query(query)
            session.progress(f"正在 Modrinth 查找「{term}」", tool="search_web")
            tasks[query] = (term, pool.submit(session.provider.search, query, limit=6))
        return tasks


def resolve_reads(session, reads):
    pending = {}
    keys = []
    for call, args in reads:
        name = call["function"]["name"]
        if name == "search_web":
            args = {"query": search_term(args["query"])}
        key = (name, json.dumps(args, sort_keys=True))
        keys.append(key)
        if key not in session.results:
            pending[key] = args
    if len(session.results) + len(pending) > MAX_DISTINCT_READS:
        raise HTTPException(422, "本轮查询过多，请缩小范围后再试。")
    jobs = _searches(session, [a["query"] for (name, _), a in pending.items() if name == "search_web"])
    # Projects looked up in this batch become available even if read_project came first.
    for key in sorted(pending, key=lambda item: item[0] == "read_project"):
        turns.check()
        name, args = key[0], pending[key]
        try:
            if name == "search_web" and jobs:
                term, task = jobs[args["query"]]
                session.results[key] = session.search_results(term, task.result()[:6])
            else:
                session.results[key] = session.read(name, args)
        except HTTPException as exc:
            if name not in ("read_project", "search_web") or exc.status_code not in (404, 429, 502, 503, 504):
                raise
            session.progress("未取得 Modrinth 资料")
            session.results[key] = {"error": "Modrinth 项目资料暂不可用，请勿推测项目内容。"}
    return [(call, session.results[key]) for (call, _), key in zip(reads, keys)]
