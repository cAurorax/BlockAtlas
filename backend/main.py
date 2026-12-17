"""Community composition root. Importing this module creates no app, storage or routes."""

import os
import sqlite3
from functools import partial
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from backend.admin.routes import register_admin_routes
from backend.auth.routes import register_auth_routes
from backend.core.contracts import CommunityFeatures
from backend.core.policy import audit, filter_text, get_post
from backend.database.connection import Database
from backend.friends.routes import register_friend_routes
from backend.media.routes import register_media_routes, remove_files
from backend.posts.discussion_routes import register_discussion_routes
from backend.posts.routes import register_post_routes

ROOT = Path(__file__).resolve().parent.parent


def create_app(
    data_dir=None, extension=None, *, features: CommunityFeatures = CommunityFeatures()
) -> FastAPI:
    data = Path(data_dir or os.getenv("SHIGUANG_DATA_DIR", ROOT / "data"))
    uploads = data / "uploads"
    uploads.mkdir(parents=True, exist_ok=True)
    db = Database(data / "shiguang.db")
    db.initialize()
    app = FastAPI(title="方块工坊 · 社区 API", version="1.0.0")
    app.state.db = db
    app.state.uploads = uploads

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "same-origin"
        if request.url.path.startswith("/api"):
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.exception_handler(sqlite3.IntegrityError)
    async def conflict(request, exc):
        return JSONResponse(status_code=409, content={"detail": "数据冲突，请刷新后重试"})

    @app.get("/api/health")
    def health():
        return {"status": "ok", "version": "1.0.0"}

    cleanup = partial(remove_files, uploads)
    current_user, admin = register_auth_routes(app, db, features)
    register_media_routes(app, db, current_user, uploads)
    register_post_routes(app, db, current_user, features, cleanup)
    register_discussion_routes(app, db, current_user, get_post, filter_text, features)
    register_friend_routes(app, db, current_user)
    register_admin_routes(app, db, admin, get_post, audit, cleanup)
    if extension:
        extension(app, db, current_user, admin, get_post)
    return app
