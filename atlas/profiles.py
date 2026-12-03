"""Player profile metadata, avatar gallery presets, and custom avatar upload API."""
from __future__ import annotations

import io
import re
import secrets
import time
from pathlib import Path
from typing import Literal

from fastapi import Depends, HTTPException, UploadFile
from fastapi.responses import FileResponse
from PIL import Image, ImageOps, UnidentifiedImageError
from pydantic import BaseModel, Field

AVATAR_PRESETS = [
    {"id": "emerald", "name": "翡翠游侠", "tag": "探索 · 森林", "url": "/static/images/player-0.png"},
    {"id": "redstone", "name": "红石工程师", "tag": "科技 · 机关", "url": "/static/images/player-1.png"},
    {"id": "diamond", "name": "钻石骑士", "tag": "冒险 · 战斗", "url": "/static/images/player-2.png"},
    {"id": "amethyst", "name": "紫水晶学者", "tag": "魔法 · 附魔", "url": "/static/images/player-3.png"},
    {"id": "sky", "name": "云端建筑师", "tag": "建筑 · 美学", "url": "/static/images/player-4.png"},
    {"id": "ender", "name": "末地旅人", "tag": "深空 · 潜行", "url": "/static/images/player-5.png"},
]

PLAYSTYLES = ["生存探索", "红石科技", "建筑美学", "光影摄影", "养老休闲", "冒险战斗"]

_ALLOWED_AVATAR_RE = re.compile(
    r"^(/static/images/player-[0-5]\.png|/api/avatars/[A-Za-z0-9_-]+\.png)$"
)
_CUSTOM_FILENAME_RE = re.compile(r"^[A-Za-z0-9_-]+\.png$")
_MAX_AVATAR_BYTES = 5 * 1024 * 1024


class ProfileUpdate(BaseModel):
    nickname: str | None = Field(default=None, min_length=1, max_length=24)
    bio: str | None = Field(default=None, max_length=160)
    playstyle: str | None = Field(default=None, max_length=24)
    mc_id: str | None = Field(default=None, max_length=16)
    default_visibility: Literal["public", "friends", "private"] | None = None
    avatar: str | None = Field(default=None, max_length=120)


def default_avatar(uid: int) -> str:
    return f"/static/images/player-{abs(int(uid)) % 6}.png"


def _mask_sensitive(con, text: str) -> str:
    cleaned = text
    for (word,) in con.execute("SELECT word FROM sensitive_words ORDER BY length(word) DESC"):
        if word and word in cleaned:
            cleaned = cleaned.replace(word, "*" * len(word))
    return cleaned


def _row_to_profile(uid: int, user_row, prof_row) -> dict:
    avatar = (prof_row["avatar"] if prof_row else "") or default_avatar(uid)
    return {
        "id": int(uid),
        "username": user_row["username"],
        "nickname": user_row["nickname"],
        "role": user_row["role"],
        "avatar_url": avatar,
        "bio": prof_row["bio"] if prof_row else "",
        "playstyle": (prof_row["playstyle"] if prof_row else "") or "生存探索",
        "mc_id": prof_row["mc_id"] if prof_row else "",
        "default_visibility": (prof_row["default_visibility"] if prof_row else "") or "public",
        "presets": AVATAR_PRESETS,
        "playstyles": PLAYSTYLES,
    }


def install(app, db, current, uploads: Path):
    avatars_dir = uploads / "avatars"
    avatars_dir.mkdir(parents=True, exist_ok=True)

    with db.connect() as c:
        c.execute(
            """
            CREATE TABLE IF NOT EXISTS user_profiles (
                user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
                avatar TEXT NOT NULL DEFAULT '',
                bio TEXT NOT NULL DEFAULT '',
                playstyle TEXT NOT NULL DEFAULT '生存探索',
                mc_id TEXT NOT NULL DEFAULT '',
                default_visibility TEXT NOT NULL DEFAULT 'public',
                updated_at INTEGER NOT NULL DEFAULT 0
            )
            """
        )

    @app.get("/api/me/profile")
    def get_my_profile(u=Depends(current)):
        with db.connect() as c:
            prof = c.execute(
                "SELECT * FROM user_profiles WHERE user_id=?",
                (u["id"],),
            ).fetchone()
            return _row_to_profile(u["id"], u, prof)

    @app.put("/api/me/profile")
    def update_my_profile(body: ProfileUpdate, u=Depends(current)):
        with db.connect() as c:
            existing = c.execute(
                "SELECT * FROM user_profiles WHERE user_id=?",
                (u["id"],),
            ).fetchone()
            nickname = u["nickname"]
            if body.nickname is not None:
                candidate = _mask_sensitive(c, body.nickname.strip())
                if not candidate:
                    raise HTTPException(422, "昵称不能为空")
                nickname = candidate
                c.execute("UPDATE users SET nickname=? WHERE id=?", (nickname, u["id"]))

            avatar = (existing["avatar"] if existing else "") or default_avatar(u["id"])
            if body.avatar is not None:
                av = body.avatar.strip()
                if not _ALLOWED_AVATAR_RE.match(av):
                    raise HTTPException(422, "无效的头像地址")
                avatar = av

            bio = existing["bio"] if existing else ""
            if body.bio is not None:
                bio = _mask_sensitive(c, body.bio.strip())

            playstyle = (existing["playstyle"] if existing else "") or "生存探索"
            if body.playstyle is not None:
                ps = body.playstyle.strip()
                if ps:
                    playstyle = _mask_sensitive(c, ps)[:24]

            mc_id = existing["mc_id"] if existing else ""
            if body.mc_id is not None:
                clean_id = body.mc_id.strip()
                if clean_id and not re.match(r"^[A-Za-z0-9_]{1,16}$", clean_id):
                    raise HTTPException(422, "MC 游戏名仅支持 1-16 位字母、数字或下划线")
                mc_id = clean_id

            default_vis = (existing["default_visibility"] if existing else "") or "public"
            if body.default_visibility is not None:
                default_vis = body.default_visibility

            now_ts = int(time.time())
            c.execute(
                """
                INSERT INTO user_profiles(user_id, avatar, bio, playstyle, mc_id, default_visibility, updated_at)
                VALUES(?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(user_id) DO UPDATE SET
                    avatar=excluded.avatar,
                    bio=excluded.bio,
                    playstyle=excluded.playstyle,
                    mc_id=excluded.mc_id,
                    default_visibility=excluded.default_visibility,
                    updated_at=excluded.updated_at
                """,
                (u["id"], avatar, bio, playstyle, mc_id, default_vis, now_ts),
            )
            fresh_user = c.execute("SELECT * FROM users WHERE id=?", (u["id"],)).fetchone()
            fresh_prof = c.execute("SELECT * FROM user_profiles WHERE user_id=?", (u["id"],)).fetchone()
            return _row_to_profile(u["id"], fresh_user, fresh_prof)

    @app.post("/api/me/avatar")
    async def upload_my_avatar(file: UploadFile, u=Depends(current)):
        raw = await file.read(_MAX_AVATAR_BYTES + 1)
        if not raw or len(raw) > _MAX_AVATAR_BYTES:
            raise HTTPException(422, "头像文件请控制在 5 MB 以内")
        try:
            with Image.open(io.BytesIO(raw)) as im:
                im = ImageOps.exif_transpose(im).convert("RGBA")
                cropped = ImageOps.fit(im, (256, 256), method=Image.Resampling.LANCZOS)
                buf = io.BytesIO()
                cropped.save(buf, format="PNG", optimize=True)
                png_bytes = buf.getvalue()
        except (UnidentifiedImageError, OSError):
            raise HTTPException(422, "无法解析图片，请选择 PNG / JPG / WebP 头像")

        filename = f"u{u['id']}-{secrets.token_hex(6)}.png"
        target = avatars_dir / filename
        target.write_bytes(png_bytes)
        url = f"/api/avatars/{filename}"

        with db.connect() as c:
            prev = c.execute(
                "SELECT avatar FROM user_profiles WHERE user_id=?",
                (u["id"],),
            ).fetchone()
            if prev and prev["avatar"].startswith("/api/avatars/"):
                old_name = prev["avatar"].removeprefix("/api/avatars/")
                if _CUSTOM_FILENAME_RE.match(old_name):
                    old_path = avatars_dir / old_name
                    if old_path.exists():
                        old_path.unlink(missing_ok=True)
            c.execute(
                """
                INSERT INTO user_profiles(user_id, avatar, updated_at)
                VALUES(?, ?, ?)
                ON CONFLICT(user_id) DO UPDATE SET
                    avatar=excluded.avatar,
                    updated_at=excluded.updated_at
                """,
                (u["id"], url, int(time.time())),
            )
        return {"avatar_url": url}

    @app.get("/api/avatars/{filename}", include_in_schema=False)
    def serve_custom_avatar(filename: str):
        if not _CUSTOM_FILENAME_RE.match(filename):
            raise HTTPException(404)
        path = avatars_dir / filename
        if not path.is_file():
            raise HTTPException(404)
        return FileResponse(
            path,
            media_type="image/png",
            headers={"Cache-Control": "public, max-age=31536000, immutable"},
        )

    @app.get("/api/profiles/map")
    def get_profiles_map(u=Depends(current)):
        with db.connect() as c:
            rows = c.execute(
                """
                SELECT u.id, p.avatar, p.bio, p.playstyle, p.mc_id
                FROM users u
                LEFT JOIN user_profiles p ON p.user_id = u.id
                WHERE u.disabled = 0
                """
            ).fetchall()
            out = {}
            for r in rows:
                uid = int(r["id"])
                out[str(uid)] = {
                    "avatar_url": (r["avatar"] or "") or default_avatar(uid),
                    "bio": r["bio"] or "",
                    "playstyle": r["playstyle"] or "生存探索",
                    "mc_id": r["mc_id"] or "",
                }
            return out
