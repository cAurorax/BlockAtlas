"""Local library, online catalog and quick add."""

import json
from collections.abc import Callable

from fastapi import Depends, FastAPI, Query

from atlas.ai import settings as ai_settings
from atlas.packs.dependencies import plans
from atlas.packs.dependencies.engine import analyze
from atlas.packs.drafts import allmods, draft, fail
from atlas.packs.foundation import FABRIC_API
from atlas.packs.rules import prepare_selection
from atlas.packs.service import begin_edit, history_with, packed_draft, save_draft, with_diff
from atlas.workbench.models import Import, QuickAdd
from backend.database.connection import Database

from .mod_projects import project_page
from .providers import resolve_selection
from .releases import preview


def register_library_routes(app: FastAPI, db: Database, current: Callable) -> None:
    user_dependency = Depends(current)
    previews = app.state.dependency_previews = plans.install(app, db, current)

    @app.get("/api/library")
    def library(u=user_dependency):
        with db.connect() as c:
            return list(allmods(c).values())

    @app.get("/api/library/search")
    def library_search(
        q: str = Query(default="", max_length=120),
        category: str = Query(default="", max_length=40),
        limit: int = Query(default=12, ge=1, le=20),
        offset: int = Query(default=0, ge=0, le=100000),
        u=user_dependency,
    ):
        with db.connect() as c:
            return app.state.catalog_service.search_online(
                c, q, limit, category, offset
            )

    @app.get("/api/library/{slug}/project")
    def mod_project(slug: str, u=user_dependency):
        return project_page(app.state.catalog_service.provider, slug)

    @app.get("/api/library/{slug}/availability")
    def mod_availability(slug: str, u=user_dependency):
        return app.state.catalog_service.provider.release_summary(slug)

    @app.post("/api/library/preview")
    def peek(b: Import, u=user_dependency):
        with db.connect() as c:
            return preview(b.link, allmods(c), app.state.catalog_service.provider)

    @app.post("/api/library/import")
    def add(b: Import, u=user_dependency):
        with db.connect() as c:
            target, newly = app.state.catalog_service.ensure_cached(c, b.link)
        with db.connect() as c:
            app.state.catalog_service.save_entries(c, newly)
            return target

    @app.post("/api/library/quick-add")
    def quick_add(b: QuickAdd, u=user_dependency):
        return _quick_add(db, app.state.catalog_service, b, u, previews)


def _quick_add(db: Database, service, b: QuickAdd, u, previews=None) -> dict:
    with db.connect() as c:
        s = draft(c, u)
        cat = {**allmods(c), **s.get("pins", {})}
        before = json.dumps(s)
    provider = service.provider
    target, newly = resolve_selection(provider, b.slug.strip(), cat, s)
    if target["slug"] == FABRIC_API:
        fail("Fabric API 由游戏自动安装，无需加入草稿")
    previous = packed_draft(s)
    previous["pins"] = dict(previous.get("pins") or {})
    mods = s["mods"].copy()
    changes = []
    replacements = []
    for entry in newly:
        slug = entry["slug"]
        if slug in mods and cat[slug].get("id") != entry["id"]:
            previous["pins"][slug] = cat[slug]
            replacements.append(f"{entry['title']} · {cat[slug]['version']} → {entry['version']}")
            changes.append(f"更新 {entry['title']} 到 {entry['version']}")
        cat[slug] = entry
    if target["slug"] not in mods:
        mods.append(target["slug"])
        changes.append("加入 " + target["title"])
    added = prepare_selection(mods, cat)
    auto_deps = [cat[dep]["title"] for dep in added]
    changes.extend("补齐依赖 " + dep for dep in added)
    if changes:
        s["history"] = history_with(s, previous)
        s["pins"] = {**s.get("pins", {}), **{x["slug"]: x for x in newly}}
        s.update(mods=mods, last="；".join(changes))
    else:
        s["last"] = target["title"] + " 已在草稿中"
    report = analyze(cat, mods)
    if replacements and b.preview_changes:
        s["pins"] = {key: cat[key] for key in mods}
        offer = previews.offer(
            u["id"], before, s, newly, replacements, {"added": target["title"], "auto_deps": auto_deps}
        )
        return {**offer, "validation": report, "added": target["title"], "auto_deps": auto_deps}
    with db.connect() as c:
        begin_edit(c, u["id"], before)
        if newly:
            service.save_entries(c, newly)
        save_draft(c, u["id"], s)
        return with_diff(s) | {
            "validation": report,
            "online": ai_settings.player_config(db, "text", u["id"]).enabled,
            "added": target["title"],
            "auto_deps": auto_deps,
        }
