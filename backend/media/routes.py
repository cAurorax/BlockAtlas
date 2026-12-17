"""Validate and store uploads. Every media read checks the current post visibility."""

import io
import secrets
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, UploadFile
from fastapi.responses import FileResponse
from PIL import Image, UnidentifiedImageError

from backend.auth.security import now
from backend.core.policy import get_post
from backend.database.connection import Database

from .compression import compress

MAX_UPLOAD = 50 * 1024 * 1024


def remove_files(uploads: Path, filenames):
    for name in filenames:
        (uploads / name).unlink(missing_ok=True)


def identify_media(raw: bytes) -> tuple[str, str, str]:
    if (
        raw[4:8] == b"ftyp"
        and len(raw) >= 24
        and raw[8:12] in (b"isom", b"iso2", b"mp41", b"mp42", b"avc1", b"M4V ", b"MSNV", b"dash")
    ):
        kind, mime, suffix = "video", "video/mp4", ".mp4"
    elif raw[:4] == b"\x1a\x45\xdf\xa3" and len(raw) >= 32 and b"webm" in raw[:64].lower():
        kind, mime, suffix = "video", "video/webm", ".webm"
    else:
        try:
            with Image.open(io.BytesIO(raw)) as picture:
                if picture.width * picture.height > 25000000:
                    raise HTTPException(413, "图片不能超过 2500 万像素")
                fmt = picture.format
                picture.verify()
            formats = {
                "JPEG": ("image/jpeg", ".jpg"),
                "PNG": ("image/png", ".png"),
                "WEBP": ("image/webp", ".webp"),
                "GIF": ("image/gif", ".gif"),
            }
            if fmt not in formats:
                raise ValueError()
            mime, suffix = formats[fmt]
            kind = "image"
        except (
            UnidentifiedImageError,
            OSError,
            ValueError,
            Image.DecompressionBombError,
        ):
            raise HTTPException(415, "只支持 JPG、PNG、WebP、GIF 图片或 MP4 / WebM 视频")
    return kind, mime, suffix


def register_media_routes(app: FastAPI, db: Database, current_user, uploads: Path) -> None:
    user_dependency = Depends(current_user)

    @app.post("/api/media", status_code=201)
    def upload(file: UploadFile, user=user_dependency):
        # The sync handler runs in a worker. Pillow and SQLite must not block the event loop.
        if file.size is not None and file.size > MAX_UPLOAD:
            raise HTTPException(413, "文件不能超过 50 MB")
        raw = file.file.read(MAX_UPLOAD + 1)
        if len(raw) > MAX_UPLOAD:
            raise HTTPException(413, "文件不能超过 50 MB")
        kind, mime, suffix = identify_media(raw)
        optimized = compress(raw, mime)
        if optimized is not raw:
            try:
                candidate = identify_media(optimized)
            except HTTPException:
                candidate = None
            if candidate and candidate[0] == kind:
                kind, mime, suffix = candidate
                raw = optimized
        filename = secrets.token_hex(20) + suffix
        target = uploads / filename
        try:
            target.write_bytes(raw)
            with db.connect() as con:
                mid = con.execute(
                    "INSERT INTO media(user_id,filename,kind,mime,size,created_at) VALUES(?,?,?,?,?,?)",
                    (user["id"], filename, kind, mime, len(raw), now()),
                ).lastrowid
        except Exception:
            target.unlink(missing_ok=True)
            raise
        return {"id": mid, "kind": kind, "url": f"/api/media/{mid}", "size": len(raw)}

    @app.get("/api/media/{media_id}")
    def read_media(media_id: int, user=user_dependency):
        with db.connect() as con:
            media = con.execute("SELECT * FROM media WHERE id=?", (media_id,)).fetchone()
            if not media:
                raise HTTPException(404, "媒体不存在")
            if media["post_id"]:
                get_post(con, media["post_id"], user)
            elif media["user_id"] != user["id"] and user["role"] != "admin":
                raise HTTPException(404, "媒体不存在")
            path = uploads / media["filename"]
            if not path.exists():
                raise HTTPException(404, "媒体文件缺失")
            return FileResponse(
                path,
                media_type=media["mime"],
                headers={"Cache-Control": "private, no-store"},
            )
