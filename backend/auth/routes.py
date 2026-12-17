"""Session authentication, account registration and password changes."""

import secrets
import threading
import time
from collections import defaultdict, deque

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse

from backend.core.contracts import CommunityFeatures
from backend.core.models import Credentials, PasswordChange, Registration, public_user
from backend.core.policy import filter_text
from backend.database.connection import Database

from .security import expires, hash_password, now, token_hash, verify_password


def register_auth_routes(app: FastAPI, db: Database, features: CommunityFeatures):
    cookie_name = features.cookie_name
    attempts = defaultdict(deque)
    login_lock = threading.Lock()

    def current_user(request: Request):
        auth = request.headers.get("Authorization", "")
        token = auth[7:] if auth.startswith("Bearer ") else request.cookies.get(cookie_name, "")
        # Native media components cannot attach headers; the revocable session token is accepted for media only.
        if (
            not auth
            and (not token or features.media_query_overrides_cookie)
            and request.url.path.startswith("/api/media/")
        ):
            token = request.query_params.get("token") or token
        with db.connect() as con:
            user = con.execute(
                "SELECT u.* FROM users u JOIN sessions s ON s.user_id=u.id WHERE s.token_hash=? AND s.expires_at>?",
                (token_hash(token), now()),
            ).fetchone()
            if not user or user["disabled"]:
                raise HTTPException(401, "请先登录，或账号已被停用")
            # Device polling and lazy thumbnails reuse the same session. At most
            # one presence write per UTC minute, without caching authorization.
            stamp = now()
            if user["last_active"][:16] != stamp[:16]:
                con.execute(
                    "UPDATE users SET last_active=? WHERE id=? AND last_active=?",
                    (stamp, user["id"], user["last_active"]),
                )
            return dict(user)

    user_dependency = Depends(current_user)

    def admin(user=user_dependency):
        if user["role"] != "admin":
            raise HTTPException(403, "需要管理员权限")
        return user

    @app.post("/api/auth/register", status_code=201)
    def register(body: Registration):
        with db.connect() as con:
            if con.execute("SELECT 1 FROM users WHERE username=?", (body.username,)).fetchone():
                raise HTTPException(409, "用户名已存在")
            uid = con.execute(
                "INSERT INTO users(username,nickname,password,created_at,last_active) VALUES(?,?,?,?,?)",
                (
                    body.username,
                    filter_text(con, body.nickname),
                    hash_password(body.password),
                    now(),
                    now(),
                ),
            ).lastrowid
            return public_user(con.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone())

    def session_user(con, user):
        result = public_user(user)
        if features.session_fields:
            result.update(features.session_fields(con, user["id"]))
        return result

    @app.post("/api/auth/login")
    def login(body: Credentials, request: Request):
        key = request.client.host if request.client else "local"
        with login_lock:
            queue = attempts[key]
            while queue and queue[0] < time.monotonic() - 60:
                queue.popleft()
            if len(queue) >= 20:
                raise HTTPException(429, "尝试过于频繁，请一分钟后重试")
            queue.append(time.monotonic())
        with db.connect() as con:
            user = con.execute("SELECT * FROM users WHERE username=?", (body.username,)).fetchone()
            if not user or not verify_password(body.password, user["password"]) or user["disabled"]:
                raise HTTPException(401, "用户名、密码错误或账号已停用")
            token = secrets.token_urlsafe(32)
            con.execute("DELETE FROM sessions WHERE expires_at<=?", (now(),))
            con.execute(
                "INSERT INTO sessions VALUES(?,?,?)",
                (token_hash(token), user["id"], expires()),
            )
            con.execute("UPDATE users SET last_active=? WHERE id=?", (now(), user["id"]))
            response = JSONResponse({"token": token, "user": session_user(con, user)})
            response.set_cookie(
                cookie_name,
                token,
                httponly=True,
                samesite="strict",
                secure=request.url.scheme == "https",
                max_age=604800,
            )
            return response

    @app.get("/api/auth/me")
    def me(user=user_dependency):
        with db.connect() as con:
            return session_user(con, user)

    @app.post("/api/auth/logout")
    def logout(request: Request, user=user_dependency):
        token = request.headers.get("Authorization", "").removeprefix("Bearer ") or request.cookies.get(
            cookie_name, ""
        )
        with db.connect() as con:
            con.execute("DELETE FROM sessions WHERE token_hash=?", (token_hash(token),))
        response = JSONResponse({"ok": True})
        response.delete_cookie(cookie_name)
        return response

    @app.put("/api/auth/password")
    def change_password(body: PasswordChange, user=user_dependency):
        if not verify_password(body.old_password, user["password"]):
            raise HTTPException(400, "原密码错误")
        with db.connect() as con:
            con.execute(
                "UPDATE users SET password=? WHERE id=?",
                (hash_password(body.new_password), user["id"]),
            )
            con.execute("DELETE FROM sessions WHERE user_id=?", (user["id"],))
        return {"ok": True, "message": "密码已更新，请重新登录"}

    return current_user, admin
