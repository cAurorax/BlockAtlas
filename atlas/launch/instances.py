"""Machine-local installations. The launcher and CLI share spec's active pointer."""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path

from fastapi import HTTPException

from backend.database.migrations import schema

from . import spec


@dataclass(frozen=True)
class GameInstance:
    id: str
    name: str
    path: str
    minecraft: str = spec.MINECRAFT_VERSION
    loader: str = spec.LOADER
    loader_version: str = spec.LOADER_VERSION

    def describe(self, pack=None):
        return {**asdict(self), "minecraft_dir": str(Path(self.path) / ".minecraft"), "pack": pack}


class InstanceRegistry:
    """One installation may be active at once. Selecting never moves game files."""

    def __init__(self, db):
        self.db = db
        with db.connect() as c:
            schema(c, "instances", 1, """CREATE TABLE IF NOT EXISTS game_instances(
                id TEXT PRIMARY KEY, name TEXT NOT NULL, path TEXT NOT NULL,
                pack_owner INTEGER, pack TEXT);""")
        self.register(spec.root_dir())

    def register(self, root: Path, name: str = "") -> GameInstance:
        key = spec.instance_id(root)
        with self.db.connect() as c:
            c.execute("""INSERT INTO game_instances(id,name,path) VALUES(?,?,?)
                ON CONFLICT(id) DO NOTHING""", (key, name.strip() or root.name or str(root), str(root)))
            return self._read(c, key)

    @staticmethod
    def _read(c, key):
        row = c.execute("SELECT id,name,path FROM game_instances WHERE id=?", (key,)).fetchone()
        if not row:
            raise HTTPException(404, "游戏实例不存在")
        return GameInstance(**dict(row))

    def select(self, key):
        with self.db.connect() as c:
            instance = self._read(c, key)
        root = spec.validated_root(instance.path)
        if spec.instance_id(root) != key:
            raise HTTPException(409, "游戏目录指向已变化，请重新注册")
        spec.set_root(str(root))

    def listing(self, uid):
        with self.db.connect() as c:
            rows = c.execute("SELECT * FROM game_instances ORDER BY rowid")
            items = [GameInstance(r["id"], r["name"], r["path"]).describe(
                json.loads(r["pack"]) if r["pack_owner"] == uid and r["pack"] else None)
                for r in rows]
        return {"active_id": spec.instance_id(), "items": items}
