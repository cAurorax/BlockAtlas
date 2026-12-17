"""Install shared studio tables and synchronize built-in presentation metadata."""

import json
from pathlib import Path

from atlas.packs import service as pack_service
from backend.database.connection import Database
from backend.database.migrations import migration, schema


def initialize(db: Database, root: Path) -> None:
    with db.connect() as c:
        schema(
            c,
            "studio",
            1,
            """
        CREATE TABLE IF NOT EXISTS resources(slug TEXT PRIMARY KEY, data TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS pack_requests(uid INTEGER REFERENCES users(id) ON DELETE CASCADE, request_id TEXT, op TEXT, value TEXT, PRIMARY KEY(uid,request_id));
        CREATE TABLE IF NOT EXISTS bundles(code TEXT PRIMARY KEY,data TEXT NOT NULL,until INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS links(pid INTEGER PRIMARY KEY REFERENCES posts(id) ON DELETE CASCADE,slug TEXT,sec INTEGER);
        CREATE TABLE IF NOT EXISTS post_markers(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            pid INTEGER NOT NULL REFERENCES posts(id) ON DELETE CASCADE,
            sec INTEGER NOT NULL,
            slug TEXT NOT NULL,
            label TEXT NOT NULL DEFAULT '',
            box TEXT NOT NULL DEFAULT ''
        );
        CREATE INDEX IF NOT EXISTS idx_post_markers_pid ON post_markers(pid, sec, id);
        """,
        )
        pack_service.initialize(c)
        with migration(c, "studio", 2) as apply:
            if apply and "box" not in {row[1] for row in c.execute("PRAGMA table_info(post_markers)")}:
                c.execute("ALTER TABLE post_markers ADD COLUMN box TEXT NOT NULL DEFAULT ''")
        catalog = json.loads(
            (root.parent / "mc-demo/catalog.js").read_text("utf-8-sig").split(" = ", 1)[1].strip().rstrip(";")
        )
        info = json.loads((root / "resources" / "sources.json").read_text("utf-8-sig"))
        for k, v in catalog.items():
            v.update(slug=k, **info[k])
            c.execute("INSERT OR IGNORE INTO resources VALUES(?,?)", (k, json.dumps(v)))
            # 内置资源的展示元数据（图标/简介）跟随仓库更新，但不覆盖玩家自己导入的资源
            row = c.execute("SELECT data FROM resources WHERE slug=?", (k,)).fetchone()
            if row:
                stored = json.loads(row[0])
                if stored.get("icon", "").startswith("http") and v.get("icon", "").startswith("/static/"):
                    stored["icon"] = v["icon"]
                    c.execute(
                        "UPDATE resources SET data=? WHERE slug=?",
                        (json.dumps(stored), k),
                    )
