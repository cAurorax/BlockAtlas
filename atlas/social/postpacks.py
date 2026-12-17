"""Immutable versions of a published loadout and field evidence for one version."""

import hashlib
import json
from datetime import datetime, timezone
from typing import Literal

from fastapi import Depends, HTTPException
from pydantic import BaseModel, Field

from atlas.packs import presets as pack_presets
from atlas.packs.service import packed_draft as packed_draft
from atlas.packs.service import with_diff as with_diff
from backend.auth.security import now
from backend.core.policy import filter_text, mask_words, sensitive_words
from backend.database.migrations import migration, schema


class Trial(BaseModel):
    outcome: Literal["成功", "异常", "未启动"]
    note: str = Field(min_length=1, max_length=500)
    evidence_post_id: int | None = None


def snapshot(version):
    pins = json.loads(version["pins"])
    return {
        "mods": list(pins),
        "pins": pins,
        "locks": [],
        "shaders": [],
        "shader_pins": {},
        "pack_tags": [],
        **json.loads(version["bundle"]),
    }


def publish(c, pid, draft, catalog, shader_catalog=None, *, parent_vid=None, version_name=""):
    frozen = pack_presets.snapshot_data(draft, catalog, shader_catalog or {})
    words = sensitive_words(c)
    version_name = mask_words(version_name, words)
    frozen["pack_tags"] = [mask_words(tag, words) for tag in frozen["pack_tags"]]
    pins = frozen.pop("pins")
    raw = json.dumps(pins, ensure_ascii=False, sort_keys=True)
    bundle = json.dumps(frozen, ensure_ascii=False, sort_keys=True)
    # Legacy Mod-only versions used a digest of just the pinned entries.
    digest_input = raw + bundle if frozen["pack_tags"] or frozen["shaders"] or frozen["locks"] else raw
    if version_name:
        digest_input += "\0" + version_name
    sig = hashlib.sha256(digest_input.encode()).hexdigest()
    last = c.execute(
        "SELECT id,digest FROM pack_versions WHERE pid=? ORDER BY id DESC LIMIT 1", (pid,)
    ).fetchone()
    if last and last["digest"] == sig:
        return last["id"]
    if last:
        parent_vid = last["id"]
    elif parent_vid is None:
        origin = draft.get("origin") or {}
        # SQLite can reuse ids after deletion. Verify the original publication.
        parent = c.execute(
            "SELECT id,stamp FROM pack_versions WHERE id=? AND pid=?",
            (origin.get("version_id"), origin.get("post_id")),
        ).fetchone()
        if parent and origin.get("version_stamp") == parent["stamp"]:
            parent_vid = parent["id"]
    revision = c.execute("SELECT coalesce(max(rev),0)+1 FROM pack_versions WHERE pid=?", (pid,)).fetchone()[0]
    stamp = datetime.now(timezone.utc).isoformat(timespec="microseconds")
    return c.execute(
        "INSERT INTO pack_versions(pid,rev,digest,pins,stamp,parent_vid,bundle,version_name) VALUES(?,?,?,?,?,?,?,?)",
        (pid, revision, sig, raw, stamp, parent_vid, bundle, version_name),
    ).lastrowid


def summaries(c, ids):
    """Only read each card's current revision; the unique (pid,rev) index locates it."""
    if not ids:
        return {}
    marks = ",".join("?" for _ in ids)
    result = {}
    for row in c.execute(
        f"""
            SELECT v.pid,v.id,v.rev,v.version_name,
                   coalesce(json_array_length(v.bundle,'$.mods'),
                            (SELECT count(*) FROM json_each(v.pins))) AS mod_count,
                   coalesce(json_array_length(v.bundle,'$.shaders'),0) AS shader_count,
                   coalesce(json_extract(v.bundle,'$.pack_tags'),'[]') AS pack_tags
            FROM posts p JOIN pack_versions v ON v.id=(
                SELECT id FROM pack_versions WHERE pid=p.id ORDER BY rev DESC LIMIT 1
            ) WHERE p.id IN ({marks})""",
        ids,
    ):
        result[row["pid"]] = {
            "id": row["id"],
            "revision": row["rev"],
            "version_name": row["version_name"],
            "count": row["mod_count"],
            "shader_count": row["shader_count"],
            "pack_tags": json.loads(row["pack_tags"]),
        }
    return result


def summary(c, pid):
    return summaries(c, (pid,)).get(pid)


def initialize(c):
    schema(c, "published_packs", 1, """
        CREATE TABLE IF NOT EXISTS pack_versions (
            id INTEGER PRIMARY KEY,pid INTEGER NOT NULL REFERENCES posts(id) ON DELETE CASCADE,
            rev INTEGER NOT NULL,digest TEXT NOT NULL,pins TEXT NOT NULL,stamp TEXT NOT NULL,
            parent_vid INTEGER REFERENCES pack_versions(id) ON DELETE SET NULL,
            bundle TEXT NOT NULL DEFAULT '{}',
            UNIQUE(pid,rev));
        CREATE TABLE IF NOT EXISTS pack_trials (
            vid INTEGER REFERENCES pack_versions(id) ON DELETE CASCADE,uid INTEGER REFERENCES users(id) ON DELETE CASCADE,
            outcome TEXT NOT NULL,note TEXT NOT NULL,evidence_pid INTEGER REFERENCES posts(id) ON DELETE SET NULL,
            stamp TEXT NOT NULL, PRIMARY KEY(vid,uid));
        """)
    with migration(c, "published_packs", 2) as apply:
        if not apply:
            return
        columns = {r["name"] for r in c.execute("PRAGMA table_info(pack_versions)")}
        if "version_name" not in columns:
            c.execute("ALTER TABLE pack_versions ADD COLUMN version_name TEXT NOT NULL DEFAULT ''")
        if "parent_vid" not in columns:
            c.execute(
                "ALTER TABLE pack_versions ADD COLUMN parent_vid INTEGER REFERENCES pack_versions(id) ON DELETE SET NULL"
            )
        if "bundle" not in columns:
            c.execute("ALTER TABLE pack_versions ADD COLUMN bundle TEXT NOT NULL DEFAULT '{}'")
            c.execute("""UPDATE pack_versions AS v SET parent_vid=(
                         SELECT prev.id FROM pack_versions prev WHERE prev.pid=v.pid AND prev.rev=v.rev-1)
                         WHERE v.rev>1 AND v.parent_vid IS NULL""")
        c.execute("CREATE INDEX IF NOT EXISTS idx_pack_parent ON pack_versions(parent_vid)")


def install(app, db, current, get_post):
    with db.connect() as c:
        initialize(c)

    def version(c, pid, vid, u):
        post = get_post(c, pid, u)
        v = c.execute("SELECT * FROM pack_versions WHERE pid=? AND id=?", (pid, vid)).fetchone()
        if not v:
            raise HTTPException(404, "此整包版本不存在")
        return post, v

    def post_title(post, limit):
        name = post["title"] or post["content"] or "整合包"
        return name.splitlines()[0][:limit]

    def copy_of(c, uid, vid):
        return c.execute(
            """SELECT p.* FROM post_pack_copies x JOIN pack_presets p ON p.id=x.preset_id
                            WHERE x.uid=? AND x.vid=? AND p.uid=x.uid""",
            (uid, vid),
        ).fetchone()

    def components(data, keys, pins):
        return [
            {
                "slug": key,
                "title": data[pins][key].get("title") or key,
                "version": data[pins][key].get("version", ""),
            }
            for key in data[keys]
        ]

    @app.get("/api/posts/{pid}/packs/{vid}/tree")
    def tree(pid: int, vid: int, u=Depends(current)):
        """Return only the connected, readable branch of this particular version."""
        with db.connect() as c:
            c.execute("BEGIN")
            post, root = version(c, pid, vid, u)
            posts = {pid: post}
            authors = {}

            def readable(row):
                key = row["pid"]
                if key not in posts:
                    try:
                        posts[key] = get_post(c, key, u)
                    except HTTPException as exc:
                        if exc.status_code not in (403, 404):
                            raise
                        posts[key] = None
                return posts[key] is not None

            seen = {vid}
            while root["parent_vid"] and root["parent_vid"] not in seen:
                parent = c.execute(
                    "SELECT id,pid,rev,version_name,parent_vid FROM pack_versions WHERE id=?",
                    (root["parent_vid"],),
                ).fetchone()
                if not parent or not readable(parent):
                    break
                root = parent
                seen.add(root["id"])

            seen.clear()
            nodes, pending = [], [(root, None, 0)]
            while pending:
                row, parent, depth = pending.pop()
                if row["id"] in seen or not readable(row):
                    continue
                seen.add(row["id"])
                entry = posts[row["pid"]]
                author_id = entry["user_id"]
                if author_id not in authors:
                    authors[author_id] = c.execute(
                        "SELECT nickname FROM users WHERE id=?", (author_id,)
                    ).fetchone()[0]
                nodes.append(
                    {
                        "id": row["id"],
                        "pid": row["pid"],
                        "rev": row["rev"],
                        "version_name": row["version_name"],
                        "parent_vid": parent,
                        "depth": depth,
                        "author": authors[author_id],
                        "title": post_title(entry, 48),
                    }
                )
                children = c.execute(
                    "SELECT id,pid,rev,version_name,parent_vid FROM pack_versions WHERE parent_vid=? ORDER BY id DESC",
                    (row["id"],),
                )
                pending.extend((child, row["id"], depth + 1) for child in children)
            return {"nodes": nodes, "root_id": root["id"], "current_id": vid}

    def comparison_summary(c, row, post_row, pins):
        totals = dict(
            c.execute(
                "SELECT outcome,count(*) FROM pack_trials WHERE vid=? GROUP BY outcome", (row["id"],)
            ).fetchall()
        )
        ok_cnt = int(totals.get("成功", 0))
        fail_cnt = int(totals.get("异常", 0)) + int(totals.get("未启动", 0))
        total_cnt = ok_cnt + fail_cnt
        pass_rate = round(100 * ok_cnt / total_cnt) if total_cnt else None
        author = c.execute("SELECT nickname FROM users WHERE id=?", (post_row["user_id"],)).fetchone()[0]
        return {
            "id": row["id"],
            "pid": row["pid"],
            "rev": row["rev"],
            "version_name": row["version_name"],
            "author": author,
            "title": post_title(post_row, 36),
            "mod_count": len(pins),
            "mods": [{"slug": k, "title": m["title"], "version": m["version"]} for k, m in pins.items()],
            "trials": {"success": ok_cnt, "fail": fail_cnt, "total": total_cnt, "pass_rate": pass_rate},
            "stamp": row["stamp"],
        }

    @app.get("/api/posts/{pid}/packs/{vid}")
    def details(pid: int, vid: int, u=Depends(current)):
        with db.connect() as c:
            post, v = version(c, pid, vid, u)
            versions = [
                dict(x)
                for x in c.execute(
                    "SELECT id,rev,version_name,stamp FROM pack_versions WHERE pid=? ORDER BY rev DESC",
                    (pid,),
                )
            ]
            trials = []
            for r in c.execute(
                """SELECT t.*,u.nickname FROM pack_trials t JOIN users u ON u.id=t.uid
                                  WHERE vid=? ORDER BY stamp DESC LIMIT 60""",
                (vid,),
            ):
                evidence = None
                if r["evidence_pid"]:
                    try:
                        linked = get_post(c, r["evidence_pid"], u)
                        if linked["visibility"] == "public" and not linked["hidden"]:
                            files = [
                                dict(id=m[0], kind=m[1], url=f"/api/media/{m[0]}")
                                for m in c.execute(
                                    "SELECT id,kind FROM media WHERE post_id=? ORDER BY id LIMIT 3",
                                    (linked["id"],),
                                )
                            ]
                            if files:
                                evidence = {"post_id": linked["id"], "media": files}
                    except HTTPException:
                        pass
                trials.append(
                    {
                        "nickname": r["nickname"],
                        "outcome": r["outcome"],
                        "note": r["note"],
                        "stamp": r["stamp"],
                        "evidence": evidence,
                    }
                )
            totals = dict(
                c.execute(
                    "SELECT outcome,count(*) FROM pack_trials WHERE vid=? GROUP BY outcome", (vid,)
                ).fetchall()
            )
            data = snapshot(v)
            saved = copy_of(c, u["id"], vid)
            return {
                "id": vid,
                "revision": v["rev"],
                "version_name": v["version_name"],
                "versions": versions,
                "can_update": post["user_id"] == u["id"] and versions[0]["id"] == vid and not post["hidden"],
                "saved": saved["name"] if saved else None,
                "mods": components(data, "mods", "pins"),
                "shaders": components(data, "shaders", "shader_pins"),
                "pack_tags": data["pack_tags"],
                "locks": data["locks"],
                "totals": totals,
                "trials": trials,
                "title": post_title(post, 60),
            }

    @app.get("/api/packs/compare")
    def compare_versions(a: int, b: int, u=Depends(current)):
        with db.connect() as c:
            ra = c.execute("SELECT * FROM pack_versions WHERE id=?", (a,)).fetchone()
            rb = c.execute("SELECT * FROM pack_versions WHERE id=?", (b,)).fetchone()
            if not ra or not rb:
                raise HTTPException(404, "对比的整包版本不存在")
            pa = get_post(c, ra["pid"], u)
            pb = get_post(c, rb["pid"], u)
            pins_a = json.loads(ra["pins"])
            pins_b = json.loads(rb["pins"])

            def shaders(row):
                data = snapshot(row)
                return {m["slug"]: m for m in components(data, "shaders", "shader_pins")}

            shaders_a, shaders_b = shaders(ra), shaders(rb)
            only_a = [
                {"slug": k, "title": m["title"], "version": m["version"]}
                for k, m in pins_a.items()
                if k not in pins_b
            ]
            only_b = [
                {"slug": k, "title": m["title"], "version": m["version"]}
                for k, m in pins_b.items()
                if k not in pins_a
            ]
            common = [
                {"slug": k, "title": m["title"], "version": m["version"]}
                for k, m in pins_a.items()
                if k in pins_b
            ]
            version_diffs = [
                {
                    "slug": k,
                    "title": pins_a[k]["title"],
                    "version_a": pins_a[k]["version"],
                    "version_b": pins_b[k]["version"],
                }
                for k in pins_a
                if k in pins_b and pins_a[k].get("version") != pins_b[k].get("version")
            ]
            return {
                "a": comparison_summary(c, ra, pa, pins_a),
                "b": comparison_summary(c, rb, pb, pins_b),
                "only_a": only_a,
                "only_b": only_b,
                "common": common,
                "version_diffs": version_diffs,
                "shaders_a": [m for k, m in shaders_a.items() if k not in shaders_b],
                "shaders_b": [m for k, m in shaders_b.items() if k not in shaders_a],
            }

    @app.post("/api/posts/{pid}/packs/{vid}/derive", include_in_schema=False)
    @app.post("/api/posts/{pid}/packs/{vid}/preset")
    def copy_preset(pid: int, vid: int, u=Depends(current)):
        with db.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            post, v = version(c, pid, vid, u)
            source = {"version_id": vid, "post_id": pid, "version_stamp": v["stamp"]}
            saved = copy_of(c, u["id"], vid)
            if saved:
                return {**pack_presets.row_to_item(saved), "source": source}
            suffix = " · " + (v["version_name"] or f"v{v['rev']}")
            name = post_title(post, 40 - len(suffix)) + suffix
            author = c.execute("SELECT nickname FROM users WHERE id=?", (post["user_id"],)).fetchone()[0]
            data = {**snapshot(v), "source": source}
            result = pack_presets.store_copy(c, u["id"], name, f"来自 {author} 的整合包", data)
            c.execute(
                "INSERT INTO post_pack_copies(vid,uid,preset_id) VALUES(?,?,?)", (vid, u["id"], result["id"])
            )
            return {**result, "source": source}

    @app.post("/api/posts/{pid}/packs/{vid}/trials")
    def submit_trial(pid: int, vid: int, b: Trial, u=Depends(current)):
        with db.connect() as c:
            version(c, pid, vid, u)
            note = b.note.strip()
            if not note:
                raise HTTPException(422, "请填写实测环境或现象")
            note = filter_text(c, note)
            if b.evidence_post_id:
                p = get_post(c, b.evidence_post_id, u)
                if (
                    p["user_id"] != u["id"]
                    or p["visibility"] != "public"
                    or p["hidden"]
                    or not c.execute("SELECT 1 FROM media WHERE post_id=?", (p["id"],)).fetchone()
                ):
                    raise HTTPException(422, "证据必须是自己的公开、未下架图文或视频帖子")
            c.execute(
                "INSERT OR REPLACE INTO pack_trials VALUES(?,?,?,?,?,?)",
                (vid, u["id"], b.outcome, note, b.evidence_post_id, now()),
            )
            return {"ok": True}
