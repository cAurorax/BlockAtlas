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

from backend.core.policy import filter_text

AVATAR_PRESETS = [
    {"id": "bee", "name": "蜜蜂", "tag": "繁花森林", "url": "/static/images/player-0.png"},
    {"id": "villager", "name": "村民", "tag": "村庄", "url": "/static/images/player-1.png"},
    {"id": "pig", "name": "猪", "tag": "平原", "url": "/static/images/player-2.png"},
    {"id": "panda", "name": "熊猫", "tag": "竹林", "url": "/static/images/player-3.png"},
    {"id": "cow", "name": "牛", "tag": "草甸", "url": "/static/images/player-4.png"},
    {"id": "fox", "name": "狐狸", "tag": "针叶林", "url": "/static/images/player-5.png"},
    {"id": "sheep", "name": "绵羊", "tag": "平原", "url": "/static/images/player-6.png"},
    {"id": "chicken", "name": "鸡", "tag": "森林", "url": "/static/images/player-7.png"},
    {"id": "wolf", "name": "狼", "tag": "针叶林", "url": "/static/images/player-8.png"},
    {"id": "cat", "name": "三花猫", "tag": "村庄", "url": "/static/images/player-9.png"},
    {"id": "polar_bear", "name": "北极熊", "tag": "冰原", "url": "/static/images/player-10.png"},
    {"id": "rabbit", "name": "兔子", "tag": "草甸", "url": "/static/images/player-11.png"},
    {"id": "axolotl", "name": "美西螈", "tag": "繁茂洞穴", "url": "/static/images/player-12.png"},
    {"id": "frog", "name": "青蛙", "tag": "沼泽", "url": "/static/images/player-13.png"},
    {"id": "turtle", "name": "海龟", "tag": "沙滩", "url": "/static/images/player-14.png"},
    {"id": "llama", "name": "羊驼", "tag": "热带草原", "url": "/static/images/player-15.png"},
    {"id": "mooshroom", "name": "哞菇", "tag": "蘑菇岛", "url": "/static/images/player-16.png"},
    {"id": "allay", "name": "悦灵", "tag": "林地府邸", "url": "/static/images/player-17.png"},
    {"id": "snow_golem", "name": "雪傀儡", "tag": "雪球", "url": "/static/images/player-18.png"},
    {"id": "iron_golem", "name": "铁傀儡", "tag": "村庄", "url": "/static/images/player-19.png"},
]

PLAYSTYLES = ["生存探索", "红石科技", "建筑美学", "光影摄影", "养老休闲", "冒险战斗"]

_PRESET_URLS = frozenset(item["url"] for item in AVATAR_PRESETS)
_CUSTOM_AVATAR_URL = re.compile(r"/api/avatars/[A-Za-z0-9_-]+\.png")
# Keep existing users' defaults stable as new presets are added.
_DEFAULT_AVATAR_COUNT = 6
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
    return f"/static/images/player-{abs(int(uid)) % _DEFAULT_AVATAR_COUNT}.png"


def session_fields(con, uid: int) -> dict:
    profile = con.execute(
        "SELECT default_visibility FROM user_profiles WHERE user_id=?", (uid,)
    ).fetchone()
    return {"default_visibility": profile[0] if profile else "public"}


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
                candidate = filter_text(c, body.nickname.strip())
                if not candidate:
                    raise HTTPException(422, "昵称不能为空")
                nickname = candidate
                c.execute("UPDATE users SET nickname=? WHERE id=?", (nickname, u["id"]))

            avatar = (existing["avatar"] if existing else "") or default_avatar(u["id"])
            if body.avatar is not None:
                av = body.avatar.strip()
                if av not in _PRESET_URLS and not _CUSTOM_AVATAR_URL.fullmatch(av):
                    raise HTTPException(422, "无效的头像地址")
                avatar = av

            bio = existing["bio"] if existing else ""
            if body.bio is not None:
                bio = filter_text(c, body.bio.strip())

            playstyle = (existing["playstyle"] if existing else "") or "生存探索"
            if body.playstyle is not None:
                ps = body.playstyle.strip()
                if ps:
                    playstyle = filter_text(c, ps)[:24]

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
