"""World lifecycle and instance-scoped snapshot persistence."""

import json
import os
import shutil
import tempfile
import time
import uuid
from pathlib import Path

from fastapi import HTTPException

from atlas.launch import spec
from backend.database.migrations import migration

from .demo import create_demo
from .files import (
    archive,
    check_idle,
    child_path,
    digest,
    directory,
    extract,
    is_link,
    metadata,
    replace_world,
    tree,
    valid_name,
)


def saves_directory():
    return directory(directory(spec.minecraft_dir()) / "saves")


class WorldArchiveService:
    def __init__(self, db, draft, *, unpack=extract):
        self.unpack = unpack
        self.db = db
        self.draft = draft
        self.backup_root = Path(db.path).parent / "world_backups"
        with db.connect() as c, migration(c, "worlds", 1) as apply:
            if not apply:
                return
            c.execute("""CREATE TABLE IF NOT EXISTS world_snapshots(
                instance_id TEXT NOT NULL,
                id INTEGER PRIMARY KEY AUTOINCREMENT, world_id TEXT NOT NULL, world_name TEXT NOT NULL,
                note TEXT NOT NULL DEFAULT '', file_name TEXT NOT NULL, size_bytes INTEGER NOT NULL,
                sha256 TEXT NOT NULL, mods_json TEXT NOT NULL DEFAULT '[]', created_at INTEGER NOT NULL,
                kind TEXT NOT NULL DEFAULT 'manual')""")
            if "instance_id" not in {col[1] for col in c.execute("PRAGMA table_info(world_snapshots)")}:
                # Pre-instance backups cannot be safely attributed to the current game.
                c.execute("ALTER TABLE world_snapshots ADD COLUMN instance_id TEXT NOT NULL DEFAULT ''")
            c.execute("CREATE INDEX IF NOT EXISTS snapshot_world ON world_snapshots(instance_id,world_id)")

    @property
    def saves(self):
        return saves_directory()

    def world(self, name):
        path = child_path(self.saves, name)
        if name.startswith(".") or not path.is_dir() or not child_path(path, "level.dat").is_file():
            raise HTTPException(404, "存档不存在")
        return path

    def listing(self, screenshots):
        with self.db.connect() as c:
            counts = dict(
                c.execute(
                    "SELECT world_id,count(*) FROM world_snapshots WHERE instance_id=? GROUP BY world_id",
                    (spec.instance_id(),),
                )
            )
        worlds = []
        for path in self.saves.iterdir():
            if path.name.startswith(".") or is_link(path) or not path.is_dir() or not valid_name(path.name):
                continue
            if not (path / "level.dat").is_file():
                continue
            try:
                info = metadata(path)
                size = sum(p.stat().st_size for p in tree(path) if p.is_file())
            except (HTTPException, OSError) as exc:
                info = dict(name=path.name, error=getattr(exc, "detail", "存档不可读"))
                size = 0
            icon = path / "icon.png"
            worlds.append(
                dict(
                    id=path.name,
                    **info,
                    size_bytes=size,
                    snapshots=counts.get(path.name, 0),
                    has_icon=not is_link(icon) and icon.is_file(),
                )
            )
        worlds.sort(key=lambda w: w.get("last_played", 0), reverse=True)
        live = {w["id"] for w in worlds}
        retained = [{"id": key, "snapshots": count} for key, count in counts.items() if key not in live]
        return dict(
            worlds=worlds,
            retained=retained,
            stats=dict(
                worlds=len(worlds),
                snapshots=sum(counts.values()),
                size_bytes=sum(w["size_bytes"] for w in worlds),
                screenshots=screenshots,
                saves_path=str(self.saves),
            ),
        )

    def snapshot(self, path, user, note="", kind="manual"):
        target = directory(self.backup_root) / (uuid.uuid4().hex + ".zip")
        try:
            archive(path, target)
            checksum = digest(target)
            with self.db.connect() as c:
                row = c.execute(
                    """INSERT INTO world_snapshots
                    (instance_id,world_id,world_name,note,file_name,size_bytes,sha256,mods_json,created_at,kind)
                    VALUES(?,?,?,?,?,?,?,?,?,?)""",
                    (
                        spec.instance_id(),
                        path.name,
                        metadata(path)["name"],
                        note,
                        target.name,
                        target.stat().st_size,
                        checksum,
                        json.dumps(self.draft(c, user)["mods"]),
                        int(time.time() * 1000),
                        kind,
                    ),
                )
                return {"id": row.lastrowid, "sha256": checksum}
        except BaseException:
            target.unlink(missing_ok=True)
            raise

    def timeline(self, name):
        child_path(self.saves, name)
        with self.db.connect() as c:
            rows = c.execute(
                "SELECT * FROM world_snapshots WHERE instance_id=? AND world_id=? ORDER BY id DESC",
                (spec.instance_id(), name),
            )
            result = [dict(r) for r in rows]
        for record in result:
            record["mods"] = json.loads(record.pop("mods_json"))
        return result

    def backup(self, name, snap_id):
        child_path(self.saves, name)
        with self.db.connect() as c:
            row = c.execute(
                "SELECT * FROM world_snapshots WHERE instance_id=? AND world_id=? AND id=?",
                (spec.instance_id(), name, snap_id),
            ).fetchone()
        if not row:
            raise HTTPException(404, "快照不存在")
        return row, child_path(directory(self.backup_root), row["file_name"])

    def restore(self, name, snap_id, user):
        path = self.world(name)
        row, backup = self.backup(name, snap_id)
        if not backup.is_file() or digest(backup) != row["sha256"]:
            raise HTTPException(422, "快照完整性校验失败")
        with tempfile.TemporaryDirectory(dir=self.saves, prefix=".restore-") as tmp:
            stage = directory(Path(tmp) / "new")
            self.unpack(backup, stage, False)
            protection = self.snapshot(path, user, kind="auto_pre_restore")
            previous = self.saves / (".previous-" + uuid.uuid4().hex)
            replace_world(path, stage, previous)
        return {"protection_id": protection["id"]}

    def import_world(self, upload):
        filename = upload.filename or ""
        if not valid_name(filename) or not filename.lower().endswith(".zip"):
            raise HTTPException(422, "请选择 .zip 存档")
        with tempfile.TemporaryDirectory(dir=self.saves, prefix=".import-") as tmp:
            stage = directory(Path(tmp) / "files")
            root = self.unpack(upload.file, stage, True)
            name = Path(filename).stem if root == stage else root.name
            if name.startswith(".") or not valid_name(name):
                raise HTTPException(422, "存档目录名无效")
            index = 1
            target = self.saves / name
            while os.path.lexists(target):
                index += 1
                target = child_path(self.saves, f"{name}-{index}")
            root.rename(target)
            return {"id": target.name}

    def demo(self, gallery):
        create_demo(self.saves, gallery)

    def delete_snapshot(self, name, snap_id):
        _, path = self.backup(name, snap_id)
        with self.db.connect() as c:
            c.execute(
                "DELETE FROM world_snapshots WHERE instance_id=? AND id=?", (spec.instance_id(), snap_id)
            )
        path.unlink(missing_ok=True)

    def delete(self, name):
        folder = self.world(name)
        check_idle(folder)
        shutil.rmtree(folder)

    def export(self, name):
        folder = self.world(name)
        with tempfile.NamedTemporaryFile(suffix=".zip", delete=False) as f:
            path = Path(f.name)
        try:
            archive(folder, path)
            return path
        except BaseException:
            path.unlink(missing_ok=True)
            raise
