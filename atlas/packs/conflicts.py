"""Conflict and dependency graph over the local mod catalog.

Shows the workbench and resource preview which mods declare incompatibility with each
other, which clusters they form, and whether the current draft already contains a
conflicting pair (or a mod that would conflict if added).
"""
from fastapi import Depends, HTTPException, Query

from atlas.resources.providers import resolve_selection

from .dependencies.engine import analyze, errors, project
from .foundation import FABRIC_API
from .rules import complete_dependencies
from .service import begin_edit, history_with, save_draft


def build(catalog: dict, draft: list) -> dict:
    catalog = project(catalog)
    slugs = sorted(catalog)
    conflict_edges, seen = [], set()
    for slug in slugs:
        for other in catalog[slug].get("conflicts") or []:
            if other == slug or other not in catalog:
                continue
            key = tuple(sorted((slug, other)))
            if key in seen:
                continue
            seen.add(key)
            conflict_edges.append(
                {
                    "a": key[0],
                    "b": key[1],
                    "a_title": catalog[key[0]]["title"],
                    "b_title": catalog[key[1]]["title"],
                    "declared_by": slug,
                }
            )
    dep_edges = [
        {"a": slug, "b": dep}
        for slug in slugs
        for dep in (catalog[slug].get("required") or [])
        if dep in catalog and dep != slug
    ]

    # Connected components over conflict edges tell us which groups are "either-or".
    parent = {s: s for s in slugs}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for edge in conflict_edges:
        ra, rb = find(edge["a"]), find(edge["b"])
        if ra != rb:
            parent[rb] = ra
    groups = {}
    for slug in slugs:
        groups.setdefault(find(slug), []).append(slug)
    clusters = [
        {"slugs": sorted(v), "titles": [catalog[s]["title"] for s in sorted(v)]}
        for v in groups.values()
        if len(v) > 1
    ]
    clusters.sort(key=lambda c: len(c["slugs"]), reverse=True)

    in_draft = set(draft or [])
    draft_conflicts = [e for e in conflict_edges if e["a"] in in_draft and e["b"] in in_draft]
    risks = []
    for edge in conflict_edges:
        for mine, other in ((edge["a"], edge["b"]), (edge["b"], edge["a"])):
            if mine in in_draft and other not in in_draft:
                risks.append(
                    {
                        "slug": other,
                        "title": catalog[other]["title"],
                        "with": mine,
                        "with_title": catalog[mine]["title"],
                    }
                )

    nodes = []
    for slug in slugs:
        mine = [c for c in (catalog[slug].get("conflicts") or []) if c in catalog]
        reverse = [e["a"] if e["b"] == slug else e["b"] for e in conflict_edges if slug in (e["a"], e["b"])]
        effective = list(dict.fromkeys(mine + [s for s in reverse if s not in mine]))
        nodes.append(
            {
                "slug": slug,
                "title": catalog[slug]["title"],
                "icon": catalog[slug].get("icon") or "",
                "version": catalog[slug].get("version") or "",
                "source": catalog[slug].get("source") or "",
                "in_draft": slug in in_draft,
                "missing": bool(catalog[slug].get("missing")),
                "required": [d for d in (catalog[slug].get("required") or []) if d in catalog],
                "conflicts": effective,
                "conflicts_detail": [
                    {
                        "slug": other,
                        "title": catalog[other]["title"],
                        "declared_by_me": other in mine,
                    }
                    for other in effective
                ],
            }
        )
    return {
        "nodes": nodes,
        "edges": conflict_edges,
        "deps": dep_edges,
        "clusters": clusters,
        "draft_conflicts": draft_conflicts,
        "risks": risks,
        "summary": {
            "mods": len(slugs),
            "conflicts": len(conflict_edges),
            "clusters": len(clusters),
            "draft_conflicts": len(draft_conflicts),
            "risks": len(risks),
        },
    }


def draft_catalog(catalog: dict, draft: dict) -> dict:
    """Match the workbench's pinned versions, including mods no longer in the cache."""
    effective = {**catalog, **(draft.get("pins") or {})}
    for slug in draft["mods"]:
        if slug not in effective:
            effective[slug] = {"title": slug, "missing": True}
    return effective


def dependencies(catalog: dict, draft: dict) -> dict:
    """Compact, version-pinned subgraph. Keep missing targets even outside the cache."""
    effective = draft_catalog(catalog, draft)
    mods = [key for key in draft["mods"] if key != "fabric-api"]
    chosen = {key: effective[key] for key in mods}
    graph = build(chosen, mods)
    report = analyze(chosen, mods)
    missing = [(i["source"], i["target"]) for i in errors(report) if i["kind"] == "missing"]
    locked = set(draft["locks"])
    result = {
        "mods": [
            {
                "slug": key,
                "title": item["title"][:120],
                "version": (item.get("version") or "")[:80],
                "locked": key in locked,
                "unknown": bool(item.get("missing")),
            }
            for key, item in chosen.items()
        ],
        "requires": [(edge["a"], edge["b"]) for edge in graph["deps"]],
        "missing": missing,
        "issues": report["issues"],
        "pending": report["pending"],
        "conflicts": [(edge["a"], edge["b"]) for edge in graph["draft_conflicts"]],
    }
    # A player's catalog can be much larger than one model context window.
    limit = 200
    return {
        "count": len(mods),
        "truncated": [k for k, v in result.items() if len(v) > limit],
        **{k: v[:limit] for k, v in result.items()},
    }


def resource_focus(provider, catalog: dict, draft: dict, slug: str) -> dict:
    """Extend this request's graph only. Keep the actual draft and its pins intact."""
    selected = set(draft["mods"])
    warning = ""
    if slug not in selected:
        try:
            # Compare against pinned versions even when adding would require an upgrade.
            target, entries = resolve_selection(provider, slug, catalog, {**draft, "locks": []})
            slug = target["slug"]
            for entry in entries:
                if entry["slug"] not in selected:
                    catalog[entry["slug"]] = entry
        except HTTPException as exc:
            warning = str(exc.detail)

    members = []
    seen = set()
    resolved = project(catalog)
    mismatches = [
        {"a": row["source"], "b": row["target"]}
        for row in errors(analyze(catalog, catalog))
        if row["kind"] == "version"
    ]
    pending = [slug]
    while pending:
        key = pending.pop()
        if key in seen or key == FABRIC_API:
            continue
        seen.add(key)
        members.append(key)
        catalog.setdefault(key, {"title": key, "missing": True})
        for dep in resolved.get(key, {}).get("required") or []:
            if dep == FABRIC_API:
                continue
            pending.append(dep)
    return {
        "slug": slug,
        "members": members,
        "mismatches": [m for m in mismatches if m["a"] in seen or m["b"] in seen],
        "warning": warning,
    }


def install(app, db, current, all_mods, draft_of):
    @app.get("/api/conflicts")
    def conflicts(user=Depends(current), focus: str | None = Query(None, pattern=r"^[A-Za-z0-9_-]{1,80}$")):
        with db.connect() as con:
            draft = draft_of(con, user)
            # Hide the shared runtime only in the graph. Keep the actual pack intact.
            catalog = draft_catalog(all_mods(con), draft)
        # Resolve remote metadata after releasing the database connection.
        known = set(catalog)
        comparison = None
        if focus and focus != FABRIC_API:
            comparison = resource_focus(app.state.catalog_service.provider, catalog, draft, focus)
        catalog.pop(FABRIC_API, None)
        graph = build(catalog, draft["mods"])
        graph["draft_mods"] = draft["mods"]
        graph["validation"] = analyze(catalog, draft["mods"])
        graph["locks"] = draft["locks"]
        if comparison:
            graph["focus"] = comparison
            for node in graph["nodes"]:
                node["preview_only"] = node["slug"] not in known
        return graph

    @app.post("/api/conflicts/force")
    def force_add(body: dict, user=Depends(current)):
        """Add a mod even though it conflicts, so the graph can show and repair it.

        The normal add path refuses conflicts; this is the explicit override a player
        reaches for when they want to see the damage before deciding.
        """
        slug = str(body.get("slug", ""))
        with db.connect() as con:
            begin_edit(con, user["id"])
            draft = draft_of(con, user)
            catalog = draft_catalog(all_mods(con), draft)
            # A just-removed component may exist only in the previous snapshot.
            # Recover its pin without keeping orphan items in the live pack.
            recovered = {}
            if slug not in catalog:
                for snapshot in reversed(draft["history"]):
                    pin = snapshot.get("pins", {}).get(slug)
                    if pin:
                        catalog[slug] = recovered[slug] = pin
                        break
                else:
                    raise HTTPException(422, "未知的资源")
            if slug in draft["mods"]:
                raise HTTPException(422, catalog[slug]["title"] + " 已在草稿中")
            mods = list(draft["mods"]) + [slug]
            complete_dependencies(mods, catalog, allow_missing=True)
            draft["history"] = history_with(draft)
            draft.update(mods=mods, pins={**draft["pins"], **recovered}, last="强制加入 " + catalog[slug]["title"] + "（已声明冲突）")
            save_draft(con, user["id"], draft)
            return {"mods": mods, "last": draft["last"], "validation":analyze(catalog,mods)}

    @app.post("/api/conflicts/resolve")
    def resolve(body: dict, user=Depends(current)):
        """Drop one side of a declared conflict from the draft (used by 一键修复)."""
        from backend.auth.security import now as stamp

        keep, drop = str(body.get("keep", "")), str(body.get("drop", ""))
        with db.connect() as con:
            begin_edit(con, user["id"])
            draft = draft_of(con, user)
            catalog = draft_catalog(all_mods(con), draft)
            if keep not in catalog or drop not in catalog:
                raise HTTPException(409, "当前草稿已变化，请刷新冲突图")
            active = project({k:catalog[k] for k in draft["mods"] if k in catalog})
            if drop not in active.get(keep,{}).get("conflicts",[]) and keep not in active.get(drop,{}).get("conflicts",[]):
                raise HTTPException(422, catalog[keep]["title"] + " 与 " + catalog[drop]["title"] + " 没有声明冲突")
            if keep not in draft["mods"] or drop not in draft["mods"]:
                raise HTTPException(409, "当前草稿已变化，请刷新冲突图")
            if drop in draft["locks"]:
                raise HTTPException(422, "组件已锁定，请先解锁再移除")
            for slug in draft["mods"]:
                if slug != drop and drop in active[slug]["required"]:
                    raise HTTPException(422, catalog[slug]["title"] + " 仍需要 " + catalog[drop]["title"])
            mods = [s for s in draft["mods"] if s != drop]
            draft["history"] = history_with(draft)
            draft.update(mods=mods, pins={k: v for k, v in draft["pins"].items() if k in mods},
                         last="按冲突建议移除 " + catalog[drop]["title"], stamp=stamp())
            save_draft(con, user["id"], draft)
            return {"mods": mods, "last": draft["last"], "validation":analyze(catalog,mods)}
