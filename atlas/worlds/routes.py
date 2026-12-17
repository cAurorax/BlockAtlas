"""Local Java Edition world archives and the player's screenshot gallery."""
from __future__ import annotations

from contextlib import contextmanager

from fastapi import APIRouter, Depends, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from starlette.background import BackgroundTask

from atlas.launch import runtime, spec

from .archives import WorldArchiveService, saves_directory
from .demo import DEMO_ASSETS, demo_generator, demo_scene
from .files import (
    IMPORT_LIMIT,
    archive,
    check_idle,
    child_path,
    digest,
    directory,
    is_link,
    metadata,
    tree,
    valid_name,
)
from .files import extract as unpack_zip
from .gallery import EXTENSIONS, FORMATS, ScreenshotGalleryService
from .nbt import ARRAYS, NBT_LIMIT, NUMBERS, NbtReader, NbtWriter

# Existing automation also imports the file and NBT helpers from atlas.worlds.routes.
__all__ = [
    "ARRAYS", "DEMO_ASSETS", "EXTENSIONS", "FORMATS", "IMPORT_LIMIT", "NBT_LIMIT", "NUMBERS",
    "NbtReader", "NbtWriter", "ScreenshotSelection", "SnapshotNote", "archive", "check_idle",
    "child_path", "demo_generator", "demo_scene", "digest", "directory", "extract", "install",
    "is_link", "metadata", "saves_directory", "tree", "valid_name",
]


def extract(source, stage, importing):
    return unpack_zip(source, stage, importing, limit=IMPORT_LIMIT)


class ScreenshotSelection(BaseModel):
    filename: str
    size_bytes: int
    modified_at: int


class SnapshotNote(BaseModel):
    note: str = Field(default="", max_length=500)


def install(app, db, current, draft):
    worlds = WorldArchiveService(db, draft, unpack=extract)
    gallery = ScreenshotGalleryService(app, db)
    router = APIRouter(prefix="/api/worlds", dependencies=[Depends(current), Depends(runtime.require_installed)])

    @contextmanager
    def world_access():
        # A path change during a restore must not split its reads and writes
        # across installations. Recheck after waiting for any active switch.
        with spec.launch_lock:
            runtime.require_installed()
            yield

    @router.get("")
    def listing():
        with world_access():
            return worlds.listing(len(gallery.listing()))

    @router.post("/demo")
    def demo():
        with world_access():
            worlds.demo(gallery)
            return {"ok": True}

    @router.post("/import")
    def import_zip(file: UploadFile):
        with world_access():
            return worlds.import_world(file)

    @router.get("/screenshots")
    def screenshots():
        return gallery.listing()

    @router.get("/screenshots/{filename}/raw")
    def raw(filename: str):
        path = gallery.file(filename)
        _, mime, _ = gallery.inspect(path)
        return FileResponse(path, media_type=mime)

    @router.post("/screenshots/{filename}/to-media", status_code=201)
    def media(filename: str, user=Depends(current)):
        publish = getattr(app.state, "publish_screenshot", None)
        return gallery.publish(filename, user, publish, world_access)

    @router.post("/screenshots/delete")
    def delete_selected(items: list[ScreenshotSelection]):
        if not items or len({item.filename for item in items}) != len(items):
            raise HTTPException(422, "请选择要删除的截图，文件名不能重复")
        with world_access():
            return gallery.delete_selected(items)

    @router.delete("/screenshots/{filename}")
    def delete_image(filename: str):
        with world_access():
            gallery.file(filename).unlink(missing_ok=True)
        return {"ok": True}

    @router.get("/{world_id}/icon")
    def icon(world_id: str):
        path = child_path(worlds.world(world_id), "icon.png")
        if not path.is_file():
            raise HTTPException(404, "封面不存在")
        return FileResponse(path, media_type="image/png")

    @router.get("/{world_id}/snapshots")
    def snapshots(world_id: str):
        with world_access():
            return worlds.timeline(world_id)

    @router.post("/{world_id}/snapshots")
    def snapshot(world_id: str, body: SnapshotNote | None = None, user=Depends(current)):
        with world_access():
            return worlds.snapshot(worlds.world(world_id), user, body.note if body else "")

    @router.post("/{world_id}/snapshots/{snap_id}/restore")
    def restore(world_id: str, snap_id: int, user=Depends(current)):
        with world_access():
            return worlds.restore(world_id, snap_id, user)

    @router.get("/{world_id}/snapshots/{snap_id}/download")
    def download(world_id: str, snap_id: int):
        with world_access():
            _, path = worlds.backup(world_id, snap_id)
        if not path.is_file():
            raise HTTPException(404, "快照文件不存在")
        return FileResponse(path, filename=f"{world_id}-{snap_id}.zip")

    @router.delete("/{world_id}/snapshots/{snap_id}")
    def delete_snapshot(world_id: str, snap_id: int):
        with world_access():
            worlds.delete_snapshot(world_id, snap_id)
            return {"ok": True}

    @router.get("/{world_id}/export")
    def export(world_id: str):
        with world_access():
            path = worlds.export(world_id)
        return FileResponse(path, filename=world_id + ".zip", background=BackgroundTask(path.unlink))

    @router.delete("/{world_id}")
    def delete_world(world_id: str):
        with world_access():
            worlds.delete(world_id)
            return {"ok": True}

    app.include_router(router)
