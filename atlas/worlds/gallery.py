"""Screenshot selection and publication to local storage or a community gateway."""

import io
import os
import tempfile
import uuid
from pathlib import Path
from urllib.parse import quote

from fastapi import HTTPException
from PIL import Image

from atlas.launch import spec
from backend.auth.security import now

from .files import child_path, directory

FORMATS = {"PNG": ("image/png", ".png"), "JPEG": ("image/jpeg", ".jpg"), "WEBP": ("image/webp", ".webp")}
EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp"}


class ScreenshotGalleryService:
    def __init__(self, app, db):
        self.uploads = app.state.uploads
        self.db = db

    @property
    def folder(self):
        return directory(directory(spec.minecraft_dir()) / "screenshots")

    def file(self, name):
        path = child_path(self.folder, name)
        if path.suffix.lower() not in EXTENSIONS or not path.is_file():
            raise HTTPException(404, "截图不存在")
        return path

    def inspect(self, source, verify=False):
        try:
            with Image.open(source) as im:
                if im.format not in FORMATS:
                    raise ValueError()
                if verify and im.width * im.height > 25000000:
                    raise HTTPException(413, "图片不能超过 2500 万像素")
                mime, suffix = FORMATS[im.format]
                size = im.size
                if verify:
                    im.verify()
            if verify:
                source.seek(0)
                with Image.open(source) as im:
                    im.load()
            return size, mime, suffix
        except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as exc:
            raise HTTPException(415, "不支持或已损坏的图片") from exc

    def listing(self):
        rows = []
        for path in self.folder.iterdir():
            if path.suffix.lower() not in EXTENSIONS:
                continue
            try:
                self.file(path.name)
                (w, h), _, _ = self.inspect(path)
                info = path.stat()
            except (HTTPException, OSError):
                continue
            rows.append(
                dict(
                    filename=path.name,
                    width=w,
                    height=h,
                    size_bytes=info.st_size,
                    modified_at=int(info.st_mtime * 1000),
                    url=f"/api/worlds/screenshots/{quote(path.name, safe='')}/raw",
                )
            )
        return sorted(rows, key=lambda r: r["modified_at"], reverse=True)

    def delete_selected(self, items):
        deleted, failed = [], []
        for item in items:
            try:
                path = self.file(item.filename)
                info = path.stat()
                # A screenshot may have been replaced since the gallery was opened.
                if (info.st_size, int(info.st_mtime * 1000)) != (item.size_bytes, item.modified_at):
                    failed.append(item.filename)
                    continue
                path.unlink()
                deleted.append(item.filename)
            except (HTTPException, OSError):
                failed.append(item.filename)
        return {"deleted": deleted, "failed": failed}

    def publish(self, name, user, remote, access):
        # Pin validated bytes under the instance lock, then release it before network I/O.
        with access():
            if remote is None:
                return self.to_media(name, user)
            raw, _, suffix = self.read_image(name)
        with tempfile.TemporaryDirectory(prefix="atlas-shot-") as tmp:
            path = Path(tmp) / ("screenshot" + suffix)
            path.write_bytes(raw)
            return remote(path, user)

    def read_image(self, name):
        path = self.file(name)
        with path.open("rb") as f:
            raw = f.read((50 << 20) + 1)
        if len(raw) > 50 << 20:
            raise HTTPException(413, "图片不能超过 50 MB")
        _, mime, suffix = self.inspect(io.BytesIO(raw), verify=True)
        return raw, mime, suffix

    def to_media(self, name, user):
        raw, mime, suffix = self.read_image(name)
        dest = self.uploads / (uuid.uuid4().hex + suffix)
        try:
            dest.write_bytes(raw)
            with self.db.connect() as c:
                mid = c.execute(
                    """INSERT INTO media(user_id,filename,kind,mime,size,created_at)
                    VALUES(?,?,'image',?,?,?)""",
                    (user["id"], dest.name, mime, len(raw), now()),
                ).lastrowid
        except BaseException:
            dest.unlink(missing_ok=True)
            raise
        return dict(id=mid, kind="image", url=f"/api/media/{mid}", mime=mime, size=len(raw))

    def demo(self, slug, scene):
        path = self.folder / f"{slug}-demo.png"
        if not os.path.lexists(path):
            out = (
                scene
                if scene.size == (1280, 720)
                else scene.resize(
                    (1280, 720),
                    Image.Resampling.LANCZOS if scene.width >= 640 else Image.Resampling.NEAREST,
                )
            )
            with path.open("xb") as f:
                out.save(f, format="PNG")
