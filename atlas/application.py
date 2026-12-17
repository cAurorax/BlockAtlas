"""Compose community and machine capabilities without opening a default database."""

from functools import partial
from pathlib import Path

from fastapi import FastAPI

from atlas.core.paths import ATLAS_ROOT as ROOT
from atlas.core.paths import FRONTEND
from atlas.core.paths import PROJECT_ROOT as BASE
from atlas.core.service_contract import register_system
from atlas.packs.drafts import allmods, draft, fail, merge_shared
from atlas.workbench.models import Action, Import, QuickAdd
from backend.core.contracts import CommunityFeatures
from backend.database.connection import Database

__all__ = ["BASE", "ROOT", "Action", "Import", "QuickAdd", "create_application", "fail", "install"]


def install(app: FastAPI, db: Database, current, admin, get_post, *, mode="standalone") -> None:
    """Install the community extensions. The device companion skips this entire group."""
    from atlas.admin import moderation
    from atlas.admin.operations import measured_user, register_operations
    from atlas.ai import settings as ai_settings
    from atlas.ai import vision
    from atlas.chat import routes as chat
    from atlas.core import storage as studio_storage
    from atlas.core import stories, ui_assets
    from atlas.packs import (
        conflicts,
        shaderpacks,
    )
    from atlas.packs import presets as pack_presets
    from atlas.packs import projects as pack_projects
    from atlas.packs import radar as pack_radar
    from atlas.packs.bundle_routes import register_bundle_routes
    from atlas.resources import shaders
    from atlas.resources.cache import ResourceCache
    from atlas.resources.cache_routes import register_cache_routes
    from atlas.resources.library_routes import register_library_routes
    from atlas.resources.providers import CatalogService, ModrinthProvider
    from atlas.social import feedback, notifications, postpacks, profiles
    from atlas.workbench.routes import register_workbench_routes

    app.state.mode = mode
    studio_storage.initialize(db, ROOT)
    app.state.resource_cache = ResourceCache(db.path.parent / "resource-cache.sqlite3")
    app.state.catalog_service = CatalogService(ModrinthProvider(app.state.resource_cache))
    app.state.shader_catalog = shaders.catalog
    measured = measured_user(current)

    # Social features extend the core's session and post hooks.
    feedback.install(app, db, current, admin, get_post)
    ai_settings.install(app, db, measured, admin)
    vision.install(app, db, measured)
    moderation.install(app, db, admin)
    postpacks.install(app, db, current, get_post)
    conflicts.install(app, db, current, allmods, draft)
    chat.install(app, db, current, allmods, draft, merge_shared)
    pack_presets.install(app, db, current, allmods, draft)
    pack_projects.install(app, db, current, draft, allmods, get_post)

    if mode == "standalone":
        from atlas.packs import health as pack_health

        pack_health.install(app, db, current, allmods, draft)

    pack_radar.install(app, db, current, allmods, draft)
    notifications.install(app, db, current)
    profiles.install(app, db, current, app.state.uploads)
    register_cache_routes(app, current)
    if mode == "cloud":
        from atlas.gateway.device import register_cloud_device

        register_cloud_device(app, db, current, draft)

    shaders.install(app, db, current)
    shaderpacks.install(app, db, current, draft, shaders.catalog)
    stories.install(app, db, current)
    register_library_routes(app, db, current)
    register_workbench_routes(app, db, measured)
    register_bundle_routes(app, db, current)
    ui_assets.install(app, FRONTEND)
    if mode == "standalone":
        register_local(app, db, measured, draft)
    register_operations(app, db, admin, current)


def register_local(app, db, current, read_draft):
    """Machine-only routes, with either a local draft reader or the authenticated gateway."""
    from atlas.coop import server as coop
    from atlas.launch.routes import install as install_launcher
    from atlas.worlds import routes as worlds

    worlds.install(app, db, current, read_draft)
    install_launcher(app, db, current, None, None, read_draft)
    coop.install(app, current)


def create_application(data_dir, *, mode="standalone", cloud_url=None):
    """Build a fresh application. The forwarding catch-all must be registered last."""
    if mode == "local":
        from atlas.gateway.local import create_local

        app = create_local(Path(data_dir), cloud_url, register_local)
    elif mode in ("cloud", "standalone"):
        from atlas.admin.reports import pending_comments
        from atlas.social import post_links, profiles
        from backend.main import create_app as community_app

        features = CommunityFeatures(
            cookie_name="atlas_session",
            media_query_overrides_cookie=True,
            session_fields=profiles.session_fields,
            save_attachment=post_links.link_save,
            read_attachments=post_links.link_read_batch,
            pending_comment_reports=pending_comments,
            pack_predicate="EXISTS(SELECT 1 FROM pack_versions v WHERE v.pid=p.id)",
        )
        app = community_app(data_dir, extension=partial(install, mode=mode), features=features)
    else:
        raise ValueError("ATLAS_MODE 应为 standalone、cloud 或 local")
    register_system(app, mode)
    if mode == "local":
        from atlas.gateway.local import register_forwarding

        register_forwarding(app)
    return app
