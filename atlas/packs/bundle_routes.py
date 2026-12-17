"""Export temporary bundles for public download or authenticated preset pickup."""

import io
import json
import secrets
import time
import zipfile
from collections.abc import Callable

from fastapi import Depends, FastAPI, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field

from backend.database.connection import Database

from . import merge as pack_merge
from . import shaderpacks
from .drafts import allmods, draft, fail
from .foundation import FABRIC_API, fabric_release
from .presets import row_to_item, snapshot_data, store_copy
from .rules import require_valid


class PickupInput(BaseModel):
    code: str = Field(min_length=1, max_length=240, pattern=r"^[A-Za-z0-9_-]+$")


def _bundle(c, code):
    row = c.execute(
        "SELECT data FROM bundles WHERE code=? AND until>?", (code, int(time.time()))
    ).fetchone()
    if not row:
        raise HTTPException(404, "取包码无效或已过期，请检查后重试。")
    return row["data"]


def _legacy_snapshot(manifest, mods, shaders):
    """Older codes have only a manifest. Never silently drop or upgrade a file."""
    state = {"mods": [], "shaders": []}
    for file in manifest["files"]:
        kind = "shaders" if file["path"].startswith("shaderpacks/") else "mods"
        catalog = shaders if kind == "shaders" else mods
        found = next(
            (slug for slug, entry in catalog.items() if entry.get("file") == file), None
        )
        if not found or found in state[kind]:
            raise HTTPException(422, "旧取包码缺少完整版本信息，请让对方重新导出或直接下载文件。")
        state[kind].append(found)
    return snapshot_data(state, mods, shaders)


def _export_identity(c, uid, state, snapshot):
    head = c.execute("""
        SELECT p.name,k.version_name,k.rev,k.snapshot FROM pack_workspaces w
        JOIN pack_branches b ON b.id=w.active
        JOIN pack_projects p ON p.id=b.project AND p.uid=w.uid
        JOIN pack_commits k ON k.id=b.head AND k.project=p.id
        WHERE w.uid=?""", (uid,)).fetchone()
    if head:
        version = head["version_name"] or f"v{head['rev']}"
        if pack_merge.diff(json.loads(head["snapshot"]), snapshot):
            version += "-draft"
        return head["name"], version
    preset = (state.get("origin") or {}).get("preset_id")
    row = c.execute("SELECT name FROM pack_presets WHERE id=? AND uid=?", (preset, uid)).fetchone()
    return (row[0] if row else "Block Atlas Survival"), "1.0"


def _files(snapshot):
    paths = set()
    for kind, pins, suffixes in (("mods", "pins", (".jar",)),
                                 ("shaderpacks", "shader_pins", (".zip", ".shaderpack"))):
        for slug, entry in snapshot[pins].items():
            item = entry.get("file") or {}
            path = item.get("path") or ""
            if (not path.startswith(kind + "/") or not path.lower().endswith(suffixes)
                    or path.count("/") != 1 or "\\" in path
                    or not item.get("hashes") or not item.get("downloads")):
                fail(f"组件 {slug} 的文件信息不完整，请重新选择版本再导出")
            if path.casefold() in paths:
                fail(f"多个组件使用相同文件名：{path}")
            paths.add(path.casefold())
            yield item


def register_bundle_routes(app: FastAPI, db: Database, current: Callable) -> None:
    user_dependency = Depends(current)

    @app.post("/api/pack/export")
    def export(u=user_dependency):
        with db.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            s = draft(c, u)
            cat = {**allmods(c), **s.get("pins", {})}
            if not s["mods"] and not s.get("shaders"):
                fail("当前整合包为空")
            require_valid(cat, s["mods"])
            if s.get("shaders") and shaderpacks.find_iris(cat) not in s["mods"]:
                fail("光影包缺少 Iris，请先加入 Iris 或移除光影包再导出")
            snapshot = snapshot_data(s, cat, app.state.shader_catalog(c, u["id"]))
            name, version = _export_identity(c, u["id"], s, snapshot)
            # External launchers cannot supply our managed base component.
            external = {**snapshot, "pins": {FABRIC_API: fabric_release(), **snapshot["pins"]}}
            files = list(_files(external))
            m = {
                "formatVersion": 1,
                "game": "minecraft",
                "name": name,
                "versionId": version,
                "dependencies": {"minecraft": "1.20.1", "fabric-loader": "0.19.4"},
                "files": files,
            }
            code = secrets.token_urlsafe(12)
            c.execute("DELETE FROM bundles WHERE until<=?", (int(time.time()),))
            c.execute(
                "INSERT INTO bundles VALUES(?,?,?)",
                (code, json.dumps(m), int(time.time()) + 86400),
            )
            c.execute(
                "INSERT INTO bundle_snapshots(code,data) VALUES(?,?)",
                (code, json.dumps(snapshot, ensure_ascii=False)),
            )
            return {"code": code, "url": "/download/" + code}

    @app.post("/api/pack/pickup")
    def pickup(body: PickupInput, u=user_dependency):
        uid, code = u["id"], body.code
        with db.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            manifest = json.loads(_bundle(c, code))
            saved = c.execute(
                "SELECT p.* FROM bundle_receipts r JOIN pack_presets p ON p.id=r.preset_id "
                "WHERE r.code=? AND r.uid=? AND p.uid=?",
                (code, uid, uid),
            ).fetchone()
            if saved:
                return {**row_to_item(saved), "already_saved": True}
            row = c.execute("SELECT data FROM bundle_snapshots WHERE code=?", (code,)).fetchone()
            if row:
                frozen = json.loads(row["data"])
            else:
                frozen = _legacy_snapshot(manifest, allmods(c), app.state.shader_catalog(c, uid))
            name = manifest["name"].strip()[:40] or "领取的整合包"
            note = f"取包 · {manifest['versionId']}"[:160]
            result = store_copy(c, uid, name, note, frozen)
            c.execute(
                "INSERT INTO bundle_receipts(code,uid,preset_id) VALUES(?,?,?)",
                (code, uid, result["id"]),
            )
            return {**result, "already_saved": False}

    @app.get("/download/{code}")
    def download(code: str):
        with db.connect() as c:
            data = _bundle(c, code)
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("modrinth.index.json", data)
        return Response(
            buf.getvalue(),
            media_type="application/zip",
            headers={"Content-Disposition": 'attachment; filename="BlockAtlas.mrpack"'},
        )
