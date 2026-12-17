"""Exercise real startup against disposable SQLite files, including repeated upgrades."""

import sqlite3
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from threading import Barrier
from types import SimpleNamespace

import pytest

from atlas.ai import settings as ai_settings
from atlas.core import demo_data
from atlas.core import storage as studio_storage
from atlas.core.paths import ATLAS_ROOT
from atlas.launch import settings
from atlas.social import postpacks
from backend.database import migrations
from backend.database.connection import Database
from tests import verify_all


def test_upgrade_missing_columns_twice(tmp_path):
    db = Database(tmp_path / "previous.db")
    # Only the tables that predate the title and marker-box migrations exist.
    with db.connect() as con:
        con.executescript("""
            CREATE TABLE posts (
                id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL, content TEXT NOT NULL,
                visibility TEXT NOT NULL DEFAULT 'public', hidden INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL, updated_at TEXT NOT NULL
            );
            CREATE TABLE post_markers (
                id INTEGER PRIMARY KEY, pid INTEGER NOT NULL, sec INTEGER NOT NULL,
                slug TEXT NOT NULL, label TEXT NOT NULL DEFAULT ''
            );
            INSERT INTO posts(id,user_id,content,created_at,updated_at) VALUES(8,1,'旧内容','2026','2026');
            INSERT INTO post_markers(id,pid,sec,slug,label) VALUES(12,8,3,'test','旧标记');
        """)
    for _ in range(2):
        db.initialize()
        studio_storage.initialize(db, ATLAS_ROOT)
        with db.connect() as con:
            assert tuple(con.execute("SELECT title,content FROM posts WHERE id=8").fetchone()) == (
                "",
                "旧内容",
            )
            assert tuple(con.execute("SELECT box,label FROM post_markers WHERE id=12").fetchone()) == (
                "",
                "旧标记",
            )
            versions = dict(
                con.execute("SELECT component,max(version) FROM schema_versions GROUP BY component")
            )
            assert versions["community"] >= 3 and versions["studio"] >= 2


def test_old_model_and_pack_values_survive_repeated_initialization(tmp_path):
    db = Database(tmp_path / "upgrades.db")
    db.initialize()
    with db.connect() as con:
        con.executescript("""
            CREATE TABLE ai_settings(kind TEXT PRIMARY KEY, model TEXT NOT NULL);
            CREATE TABLE player_ai_settings(uid INTEGER, kind TEXT, model TEXT, PRIMARY KEY(uid,kind));
            INSERT INTO ai_settings VALUES('text','shared');
            INSERT INTO player_ai_settings VALUES(5,'text','own');
            CREATE TABLE pack_versions(id INTEGER PRIMARY KEY, pid INTEGER, rev INTEGER,
                digest TEXT NOT NULL, pins TEXT NOT NULL, stamp TEXT NOT NULL);
            INSERT INTO pack_versions VALUES(11,8,1,'old','{}','2026'),(15,8,2,'new','{}','2026');
            CREATE TABLE launch_settings(uid INTEGER, instance_id TEXT, PRIMARY KEY(uid,instance_id));
            INSERT INTO launch_settings VALUES(5,'device');
        """)
    for _ in range(2):
        with db.connect() as con:
            ai_settings.initialize(con)
            postpacks.initialize(con)
            settings.initialize(con)
            assert tuple(con.execute("SELECT model,options FROM ai_settings").fetchone()) == ("shared", "{}")
            assert tuple(con.execute("SELECT model,options FROM player_ai_settings").fetchone()) == (
                "own",
                "{}",
            )
            version = con.execute(
                "SELECT version_name,parent_vid,bundle,digest FROM pack_versions WHERE id=15"
            ).fetchone()
            assert tuple(version) == ("", 11, "{}", "new")
            assert con.execute("SELECT jvm_args FROM launch_settings WHERE uid=5").fetchone()[0] == ""


def test_demo_seed_is_serialized_between_processes(tmp_path):
    env = verify_all.test_environment(str(tmp_path))
    barrier = Barrier(2)

    def start(_):
        barrier.wait(timeout=10)
        subprocess.run(
            [sys.executable, "-B", "-m", "scripts.seed"],
            cwd=verify_all.ROOT,
            env=env,
            check=True,
            timeout=45,
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(start, range(2)))

    database = tmp_path / "shiguang.db"
    assert database.is_file()
    with closing(sqlite3.connect(database)) as con:
        assert set(con.execute("SELECT username FROM users")) == {
            ("alice",),
            ("bob",),
            ("carol",),
            ("admin",),
        }
        assert con.execute("SELECT count(*) FROM posts").fetchone()[0] >= 4
        assert not con.execute("PRAGMA foreign_key_check").fetchall()
        files = [name for (name,) in con.execute("SELECT filename FROM media")]
        assert files and all((tmp_path / "uploads" / name).is_file() for name in files)
        assert con.execute("SELECT count(*) FROM pack_versions").fetchone()[0] == 4
        # Simulate a player removing the sample attachments. Even if the old
        # author and content still match, a restart must respect that change.
        con.execute("PRAGMA foreign_keys=ON")
        con.execute("DELETE FROM pack_versions")
        con.commit()
        subprocess.run(
            [sys.executable, "-B", "-m", "scripts.seed"],
            cwd=verify_all.ROOT,
            env=env,
            check=True,
            timeout=45,
        )
        assert con.execute("SELECT count(*) FROM pack_versions").fetchone()[0] == 0


def test_device_cannot_be_seeded():
    device = SimpleNamespace(state=SimpleNamespace(mode="local"))
    with pytest.raises(ValueError, match="本机服务"):
        demo_data.seed_demo(device)


def test_wal_retries_only_startup_contention(tmp_path, monkeypatch):
    path = tmp_path / "busy.db"
    pauses = []
    with closing(sqlite3.connect(path)) as writer, closing(sqlite3.connect(path, timeout=0)) as db:
        writer.execute("CREATE TABLE sample (id INTEGER)")
        writer.execute("BEGIN IMMEDIATE")

        def release_writer(delay):
            pauses.append(delay)
            writer.commit()

        monkeypatch.setattr(migrations, "sleep", release_writer)
        migrations.enable_wal(db)
        assert len(pauses) == 1
        assert db.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
        db.execute("BEGIN")
        with pytest.raises(RuntimeError, match="transaction"):
            migrations.enable_wal(db)
        assert db.in_transaction
