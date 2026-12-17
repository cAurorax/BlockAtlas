"""Loopback-only companion. Local routes own the OS. The community owns accounts and drafts."""
from __future__ import annotations

import hashlib
import json
import secrets
from pathlib import Path
from urllib.parse import urlsplit

import httpx2 as http
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, StreamingResponse
from starlette.concurrency import run_in_threadpool
from starlette.middleware.trustedhost import TrustedHostMiddleware

from atlas.core import ui_assets
from atlas.core.paths import FRONTEND
from atlas.launch import memory, settings
from atlas.resources.cache import ResourceCache
from atlas.resources.cache_routes import register_cache_routes
from backend.database.connection import Database
from backend.database.migrations import enable_wal, schema

LOOPBACK = {"localhost", "127.0.0.1", "::1"}
# Only these request headers can cross the local/community boundary.
HEADERS = {"accept", "content-type", "range", "if-range", "if-none-match", "if-modified-since"}
RESPONSE_HEADERS = {"content-type", "content-length", "content-disposition", "content-range",
                    "accept-ranges", "etag", "last-modified", "cache-control", "retry-after", "x-request-id"}


def community_origin(url):
    parts = urlsplit(url or "")
    if (not parts.hostname or parts.username is not None or parts.password is not None
            or parts.path not in ("", "/") or parts.query or parts.fragment
            or not (parts.scheme == "https" or (parts.scheme == "http" and parts.hostname in LOOPBACK))):
        raise ValueError("请设置 ATLAS_CLOUD_URL 为社区 HTTPS 地址，本机调试可用 http://127.0.0.1:端口")
    return f"{parts.scheme}://{parts.netloc}"


def credentials(request):
    auth = request.headers.get("authorization")
    if auth:
        return {"Authorization": auth}
    token = request.cookies.get("atlas_session")
    return {"Authorization": "Bearer " + token} if token else {}


class DeviceUser(dict):
    """The credential is request-scoped and never part of the serializable player record."""
    def __init__(self, profile, auth):
        super().__init__(id=profile["id"], username=profile["username"], role=profile["role"])
        self.auth = auth


class CommunityClient:
    def __init__(self, origin, db):
        self.origin = origin
        self.db = db

    def call(self, path, auth, **kwargs):
        if not auth:
            raise HTTPException(401, "请先登录")
        try:
            response = http.request("POST" if kwargs else "GET", self.origin + path,
                                    headers=auth, timeout=30 if kwargs else 8, trust_env=False, **kwargs)
            if not response.is_success:
                if response.status_code in (401, 403):
                    raise HTTPException(response.status_code, "登录已失效，请重新登录")
                if 400 <= response.status_code < 500:
                    raise HTTPException(response.status_code, response.json().get("detail", "请求未完成"))
                raise HTTPException(502, "社区服务暂时不可用")
            return response.json()
        except (http.HTTPError, ValueError) as exc:
            raise HTTPException(503, "社区服务连接失败，请稍后重试") from exc

    def current(self, request: Request):
        auth = credentials(request)
        user = DeviceUser(self.call("/api/auth/me", auth), auth)
        with self.db.connect() as c:
            row = c.execute("SELECT username FROM users WHERE id=?", (user["id"],)).fetchone()
            if not row or row[0] != user["username"]:
                c.execute("""INSERT INTO users(id,username) VALUES (?,?)
                             ON CONFLICT(id) DO UPDATE SET username=excluded.username""",
                          (user["id"], user["username"]))
        return user

    def draft(self, connection, user):
        # Re-read on final publication too. A network failure must never be interpreted as an empty draft.
        pack = self.call("/api/device/pack", user.auth)
        for group in ("pins", "shader_pins"):
            for entry in pack[group].values():
                entry.pop("local_path", None)
                entry.pop("file_path", None)
        return pack

    def publish(self, path, user):
        if path.stat().st_size > 50 << 20:
            raise HTTPException(413, "图片不能超过 50 MB")
        with path.open("rb") as stream:
            return self.call("/api/media", user.auth, files={"file": ("screenshot" + path.suffix, stream)})

    def prepare_turn(self, request, body):
        # Never send attachment tokens, paths, the JVM command or arbitrary -D properties.
        context = body.get("context")
        if not isinstance(context, dict):
            return
        context.pop("device", None)
        ref = context.get("reference") or {}
        log = isinstance(ref, dict) and ref.get("kind") == "log"
        page = context.get("page")
        if not log and not (isinstance(page, dict) and page.get("name") == "launch"):
            return
        user = self.current(request)
        uid = user["id"]
        device = {"uid": uid}
        if log:
            token = ref.get("token")
            if not isinstance(token, str):
                raise HTTPException(422, "请选择有效的日志")
            info, evidence = request.app.state.log_attachments.read(uid, token)
            device["log"] = {"lines": info["lines"], "sha256": info["sha256"], "evidence": evidence}
            ref["token"] = secrets.token_hex(24)
        else:
            with self.db.connect() as c:
                config = settings.load_settings(c, uid)
            args = settings.parse_jvm_args(config["jvm_args"])
            device.update(memory_mb=config["memory_mb"], memory_mode=config["memory_mode"],
                          jvm=[arg for arg in args if settings.is_assistant_jvm_arg(arg)])
        context["device"] = device


def create_local(data: Path, cloud_url, register_local):
    origin = community_origin(cloud_url)
    # Account IDs belong to one community. Never reuse local settings across origins.
    root = data / hashlib.sha256(origin.encode()).hexdigest()[:16]
    root.mkdir(parents=True, exist_ok=True)
    db = Database(root / "device.sqlite3")
    with db.connect() as c:
        enable_wal(c)
        schema(c, "device", 1, """
            CREATE TABLE users(id INTEGER PRIMARY KEY, username TEXT NOT NULL);
            CREATE TABLE resources(slug TEXT PRIMARY KEY, data TEXT NOT NULL);
        """)
    app = FastAPI()
    app.state.mode = "local"
    app.state.db = db
    app.state.uploads = root / "uploads"
    app.state.resource_cache = ResourceCache(root / "resource-cache.sqlite3")
    community = CommunityClient(origin, db)
    app.state.publish_screenshot = community.publish
    app.state.community = community
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1"])

    @app.middleware("http")
    async def loopback(request, call_next):
        if str(request.base_url).rstrip("/") == origin:
            return JSONResponse({"detail": "社区地址不能指向本地服务自身"}, status_code=503)
        if not request.client or request.client.host not in LOOPBACK:
            return JSONResponse({"detail": "请从本机访问"}, status_code=403)
        if request.headers.get("sec-fetch-site") == "cross-site" and request.url.path.startswith("/api/"):
            return JSONResponse({"detail": "仅允许本机页面请求"}, status_code=403)
        response = await call_next(request)
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    register_local(app, db, community.current, community.draft)
    register_cache_routes(app, community.current)
    ui_assets.install(app, FRONTEND)
    return app

def register_forwarding(app):
    """Resolve local endpoints first. The destination is configuration, never a browser argument."""
    community = app.state.community

    async def forward(request: Request):
        path = request.url.path
        if path.split("/")[2] in {"launch", "worlds", "coop", "resource-cache"}:
            raise HTTPException(404, "本地功能不存在")
        headers = {k: v for k, v in request.headers.items() if k.lower() in HEADERS}
        headers.update(credentials(request))
        headers["accept-encoding"] = "identity"
        target = community.origin + request.scope["raw_path"].decode("ascii")
        if request.url.query:
            target += "?" + request.url.query
        content = None
        wait = 100
        if request.method not in ("GET", "HEAD"):
            if path in ("/api/pack/chat-stream", "/api/pack/action"):
                try:
                    body = await request.json()
                except ValueError as exc:
                    raise HTTPException(422, "请求格式无效") from exc
                if not isinstance(body, dict):
                    raise HTTPException(422, "请求格式无效")
                await run_in_threadpool(community.prepare_turn, request, body)
                # The synchronous endpoint cannot send heartbeats during ranking.
                if path == "/api/pack/action" and body.get("op") in ("chat", "recommend"):
                    wait = 480
                content = json.dumps(body, ensure_ascii=False).encode()
                headers["content-type"] = "application/json"
            else:
                content = request.stream()

        # One client per request: a Set-Cookie response must never carry to another player.
        client = http.AsyncClient(timeout=http.Timeout(wait, connect=5), trust_env=False)
        try:
            upstream = await client.send(client.build_request(request.method, target, headers=headers,
                                                              content=content), stream=True)
        except http.HTTPError as exc:
            await client.aclose()
            raise HTTPException(503, "暂时无法连接社区服务") from exc
        except BaseException:
            await client.aclose()
            raise

        async def chunks():
            try:
                async for chunk in upstream.aiter_raw():
                    yield chunk
            finally:
                await upstream.aclose()
                await client.aclose()

        if path == "/api/pack/radar" and upstream.is_success:
            try:
                await upstream.aread()
                radar = upstream.json()
                radar["stats"]["recommended_mb"] = memory.recommend_memory(radar["mod_count"])["suggested_mb"]
                return JSONResponse(radar)
            finally:
                await upstream.aclose()
                await client.aclose()
        result = StreamingResponse(chunks(), status_code=upstream.status_code,
                                   headers={k: v for k, v in upstream.headers.items() if k in RESPONSE_HEADERS})
        for cookie in upstream.headers.get_list("set-cookie"):
            if cookie.startswith("atlas_session="):
                result.headers.append("set-cookie", cookie)
        return result

    app.add_api_route("/api/{path:path}", forward, methods=["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD"],
                      include_in_schema=False)
    app.add_api_route("/download/{code}", forward, methods=["GET"], include_in_schema=False)
