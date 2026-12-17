"""Cross-cutting HTTP contract. Keep the existing detail field for all clients."""
import logging
import sqlite3
import time
import uuid

from fastapi.responses import JSONResponse

API_VERSION = 1
logger = logging.getLogger("atlas.http")


def register_system(app, mode):
    app.title = "方块工坊 · " + {"cloud": "社区服务", "local": "本地服务", "standalone": "单机服务"}[mode]
    app.description = "Block Atlas HTTP API"
    app.state.mode = mode

    @app.get("/api/system/capabilities", tags=["system"])
    def capabilities():
        return {"api_version": API_VERSION, "mode": mode, "local_runtime": mode != "cloud",
                "community": "remote" if mode == "local" else "embedded"}

    @app.exception_handler(sqlite3.OperationalError)
    async def unavailable(request, exc):
        if getattr(exc, "sqlite_errorname", "") in {"SQLITE_BUSY", "SQLITE_LOCKED", "SQLITE_BUSY_SNAPSHOT"}:
            return JSONResponse({"detail": "数据正在更新，请稍后重试", "code": "storage_busy"},
                                status_code=503, headers={"Retry-After": "1"})
        logger.exception("Storage operation failed request=%s", request.state.request_id)
        return JSONResponse({"detail": "数据操作失败", "code": "storage_error"}, status_code=500)

    @app.middleware("http")
    async def trace(request, call_next):
        started = time.monotonic()
        request.state.request_id = uuid.uuid4().hex
        response = await call_next(request)
        response.headers.setdefault("X-Request-ID", request.state.request_id)
        response.headers["X-Atlas-API"] = str(API_VERSION)
        elapsed = (time.monotonic() - started) * 1000
        response.headers["Server-Timing"] = f"app;dur={elapsed:.1f}"
        if response.status_code >= 500 or elapsed > 2000:
            logger.warning("request=%s method=%s route=%s status=%s headers_ms=%.1f",
                           response.headers["X-Request-ID"], request.method,
                           getattr(request.scope.get("route"), "path", "-"), response.status_code, elapsed)
        return response
