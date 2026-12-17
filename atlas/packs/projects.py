"""Private, account-scoped pack projects. Only explicit releases cross into the feed."""
import hashlib
import json
from collections import deque
from datetime import datetime, timezone
from typing import Annotated

from fastapi import Depends, HTTPException
from pydantic import BaseModel, Field, StringConstraints

from atlas.ai.tools import plans as assistant_plans
from atlas.social import postpacks
from backend.database.migrations import schema

from . import merge as pack_merge
from . import presets as pack_presets
from .service import history_with, save_draft

SCHEMA = """
CREATE TABLE IF NOT EXISTS pack_projects(
    id INTEGER PRIMARY KEY, uid INTEGER NOT NULL REFERENCES users ON DELETE CASCADE,
    name TEXT NOT NULL, source TEXT NOT NULL, last_branch INTEGER, UNIQUE(uid,name));
CREATE TABLE IF NOT EXISTS pack_branches(
    id INTEGER PRIMARY KEY, project INTEGER NOT NULL REFERENCES pack_projects ON DELETE CASCADE,
    name TEXT NOT NULL, head INTEGER, stash TEXT, dirty INTEGER NOT NULL DEFAULT 0,
    UNIQUE(project,name));
CREATE TABLE IF NOT EXISTS pack_commits(
    id INTEGER PRIMARY KEY, project INTEGER NOT NULL REFERENCES pack_projects ON DELETE CASCADE,
    branch INTEGER NOT NULL REFERENCES pack_branches ON DELETE CASCADE,
    rev INTEGER NOT NULL, parent INTEGER, merged INTEGER, message TEXT NOT NULL, stamp TEXT NOT NULL,
    snapshot TEXT NOT NULL, version_name TEXT NOT NULL DEFAULT '', UNIQUE(project,rev));
CREATE TABLE IF NOT EXISTS pack_workspaces(
    uid INTEGER PRIMARY KEY REFERENCES users ON DELETE CASCADE,
    active INTEGER NOT NULL DEFAULT 0, standalone TEXT);
CREATE TABLE IF NOT EXISTS pack_publications(
    version INTEGER PRIMARY KEY REFERENCES pack_versions ON DELETE CASCADE,
    commit_id INTEGER NOT NULL REFERENCES pack_commits ON DELETE CASCADE);
CREATE INDEX IF NOT EXISTS idx_publications_commit ON pack_publications(commit_id);
"""

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]


class Edit(BaseModel):
    revision: str = Field(pattern="^[a-f0-9]{64}$")


VersionName = Annotated[str, StringConstraints(strip_whitespace=True, max_length=24)]


class VersionEdit(Edit):
    version_name: VersionName = ""


class Create(VersionEdit):
    name: Name
    from_draft: bool = True
    preset_id: int | None = None


class Fork(BaseModel):
    name: Name
    post_id: int
    version_id: int


class Switch(Edit):
    project_id: int
    branch_id: int | None = None


class Point(Edit):
    commit_id: int


class Branch(Point):
    name: Name


class Commit(VersionEdit):
    message: str = Field(min_length=1, max_length=200)


class Compare(Edit):
    before: int
    after: int


class Merge(VersionEdit):
    branch_id: int
    choices: dict[str, str] = Field(default_factory=dict)
    apply: bool = False
    message: str = Field(default="", max_length=200)


def encode(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def require(row, message="未找到该版本"):
    if row is None:
        raise HTTPException(404, message)
    return row


def clean_name(name):
    if not name.isprintable():
        raise HTTPException(422, "名称请使用可见字符")
    return name


def ancestors(c, project, start):
    """Breadth first through both parent edges, including the starting commit."""
    graph = {i: (p, m) for i, p, m in c.execute(
        "SELECT id,parent,merged FROM pack_commits WHERE project=?", (project,))}
    queue = deque([start])
    visited = set()
    while queue:
        key = queue.popleft()
        if key and key in graph and key not in visited:
            visited.add(key)
            yield key
            queue.extend(graph[key])


def publish(c, uid, pid, commit_id):
    """Never infer the requested release content from the mutable working copy."""
    row = require(c.execute(
        "SELECT c.*,p.source FROM pack_commits c JOIN pack_projects p ON p.id=c.project "
        "WHERE c.id=? AND p.uid=?", (commit_id, uid)).fetchone())
    frozen = json.loads(row["snapshot"])
    problems = pack_merge.validate(frozen)
    if problems:
        raise HTTPException(422, "无法发布，请先处理：" + "、".join(problems[:3]))
    frozen["origin"] = json.loads(row["source"])
    # New release posts can follow the nearest previously published ancestor.
    # A post update always follows that post's own latest public revision.
    releases = dict(c.execute(
        "SELECT x.commit_id,max(x.version) FROM pack_publications x "
        "JOIN pack_commits c ON x.commit_id=c.id WHERE c.project=? GROUP BY x.commit_id", (row["project"],)))
    parent = next((releases[k] for k in ancestors(c, row["project"], commit_id) if k in releases), None)
    vid = postpacks.publish(c, pid, frozen, {}, parent_vid=parent, version_name=row["version_name"])
    c.execute("INSERT OR IGNORE INTO pack_publications VALUES(?,?)", (vid, commit_id))


class Workspace:
    """A single SQLite transaction. Keep chat live, park only the pack on branch change."""

    def __init__(self, c, uid, state, freeze):
        self.c, self.uid, self.state, self.freeze = c, uid, state, freeze
        self.active = 0
        row = c.execute("SELECT active FROM pack_workspaces WHERE uid=?", (uid,)).fetchone()
        if row:
            self.active = row[0]
        self.branch = self.project = None
        if self.active:
            self.branch = require(c.execute("SELECT * FROM pack_branches WHERE id=?", (self.active,)).fetchone())
            self.project = self.get_project(self.branch["project"])

    def get_project(self, pid):
        return require(self.c.execute("SELECT * FROM pack_projects WHERE uid=? AND id=?",
                                      (self.uid, pid)).fetchone(), "找不到该项目")

    def get_branch(self, bid):
        return require(self.c.execute("SELECT * FROM pack_branches WHERE project=? AND id=?",
                                      (self.pid, bid)).fetchone(), "找不到该分支")

    @property
    def pid(self):
        if not self.project:
            raise HTTPException(422, "请先创建或切换到一个项目")
        return self.project["id"]

    def snap(self, commit_id):
        row = require(self.c.execute("SELECT snapshot FROM pack_commits WHERE project=? AND id=?",
                                     (self.pid, commit_id)).fetchone())
        return json.loads(row[0])

    def revision(self):
        # Invalidate stale operations, even a preview whose *source* branch moved.
        branches = list(map(tuple, self.c.execute(
            "SELECT b.id,b.head,k.version_name FROM pack_branches b LEFT JOIN pack_commits k ON k.id=b.head JOIN pack_projects p ON p.id=b.project "
            "WHERE p.uid=? ORDER BY b.id", (self.uid,))))
        raw = encode([self.active, branches, assistant_plans.version(self.state)])
        return hashlib.sha256(raw.encode()).hexdigest()

    def changes(self):
        if not self.active:
            return []
        return pack_merge.diff(self.snap(self.branch["head"]), self.freeze(self.state))

    def describe(self):
        c = self.c
        changes = self.changes()
        result = {
            "projects": [dict(r) for r in c.execute(
                "SELECT id,name FROM pack_projects WHERE uid=? ORDER BY id DESC", (self.uid,))],
            "presets": [dict(r) for r in c.execute(
                "SELECT id,name FROM pack_presets WHERE uid=? ORDER BY updated_at DESC,id DESC", (self.uid,))],
            "project": None, "branch": None, "branches": [], "commits": [],
            "dirty": bool(changes), "changes": changes, "revision": self.revision(),
        }
        if not self.active:
            return result
        result["project"] = {"id": self.pid, "name": self.project["name"]}
        for row in c.execute("SELECT id,name,head,dirty FROM pack_branches WHERE project=? ORDER BY id", (self.pid,)):
            branch = dict(row)
            if row["id"] == self.active:
                branch["dirty"] = bool(changes)
                result["branch"] = branch
            else:
                branch["dirty"] = bool(row["dirty"])
            result["branches"].append(branch)
        published = {}
        for row in c.execute(
            "SELECT x.commit_id, v.pid,v.rev,v.version_name,p.title FROM pack_publications x "
            "JOIN pack_commits k ON k.id=x.commit_id JOIN pack_versions v ON v.id=x.version "
            "JOIN posts p ON p.id=v.pid WHERE k.project=? AND p.user_id=? AND NOT p.hidden ORDER BY v.id DESC",
            (self.pid, self.uid)):
            published.setdefault(row["commit_id"], []).append({key: row[key] for key in ("pid", "rev", "title", "version_name")})
        for row in c.execute(
            """SELECT k.id,k.rev,k.version_name,k.branch AS branch_id,b.name AS branch,k.message,k.stamp,
                      k.parent,k.merged,json_array_length(k.snapshot,'$.mods') AS mod_count,
                      json_array_length(k.snapshot,'$.shaders') AS shader_count
               FROM pack_commits k JOIN pack_branches b ON k.branch=b.id
               WHERE k.project=? ORDER BY k.rev DESC""", (self.pid,)):
            commit = dict(row)
            commit["parents"] = [i for i in (commit.pop("parent"), commit.pop("merged")) if i]
            commit["releases"] = published.get(row["id"], [])
            result["commits"].append(commit)
        return result

    def write(self, pack):
        save_draft(self.c, self.uid, pack)

    def park(self):
        # Stash only branch data, never duplicate a chat transcript into a project.
        saved = assistant_plans.state(self.state)
        saved.update(self.freeze(self.state))
        if self.active:
            self.c.execute("UPDATE pack_branches SET stash=?,dirty=? WHERE id=?",
                           (encode(saved), bool(self.changes()), self.active))
        else:
            self.c.execute("INSERT OR REPLACE INTO pack_workspaces VALUES(?,0,?)", (self.uid, encode(saved)))

    def prepare(self, branch, content, last, history=None):
        project = self.get_project(branch["project"])
        base = self.snap(branch["head"])
        origin = {**json.loads(project["source"]), "mods": base["mods"], "branch_id": branch["id"],
                  "commit_id": branch["head"], "label": project["name"] + " · " + branch["name"]}
        return {**content, "origin": origin, "history": history or [], "last": last}

    def switch(self, pid, bid=None):
        if pid:
            project = self.get_project(pid)
            bid = bid or project["last_branch"]
            target = require(self.c.execute("SELECT * FROM pack_branches WHERE project=? AND id=?",
                                            (pid, bid)).fetchone(), "找不到该分支")
        elif bid:
            raise HTTPException(422, "独立草稿没有分支")
        else:
            bid = 0
        if self.active == bid:
            return
        self.park()
        if pid:
            self.project = project
            if target["stash"]:
                pack = json.loads(target["stash"])
            else:
                pack = self.prepare(target, self.snap(target["head"]), "已切换到 " + target["name"])
            self.c.execute("UPDATE pack_projects SET last_branch=? WHERE id=?", (bid, pid))
            self.c.execute("UPDATE pack_branches SET stash=NULL,dirty=0 WHERE id=?", (bid,))
        else:
            row = self.c.execute("SELECT standalone FROM pack_workspaces WHERE uid=?", (self.uid,)).fetchone()
            pack = json.loads(row[0])
        self.c.execute("UPDATE pack_workspaces SET active=? WHERE uid=?", (bid, self.uid))
        self.write(pack)

    def add_branch(self, pid, name, head):
        if self.c.execute("SELECT 1 FROM pack_branches WHERE project=? AND name=?", (pid, name)).fetchone():
            raise HTTPException(422, "这个项目已有同名分支")
        return self.c.execute("INSERT INTO pack_branches(project,name,head) VALUES(?,?,?)",
                              (pid, clean_name(name), head)).lastrowid

    def record(self, pid, bid, message, frozen, parent=None, merged=None, version_name=""):
        rev = self.c.execute("SELECT coalesce(max(rev),0)+1 FROM pack_commits WHERE project=?", (pid,)).fetchone()[0]
        stamp = datetime.now(timezone.utc).isoformat(timespec="milliseconds")
        cid = self.c.execute(
            "INSERT INTO pack_commits(project,branch,rev,parent,merged,message,stamp,snapshot,version_name) VALUES(?,?,?,?,?,?,?,?,?)",
            (pid, bid, rev, parent, merged, message, stamp, encode(frozen), clean_name(version_name) if version_name else "")).lastrowid
        self.c.execute("UPDATE pack_branches SET head=? WHERE id=? AND project=?", (cid, bid, pid))
        return rev

    def create(self, name, content, source=None, version_name=""):
        if self.c.execute("SELECT 1 FROM pack_projects WHERE uid=? AND name=?", (self.uid, name)).fetchone():
            raise HTTPException(422, "已有同名项目，请换个名称")
        origin = {k: source[k] for k in ("version_id", "post_id", "version_stamp") if source and k in source}
        pid = self.c.execute("INSERT INTO pack_projects(uid,name,source) VALUES(?,?,?)",
                             (self.uid, clean_name(name), encode(origin))).lastrowid
        bid = self.add_branch(pid, "主分支", None)
        snapshot = self.freeze(content)
        problems = pack_merge.validate(snapshot)
        if problems:
            raise HTTPException(422, problems[0])
        self.record(pid, bid, "创建项目", snapshot, version_name=version_name)
        self.switch(pid, bid)
        return pid

    def commit(self, message, snapshot, merged=None, version_name=""):
        if not message.strip():
            raise HTTPException(422, "请填写更新说明")
        problems = pack_merge.validate(snapshot)
        if problems:
            raise HTTPException(422, problems[0])
        rev = self.record(self.pid, self.active, message.strip(), snapshot, self.branch["head"], merged, version_name)
        # Commits are now the durable history. Undo stays inside the new working copy.
        self.write(self.prepare(self.get_branch(self.active), snapshot, f"已提交 {version_name or f'v{rev}'} · {message.strip()}"))

    def merge(self, body):
        other = self.get_branch(body.branch_id)
        if self.active == other["id"]:
            raise HTTPException(422, "请选择另一个分支")
        if self.changes():
            raise HTTPException(409, "请先提交当前分支的修改")
        a, b = self.branch["head"], other["head"]
        ours = set(ancestors(self.c, self.pid, a))
        if b in ours:
            raise HTTPException(422, "当前分支已包含该分支的所有提交")
        common = ours.intersection(ancestors(self.c, self.pid, b))
        if not common:
            raise HTTPException(422, "两个分支没有共同版本")
        # A newer common ancestor subsumes all its own parents. Never guess a base
        # for a criss-cross merge with several incomparable common ancestors.
        base = max(common)
        if common.difference(ancestors(self.c, self.pid, base)):
            raise HTTPException(422, "存在多个并列的共同版本，请对比后手动整合")
        current = self.snap(a)
        result = pack_merge.merge(self.snap(base), current, self.snap(b), body.choices)
        candidate = result.pop("snapshot")
        if not body.apply:
            return {**result, "changes": pack_merge.diff(current, candidate), "base": base}
        if result["conflicts"]:
            raise HTTPException(422, "请先选择冲突项要保留的版本")
        if result["errors"]:
            raise HTTPException(422, "、".join(result["errors"][:3]))
        self.commit(body.message.strip() or "合并 " + other["name"], candidate, merged=b, version_name=body.version_name)


def install(app, db, current, draft, allmods, get_post):
    from contextlib import contextmanager

    with db.connect() as c:
        schema(c, "pack_projects", 1, SCHEMA)

    def workspace(c, user):
        uid = user["id"]

        def freeze(state):
            if not state.get("mods") and not state.get("shaders"):
                return {"mods": [], "shaders": [], "pins": {}, "shader_pins": {},
                        "pack_tags": state.get("pack_tags", []), "locks": []}
            return pack_presets.snapshot_data(state, allmods(c), app.state.shader_catalog(c, uid), strict=False)

        return Workspace(c, uid, draft(c, user), freeze)

    @contextmanager
    def transaction(user, body=None, write=True):
        with db.connect() as c:
            c.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            ws = workspace(c, user)
            if body and body.revision != ws.revision():
                raise HTTPException(409, "项目或草稿已经变化，请刷新后重试")
            yield ws

    root = "/api/pack/projects"

    @app.get(root)
    def projects(u=Depends(current)):
        with transaction(u, write=False) as ws:
            return ws.describe()

    @app.post(root + "/create")
    def create(b: Create, u=Depends(current)):
        with transaction(u, b) as ws:
            if b.preset_id is not None:
                row = require(ws.c.execute("SELECT data FROM pack_presets WHERE uid=? AND id=?",
                                           (ws.uid, b.preset_id)).fetchone(), "找不到该方案")
                content = json.loads(row[0])
                source = content.get("source")
            else:
                content = ws.state if b.from_draft else {}
                source = content.get("origin")
            ws.create(b.name, content, source, b.version_name)
            return workspace(ws.c, u).describe()

    @app.post(root + "/fork")
    def fork(b: Fork, u=Depends(current)):
        with transaction(u) as ws:
            post = get_post(ws.c, b.post_id, u)
            if post["hidden"]:
                raise HTTPException(404, "该整合包已不可见")
            row = require(ws.c.execute("SELECT * FROM pack_versions WHERE id=? AND pid=?",
                                       (b.version_id, b.post_id)).fetchone())
            pid = ws.create(b.name, postpacks.snapshot(row), {
                "version_id": b.version_id, "post_id": b.post_id, "version_stamp": row["stamp"]})
            return {"id": pid, "name": b.name}

    @app.post(root + "/switch")
    def switch(b: Switch, u=Depends(current)):
        with transaction(u, b) as ws:
            ws.switch(b.project_id, b.branch_id)
            return workspace(ws.c, u).describe()

    @app.post(root + "/branch")
    def branch(b: Branch, u=Depends(current)):
        with transaction(u, b) as ws:
            ws.snap(b.commit_id)
            ws.switch(ws.pid, ws.add_branch(ws.pid, b.name, b.commit_id))
            return workspace(ws.c, u).describe()

    @app.post(root + "/rename")
    def rename(b: VersionEdit, u=Depends(current)):
        with transaction(u, b) as ws:
            if not ws.active:
                raise HTTPException(422, "请先选择项目")
            ws.c.execute("UPDATE pack_commits SET version_name=? WHERE id=? AND project=?",
                         (clean_name(b.version_name) if b.version_name else "", ws.branch["head"], ws.pid))
            return ws.describe()

    @app.post(root + "/commit")
    def commit(b: Commit, u=Depends(current)):
        with transaction(u, b) as ws:
            if not ws.changes():
                raise HTTPException(422, "当前分支没有新的修改")
            ws.commit(b.message, ws.freeze(ws.state), version_name=b.version_name)
            return workspace(ws.c, u).describe()

    @app.post(root + "/restore")
    def restore(b: Point, u=Depends(current)):
        with transaction(u, b) as ws:
            old = ws.snap(b.commit_id)
            history = history_with(ws.state)
            ws.write(ws.prepare(ws.branch, old, "已载入历史版本，提交后将生成新版本", history))
            return workspace(ws.c, u).describe()

    @app.post(root + "/diff")
    def diff(b: Compare, u=Depends(current)):
        with transaction(u, b, write=False) as ws:
            return {"changes": pack_merge.diff(ws.snap(b.before), ws.snap(b.after))}

    @app.post(root + "/merge")
    def merge(b: Merge, u=Depends(current)):
        with transaction(u, b, write=b.apply) as ws:
            preview = ws.merge(b)
            return preview if preview is not None else workspace(ws.c, u).describe()
