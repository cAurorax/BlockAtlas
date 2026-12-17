"""Exchange a per-launch capability for the launching session on chat routes only."""
import os
import secrets
from pathlib import Path

from fastapi import HTTPException
from starlette.datastructures import Headers
from starlette.responses import JSONResponse

from .process import GAMES

JAR = Path(__file__).with_name("blockatlas-chat.jar")
ROOT = "/api/pack/game-chat"
ROUTES = {("GET", ROOT), ("POST", ROOT + "/send"), ("POST", ROOT + "/stop"), ("POST", ROOT + "/thread")}
LOOPBACK = {"127.0.0.1", "::1", "localhost"}


class Grant:
    def __init__(self, request):
        self.token = secrets.token_urlsafe(32)
        self.owner = request.app
        self.authorization = request.headers.get("authorization") or "Bearer " + request.cookies.get("atlas_session", "")
        # Use the bound socket, never a client-supplied Host header.
        server = request.scope.get("server")
        if not server or not server[1] or not request.client or request.client.host not in LOOPBACK:
            raise HTTPException(409, "请从本机启动游戏内助手。")
        host = "[::1]" if server[0] == "::1" else "127.0.0.1"
        if request.scope["scheme"] != "http":
            raise HTTPException(409, "游戏内助手需要从本机 HTTP 启动器启动。")
        self.origin = f"http://{host}:{server[1]}"

    def attach(self, command):
        if not JAR.is_file():
            raise HTTPException(409, "缺少游戏内助手组件，请重新构建或关闭游戏内助手。")
        if any(arg.startswith("-Dfabric.addMods=") for arg in command):
            raise HTTPException(409, "自定义 fabric.addMods 与游戏内助手冲突，请移除该参数或关闭助手。")
        # Keep the mod out of user-managed directories and exported packs.
        command.insert(1, "-Dfabric.addMods=" + str(JAR.resolve()))
        return {"BLOCKATLAS_CHAT_ORIGIN": self.origin, "BLOCKATLAS_CHAT_TOKEN": self.token}


def game_environment():
    return {k: v for k, v in os.environ.items()
            if not k.upper().startswith(("BLOCKATLAS_CHAT_", "ATLAS_VISION_", "DEEPSEEK_", "GEMINI_"))
            and not k.upper().endswith(("_API_KEY", "_API_TOKEN"))}


class GameChatAccess:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and (token := Headers(scope=scope).get("x-blockatlas-game")):
            game = GAMES.running()
            grant = game.chat_grant if game else None
            path = scope["path"]
            if (not grant or grant.owner is not scope["app"]
                    or not scope.get("client") or scope["client"][0] not in LOOPBACK
                    or (scope["method"], path) not in ROUTES
                    or not secrets.compare_digest(token.encode("latin1"), grant.token.encode())):
                response = JSONResponse({"detail": "游戏连接已失效，请从启动器重新启动游戏。"}, status_code=401)
                return await response(scope, receive, send)
            # The local gateway forwards raw_path. Always forward a canonical, allowed route.
            headers = [(k, v) for k, v in scope["headers"]
                       if k.lower() not in (b"x-blockatlas-game", b"cookie", b"authorization")]
            headers.append((b"authorization", grant.authorization.encode("latin1")))
            scope = dict(scope, headers=headers, raw_path=path.encode("ascii"))
        await self.app(scope, receive, send)
