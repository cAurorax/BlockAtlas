"""Tiny, synthetic SQLite corpus for the offline Wiki suites."""

import sqlite3
from contextlib import closing

from atlas.wiki.hybrid import Hybrid, digest, grams


def build_sample(root):
    databases = java, keywords, recipes = tuple(root / f"{name}.db" for name in ("java", "terms", "recipes"))
    rows = [
        (1, "物品栏", "默认按下 E 键打开物品栏。"),
        (2, "物品栏", "【BE】打开物品栏。"),
        (3, "熔炉", "熔炉可以烧制玻璃。"),
    ]
    with closing(sqlite3.connect(java)) as db, db:
        db.execute("CREATE TABLE pages(id INTEGER PRIMARY KEY, title TEXT)")
        db.execute("CREATE TABLE chunks(id INTEGER PRIMARY KEY, page_id INTEGER, content TEXT)")
        for cid, title, body in rows:
            db.execute("INSERT INTO pages VALUES (?,?)", (cid, title))
            db.execute("INSERT INTO chunks VALUES (?,?,?)", (cid, cid, body))
    with closing(sqlite3.connect(keywords)) as db, db:
        db.execute("CREATE TABLE meta(sha256 TEXT)")
        db.execute("INSERT INTO meta VALUES (?)", (digest(java),))
        db.execute("CREATE VIRTUAL TABLE terms USING fts5(title, heading, body)")
        for cid, title, body in rows:
            db.execute(
                "INSERT INTO terms(rowid,title,body) VALUES (?,?,?)",
                (cid, " ".join(grams(title)), " ".join(grams(body))),
            )
    with closing(sqlite3.connect(recipes)) as db, db:
        db.execute("CREATE TABLE recipes(id TEXT, name TEXT, display TEXT, kind TEXT, family TEXT)")
        db.execute(
            "INSERT INTO recipes VALUES ('torch','火把',?,'crafting_shaped',NULL)",
            ("火把 × 4\n材料：煤炭或木炭、木棍\n第1行：煤炭或木炭\n第2行：木棍",),
        )

    def lookup(query):
        with Hybrid(databases=databases, lexical_only=True) as index:
            return index.lookup(query)

    return lookup
