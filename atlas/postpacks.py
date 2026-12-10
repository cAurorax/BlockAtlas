"""Immutable versions of a published loadout and field evidence for one version."""
import hashlib
import json
from typing import Literal

from fastapi import Depends, HTTPException
from pydantic import BaseModel, Field

from backend.security import now


class Trial(BaseModel):
    outcome: Literal["成功", "异常", "未启动"]
    note: str = Field(min_length=1, max_length=500)
    evidence_post_id: int | None = None


def packed_draft(draft):
    keys = ("mods", "locks", "origin", "pins", "messages", "shaders", "shader_pins")
    result = {k: draft[k] for k in keys if k in draft}
    result.setdefault("shaders", [])
    result.setdefault("shader_pins", {})
    return result


def with_diff(draft):
    source = draft.get("origin", {}).get("mods", ["fabric-api", "sodium"])
    return {**draft, "diff": {"added": [k for k in draft["mods"] if k not in source],
                               "removed": [k for k in source if k not in draft["mods"]]}}


def publish(c, pid, draft, catalog, parent_vid=None):
    keys = draft["mods"]
    if not keys:
        raise HTTPException(422, "草稿为空，不能发布整包")
    mods = {k: draft.get("pins", {}).get(k, catalog[k]) for k in keys}
    raw = json.dumps(mods, ensure_ascii=False, sort_keys=True)
    sig = hashlib.sha256(raw.encode()).hexdigest()
    last = c.execute("SELECT id,digest FROM pack_versions WHERE pid=? ORDER BY id DESC LIMIT 1",(pid,)).fetchone()
    if last and last["digest"] == sig:
        return last["id"]
    effective_parent = parent_vid if parent_vid is not None else (draft.get("origin") or {}).get("version_id")
    if effective_parent is None and last:
        effective_parent = last["id"]
    if effective_parent is not None:
        exists = c.execute("SELECT 1 FROM pack_versions WHERE id=?", (effective_parent,)).fetchone()
        if not exists:
            effective_parent = None
    revision = c.execute("SELECT coalesce(max(rev),0)+1 FROM pack_versions WHERE pid=?", (pid,)).fetchone()[0]
    return c.execute("INSERT INTO pack_versions(pid,rev,digest,pins,stamp,parent_vid) VALUES(?,?,?,?,?,?)",
                     (pid,revision,sig,raw,now(),effective_parent)).lastrowid


def summary(c, pid):
    v = c.execute("SELECT id,rev,pins FROM pack_versions WHERE pid=? ORDER BY rev DESC LIMIT 1",(pid,)).fetchone()
    return None if not v else {"id":v["id"],"revision":v["rev"],"count":len(json.loads(v["pins"]))}


def seed_examples(c, catalog):
    """Only attach to authored demo fixtures, never to arbitrary user posts."""
    def _find_post(username, prefix):
        return c.execute(
            """SELECT p.id, l.slug FROM posts p
               LEFT JOIN links l ON p.id=l.pid
               JOIN users u ON u.id=p.user_id
               WHERE u.username=? AND p.content LIKE ?""",
            (username, prefix),
        ).fetchone()

    alice_row = _find_post("alice", "水下光照对比%")
    bob_row = _find_post("bob", "林场日志｜一斧伐倒整棵树%")
    carol_jei = _find_post("carol", "工作台旁的配方手册%")
    carol_coop = _find_post("carol", "周末联机：%")

    alice_vid = None
    if alice_row and "sodium" in catalog:
        existing = summary(c, alice_row["id"])
        alice_vid = existing["id"] if existing else publish(c, alice_row["id"], {"mods": ["fabric-api", "sodium"]}, catalog)

    bob_vid = None
    if bob_row and (bob_row["slug"] in catalog):
        existing = summary(c, bob_row["id"])
        bob_vid = existing["id"] if existing else publish(
            c, bob_row["id"], {"mods": list(dict.fromkeys(["fabric-api", "sodium", bob_row["slug"]]))}, catalog, parent_vid=alice_vid
        )

    if carol_jei and (carol_jei["slug"] in catalog) and not summary(c, carol_jei["id"]):
        publish(
            c, carol_jei["id"], {"mods": list(dict.fromkeys(["fabric-api", "sodium", carol_jei["slug"]]))}, catalog, parent_vid=alice_vid
        )

    if carol_coop and (carol_coop["slug"] in catalog) and not summary(c, carol_coop["id"]):
        publish(
            c, carol_coop["id"], {"mods": list(dict.fromkeys(["fabric-api", "sodium", "fallingtree", carol_coop["slug"]]))}, catalog, parent_vid=bob_vid
        )

    if not c.execute("SELECT 1 FROM pack_trials LIMIT 1").fetchone():
        users = {r["username"]: r["id"] for r in c.execute("SELECT id,username FROM users WHERE username IN ('alice','bob','carol')")}
        if alice_vid and "bob" in users:
            c.execute("INSERT OR IGNORE INTO pack_trials VALUES(?,?,?,?,?,?)", (alice_vid, users["bob"], "成功", "基础帧率稳定，适合作为底层模板", None, now()))
        if bob_vid and "carol" in users:
            c.execute("INSERT OR IGNORE INTO pack_trials VALUES(?,?,?,?,?,?)", (bob_vid, users["carol"], "成功", "连锁伐木配合 Sodium 流畅运行", None, now()))


def install(app, db, current, get_post, catalog, draft):
    with db.connect() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS pack_versions (
            id INTEGER PRIMARY KEY,pid INTEGER NOT NULL REFERENCES posts(id) ON DELETE CASCADE,
            rev INTEGER NOT NULL,digest TEXT NOT NULL,pins TEXT NOT NULL,stamp TEXT NOT NULL,
            parent_vid INTEGER REFERENCES pack_versions(id) ON DELETE SET NULL,UNIQUE(pid,rev));
        CREATE TABLE IF NOT EXISTS pack_trials (
            vid INTEGER REFERENCES pack_versions(id) ON DELETE CASCADE,uid INTEGER REFERENCES users(id) ON DELETE CASCADE,
            outcome TEXT NOT NULL,note TEXT NOT NULL,evidence_pid INTEGER REFERENCES posts(id) ON DELETE SET NULL,
            stamp TEXT NOT NULL, PRIMARY KEY(vid,uid));
        """)
        cols = {r["name"] for r in c.execute("PRAGMA table_info(pack_versions)")}
        if "parent_vid" not in cols:
            c.execute("ALTER TABLE pack_versions ADD COLUMN parent_vid INTEGER REFERENCES pack_versions(id) ON DELETE SET NULL")
        seed_examples(c,catalog(c))

    def version(c,pid,vid,u):
        post=get_post(c,pid,u)
        v=c.execute("SELECT * FROM pack_versions WHERE pid=? AND id=?",(pid,vid)).fetchone()
        if not v: raise HTTPException(404,"此整包版本不存在")
        return post,v

    def _node_record(c, row, post_row, parent_pins=None):
        pins = json.loads(row["pins"])
        totals = dict(c.execute("SELECT outcome,count(*) FROM pack_trials WHERE vid=? GROUP BY outcome", (row["id"],)).fetchall())
        ok_cnt = int(totals.get("成功", 0))
        fail_cnt = int(totals.get("异常", 0)) + int(totals.get("未启动", 0))
        total_cnt = ok_cnt + fail_cnt
        pass_rate = round(100 * ok_cnt / total_cnt) if total_cnt else None
        if parent_pins is not None:
            added = [m["title"] for k, m in pins.items() if k not in parent_pins]
            removed = [m["title"] for k, m in parent_pins.items() if k not in pins]
        else:
            added, removed = [], []
        author = row["nickname"] if "nickname" in row.keys() else c.execute("SELECT nickname FROM users WHERE id=?", (post_row["user_id"],)).fetchone()[0]
        return {
            "id": row["id"],
            "pid": row["pid"],
            "rev": row["rev"],
            "parent_vid": row["parent_vid"],
            "author": author,
            "title": (post_row["content"].splitlines()[0][:36] if post_row["content"] else "整合包"),
            "mod_count": len(pins),
            "mods": [{"slug": k, "title": m["title"], "version": m["version"]} for k, m in pins.items()],
            "diff_from_parent": {"added": added, "removed": removed},
            "trials": {"success": ok_cnt, "fail": fail_cnt, "total": total_cnt, "pass_rate": pass_rate},
            "stamp": row["stamp"],
        }

    def _collect_tree(c, start_vid, u):
        all_rows = {
            r["id"]: r
            for r in c.execute(
                """SELECT pv.*, p.user_id, p.content, p.visibility, p.hidden, u.nickname
                   FROM pack_versions pv
                   JOIN posts p ON p.id = pv.pid
                   JOIN users u ON u.id = p.user_id"""
            )
        }
        if start_vid not in all_rows:
            return None
        # Walk up to root with cycle guard
        cur = start_vid
        seen = set()
        while cur in all_rows and all_rows[cur]["parent_vid"] in all_rows and all_rows[cur]["parent_vid"] not in seen:
            seen.add(cur)
            cur = all_rows[cur]["parent_vid"]
        root_id = cur

        # BFS down from root
        children_map: dict[int, list[int]] = {}
        for vid_k, r in all_rows.items():
            pvid = r["parent_vid"]
            if pvid is not None and pvid in all_rows:
                children_map.setdefault(pvid, []).append(vid_k)

        ordered_ids: list[int] = []
        queue = [root_id]
        visited = set()
        while queue:
            nid = queue.pop(0)
            if nid in visited or nid not in all_rows:
                continue
            visited.add(nid)
            ordered_ids.append(nid)
            queue.extend(sorted(children_map.get(nid, [])))

        # Filter to visible posts and re-parent across hidden ancestors
        visible_posts: dict[int, dict] = {}
        for nid in ordered_ids:
            try:
                visible_posts[nid] = get_post(c, all_rows[nid]["pid"], u)
            except HTTPException:
                continue
        if not visible_posts:
            return None

        nodes: list[dict] = []
        pins_cache = {nid: json.loads(all_rows[nid]["pins"]) for nid in visible_posts}
        for nid in ordered_ids:
            if nid not in visible_posts:
                continue
            row = all_rows[nid]
            # Find nearest visible ancestor
            pvid = row["parent_vid"]
            guard = set()
            while pvid is not None and pvid not in visible_posts and pvid in all_rows and pvid not in guard:
                guard.add(pvid)
                pvid = all_rows[pvid]["parent_vid"]
            if pvid not in visible_posts:
                pvid = None
            node = _node_record(c, row, visible_posts[nid], pins_cache[pvid] if pvid else None)
            node["parent_vid"] = pvid
            nodes.append(node)

        return {"root_id": nodes[0]["id"], "total_nodes": len(nodes), "nodes": nodes}

    @app.get('/api/posts/{pid}/packs/{vid}')
    def details(pid:int,vid:int,u=Depends(current)):
        with db.connect() as c:
            post,v=version(c,pid,vid,u)
            versions=[dict(x) for x in c.execute("SELECT id,rev,stamp FROM pack_versions WHERE pid=? ORDER BY rev DESC",(pid,))]
            trials=[]
            for r in c.execute("""SELECT t.*,u.nickname FROM pack_trials t JOIN users u ON u.id=t.uid
                                  WHERE vid=? ORDER BY stamp DESC LIMIT 60""",(vid,)):
                evidence=None
                if r["evidence_pid"]:
                    try:
                        linked=get_post(c,r["evidence_pid"],u)
                        if linked["visibility"]=="public" and not linked["hidden"]:
                            files=[dict(id=m[0],kind=m[1],url=f"/api/media/{m[0]}") for m in c.execute("SELECT id,kind FROM media WHERE post_id=? ORDER BY id LIMIT 3",(linked["id"],))]
                            if files:evidence={"post_id":linked["id"],"media":files}
                    except HTTPException:
                        pass
                trials.append({"nickname":r["nickname"],"outcome":r["outcome"],"note":r["note"],"stamp":r["stamp"],"evidence":evidence})
            totals=dict(c.execute("SELECT outcome,count(*) FROM pack_trials WHERE vid=? GROUP BY outcome",(vid,)).fetchall())
            return {"id":vid,"revision":v["rev"],"parent_vid":v["parent_vid"],"versions":versions,"mods":[{"slug":k,"title":m["title"],"version":m["version"]} for k,m in json.loads(v["pins"]).items()],
                    "totals":totals,"trials":trials,"title":post["content"].splitlines()[0][:60] if post["content"] else "整合包"}

    @app.get('/api/posts/{pid}/packs/{vid}/tree')
    def pack_tree(pid:int,vid:int,u=Depends(current)):
        with db.connect() as c:
            version(c,pid,vid,u)
            tree=_collect_tree(c,vid,u)
            if not tree:
                raise HTTPException(404,"未找到演化记录")
            return {**tree,"current_id":vid}

    @app.get('/api/packs/tree')
    def community_trees(u=Depends(current)):
        with db.connect() as c:
            all_ids=[r[0] for r in c.execute("SELECT id FROM pack_versions ORDER BY id ASC")]
            seen_nodes:set[int]=set()
            trees:list[dict]=[]
            for vid_k in all_ids:
                if vid_k in seen_nodes:
                    continue
                tree=_collect_tree(c,vid_k,u)
                if not tree:
                    continue
                for n in tree["nodes"]:
                    seen_nodes.add(n["id"])
                trees.append(tree)
            trees.sort(key=lambda t:(t["total_nodes"],t["root_id"]),reverse=True)
            return {"trees":trees[:12]}

    @app.get('/api/packs/compare')
    def compare_versions(a:int,b:int,u=Depends(current)):
        with db.connect() as c:
            ra=c.execute("SELECT * FROM pack_versions WHERE id=?",(a,)).fetchone()
            rb=c.execute("SELECT * FROM pack_versions WHERE id=?",(b,)).fetchone()
            if not ra or not rb:
                raise HTTPException(404,"对比的整包版本不存在")
            pa=get_post(c,ra["pid"],u)
            pb=get_post(c,rb["pid"],u)
            pins_a=json.loads(ra["pins"])
            pins_b=json.loads(rb["pins"])
            only_a=[{"slug":k,"title":m["title"],"version":m["version"]} for k,m in pins_a.items() if k not in pins_b]
            only_b=[{"slug":k,"title":m["title"],"version":m["version"]} for k,m in pins_b.items() if k not in pins_a]
            common=[{"slug":k,"title":m["title"],"version":m["version"]} for k,m in pins_a.items() if k in pins_b]
            version_diffs=[
                {"slug":k,"title":pins_a[k]["title"],"version_a":pins_a[k]["version"],"version_b":pins_b[k]["version"]}
                for k in pins_a if k in pins_b and pins_a[k].get("version")!=pins_b[k].get("version")
            ]
            return {
                "a":_node_record(c,ra,pa),
                "b":_node_record(c,rb,pb),
                "only_a":only_a,
                "only_b":only_b,
                "common":common,
                "version_diffs":version_diffs,
            }

    @app.post('/api/posts/{pid}/packs/{vid}/derive')
    def derive(pid:int,vid:int,u=Depends(current)):
        with db.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            post,v=version(c,pid,vid,u);old=draft(c,u);pins=json.loads(v["pins"])
            label=(post["content"].splitlines()[0][:48] if post["content"] else "整合包")+f" · v{v['rev']}"
            s={"mods":list(pins),"locks":[],"pins":pins,"history":[packed_draft(old)],"messages":[],
               "origin":{"label":label,"post_id":pid,"version_id":vid,"mods":list(pins)},"last":"已派生："+label}
            c.execute("INSERT OR REPLACE INTO drafts VALUES(?,?)",(u["id"],json.dumps(s)))
            return with_diff(s)

    @app.post('/api/posts/{pid}/packs/{vid}/trials')
    def submit_trial(pid:int,vid:int,b:Trial,u=Depends(current)):
        with db.connect() as c:
            version(c,pid,vid,u)
            note=b.note.strip()
            if not note:raise HTTPException(422,"请填写实测环境或现象")
            for w, in c.execute("SELECT word FROM sensitive_words"):note=note.replace(w,"*"*len(w))
            if b.evidence_post_id:
                p=get_post(c,b.evidence_post_id,u)
                if p["user_id"]!=u["id"] or p["visibility"]!="public" or p["hidden"] or not c.execute("SELECT 1 FROM media WHERE post_id=?",(p["id"],)).fetchone():
                    raise HTTPException(422,"证据必须是自己的公开、未下架图文或视频帖子")
            c.execute("INSERT OR REPLACE INTO pack_trials VALUES(?,?,?,?,?,?)",(vid,u["id"],b.outcome,note,b.evidence_post_id,now()))
            return {"ok":True}

