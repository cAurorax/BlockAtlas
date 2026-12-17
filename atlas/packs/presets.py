"""Multi-pack preset slots and external ``.mrpack`` import into the workbench draft."""
from __future__ import annotations

import io
import json
import re
import zipfile

from fastapi import Depends, File, HTTPException, UploadFile
from pydantic import BaseModel, Field

from backend.auth.security import now
from backend.database.migrations import schema

from .dependencies.engine import analyze
from .foundation import editable
from .rules import prepare_selection, require_valid
from .service import begin_edit, history_with, save_draft, with_diff

MAX_MRPACK_BYTES = 10 * 1024 * 1024
MAX_MRPACK_MODS = 100
MODRINTH_CDN_RE = re.compile(
    r"https://cdn\.modrinth\.com/data/([A-Za-z0-9]+)/versions/([A-Za-z0-9]+)/[^/]+"
)

SCHEMA = """
CREATE TABLE IF NOT EXISTS pack_presets (
 id INTEGER PRIMARY KEY,
 uid INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 name TEXT NOT NULL,
 note TEXT NOT NULL DEFAULT '',
 data TEXT NOT NULL,
 created_at TEXT NOT NULL,
 updated_at TEXT NOT NULL,
 UNIQUE(uid, name)
);
CREATE TABLE IF NOT EXISTS pack_shares (
 id INTEGER PRIMARY KEY,
 chat_id INTEGER UNIQUE REFERENCES chat(id) ON DELETE CASCADE,
 room_message_id INTEGER UNIQUE REFERENCES room_messages(id) ON DELETE CASCADE,
 data TEXT NOT NULL,
 CHECK ((chat_id IS NULL) != (room_message_id IS NULL))
);
CREATE TABLE IF NOT EXISTS pack_receipts (
 share_id INTEGER NOT NULL REFERENCES pack_shares(id) ON DELETE CASCADE,
 uid INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 preset_id INTEGER NOT NULL REFERENCES pack_presets(id) ON DELETE CASCADE,
 PRIMARY KEY(share_id,uid)
);
CREATE TABLE IF NOT EXISTS post_pack_copies (
 vid INTEGER NOT NULL REFERENCES pack_versions(id) ON DELETE CASCADE,
 uid INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 preset_id INTEGER UNIQUE NOT NULL REFERENCES pack_presets(id) ON DELETE CASCADE,
 PRIMARY KEY(vid,uid)
);
"""


BUNDLE_SCHEMA = """
CREATE TABLE IF NOT EXISTS bundle_snapshots (
 code TEXT PRIMARY KEY REFERENCES bundles(code) ON DELETE CASCADE,
 data TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS bundle_receipts (
 code TEXT NOT NULL REFERENCES bundles(code) ON DELETE CASCADE,
 uid INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 preset_id INTEGER UNIQUE NOT NULL REFERENCES pack_presets(id) ON DELETE CASCADE,
 PRIMARY KEY(code,uid)
);
"""


class PresetInput(BaseModel):
    name: str = Field(min_length=1, max_length=40)
    note: str = Field(default="", max_length=160)


def _match_cached_entry(file_item: dict, catalog: dict[str, dict]) -> str | None:
    hashes = file_item.get("hashes") or {}
    downloads = set(file_item.get("downloads") or [])
    for slug, entry in catalog.items():
        ef = entry.get("file") or {}
        eh = ef.get("hashes") or {}
        for algo in ("sha512", "sha1"):
            if hashes.get(algo) and eh.get(algo) and str(hashes[algo]).lower() == str(eh[algo]).lower():
                return slug
        if downloads and set(ef.get("downloads") or []) & downloads:
            return slug
    return None


def _cdn_version_url(file_item: dict) -> str | None:
    for url in file_item.get("downloads") or []:
        match = MODRINTH_CDN_RE.fullmatch(str(url).strip())
        if match:
            pid, vid = match.groups()
            return f"https://modrinth.com/mod/{pid}/version/{vid}"
    return None


def row_to_item(row) -> dict:
    payload = json.loads(row["data"])
    mods = payload.get("mods") or []
    return {
        "id": row["id"],
        "name": row["name"],
        "note": row["note"],
        "validation": analyze(payload.get("pins") or {}, mods),
        "count": len(mods),
        "shader_count": len(payload.get("shaders") or []),
        "pack_tags": payload.get("pack_tags", []),
        "mods": mods,
        "shaders": payload.get("shaders") or [],
        "updated_at": row["updated_at"],
    }


def snapshot_data(state, catalog, shader_catalog, *, strict=True):
    """Freeze only selected resources. Exclude history, conversations and local paths."""
    state = editable(dict(state))

    def select(keys, entries, pins):
        selected = {}
        for key in keys:
            entry = (pins or {}).get(key) or entries.get(key)
            if not entry:
                raise HTTPException(422, f"未找到组件 {key} 的版本信息")
            selected[key] = {k: v for k, v in entry.items() if k not in ("local_path", "file_path")}
        return selected

    mods = list(state.get("mods") or [])
    shaders = list(state.get("shaders") or [])
    if not mods and not shaders:
        raise HTTPException(422, "当前草稿为空，请先添加 Mod 或光影包")
    if strict:
        require_valid({**catalog,**(state.get("pins") or {})},mods)
    return {
        "mods": mods,
        "locks": [key for key in state.get("locks", []) if key in mods],
        "pack_tags": state.get("pack_tags", []),
        "pins": select(mods, catalog, state.get("pins")),
        "shaders": shaders,
        "shader_pins": select(shaders, shader_catalog, state.get("shader_pins")),
    }


def matching_preset(c, uid, state, snapshot):
    """A changed draft must not inherit a previous preset's title or note."""
    def signature(data):
        def versions(keys, pins):
            result = []
            for slug in sorted(data.get(keys) or []):
                # Older presets did not pin every catalog entry.
                pin = (data.get(pins) or {}).get(slug) or snapshot[pins].get(slug) or {}
                result.append((slug, pin.get("id"), pin.get("version"), (pin.get("file") or {}).get("hashes")))
            return result
        return (sorted(data.get("locks") or []), versions("mods", "pins"), versions("shaders", "shader_pins"),
                sorted(data.get("pack_tags") or []))

    active = (state.get("origin") or {}).get("preset_id")
    current = signature(snapshot)
    rows = c.execute("SELECT name,note,data FROM pack_presets WHERE uid=? "
                     "ORDER BY (id=?) DESC, updated_at DESC, id DESC", (uid, active))
    for row in rows:
        if signature(json.loads(row["data"])) == current:
            return {"name": row["name"], "note": row["note"]}
    return None


def receive_share(c, uid, row, sender, friends, catalog):
    """Resolve an authorized card. Repeated acceptance returns the same preset."""
    column = "room_message_id" if "room" in row.keys() else "chat_id"
    share = c.execute(f"SELECT id, data FROM pack_shares WHERE {column}=?", (row["id"],)).fetchone()
    if not share:
        # Legacy messages contained a compact Mod list only.
        card = json.loads(row["payload"])
        legacy = {"mods": [m["slug"] for m in card["mods"]], "locks": card.get("locks", [])}
        frozen = snapshot_data(legacy, catalog(c), {})
        share_id = c.execute(f"INSERT INTO pack_shares({column},data) VALUES(?,?)",
                             (row["id"], json.dumps(frozen))).lastrowid
    else:
        share_id = share["id"]
        existing = c.execute("SELECT p.* FROM pack_receipts r JOIN pack_presets p ON p.id=r.preset_id "
                             "WHERE r.share_id=? AND r.uid=?", (share_id, uid)).fetchone()
        if existing:
            return row_to_item(existing)
        frozen = json.loads(share["data"])

    source = frozen.pop("preset", None)
    if not friends:
        source = None
    base = source["name"] if source else sender["nickname"] or sender["username"]
    note = source["note"] if source else ""
    saved = store_copy(c, uid, base, note, frozen)
    c.execute("INSERT INTO pack_receipts(share_id,uid,preset_id) VALUES(?,?,?)", (share_id, uid, saved["id"]))
    return saved


def store_copy(c, uid, base, note, frozen):
    """Allocate an unused name inside the caller's write transaction."""
    taken = {r[0] for r in c.execute("SELECT name FROM pack_presets WHERE uid=?", (uid,))}
    name = base
    suffix = 0
    while name in taken:
        suffix += 1
        number = f"({suffix})"
        name = base[:40 - len(number)] + number
    stamp = now()
    pid = c.execute("INSERT INTO pack_presets(uid,name,note,data,created_at,updated_at) VALUES(?,?,?,?,?,?)",
                    (uid, name, note, json.dumps(frozen, ensure_ascii=False), stamp, stamp)).lastrowid
    return row_to_item(c.execute("SELECT * FROM pack_presets WHERE id=?", (pid,)).fetchone())


def install(app, db, current, allmods, draft):
    with db.connect() as c:
        schema(c, "pack_presets", 1, SCHEMA)
        schema(c, "pack_presets", 2, BUNDLE_SCHEMA)

    @app.get("/api/pack/presets")
    def list_presets(u=Depends(current)):
        with db.connect() as c:
            rows = c.execute(
                "SELECT id,name,note,data,updated_at FROM pack_presets WHERE uid=? ORDER BY updated_at DESC, id DESC",
                (u["id"],),
            ).fetchall()
            return {"items": [row_to_item(r) for r in rows]}

    @app.post("/api/pack/presets")
    def save_preset(b: PresetInput, u=Depends(current)):
        name = b.name.strip()
        if not name:
            raise HTTPException(422, "请输入方案名称")
        note = b.note.strip()
        stamp = now()
        with db.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            s = draft(c, u)
            payload = snapshot_data(s, allmods(c), app.state.shader_catalog(c, u["id"]))
            source = s.get("origin") or {}
            if source.get("version_id"):
                payload["source"] = {k: source[k] for k in ("version_id", "post_id", "version_stamp") if k in source}
            c.execute(
                "INSERT INTO pack_presets(uid,name,note,data,created_at,updated_at) VALUES(?,?,?,?,?,?) "
                "ON CONFLICT(uid,name) DO UPDATE SET note=excluded.note,data=excluded.data,updated_at=excluded.updated_at",
                (u["id"], name, note, json.dumps(payload, ensure_ascii=False), stamp, stamp),
            )
            row = c.execute(
                "SELECT id,name,note,data,updated_at FROM pack_presets WHERE uid=? AND name=?",
                (u["id"], name),
            ).fetchone()
            # Replacing a received preset creates a personal copy. Its original card
            # can now be accepted again without overwriting the player's changes.
            c.execute("DELETE FROM pack_receipts WHERE uid=? AND preset_id=?", (u["id"], row["id"]))
            c.execute("DELETE FROM post_pack_copies WHERE uid=? AND preset_id=?", (u["id"], row["id"]))
            c.execute("DELETE FROM bundle_receipts WHERE uid=? AND preset_id=?", (u["id"], row["id"]))
            return row_to_item(row)

    @app.post("/api/pack/presets/{preset_id}/load")
    def load_preset(preset_id: int, u=Depends(current)):
        with db.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            row = c.execute(
                "SELECT id,name,note,data FROM pack_presets WHERE id=? AND uid=?",
                (preset_id, u["id"]),
            ).fetchone()
            if not row:
                raise HTTPException(404, "整合包方案不存在")
            payload = json.loads(row["data"])
            old = draft(c, u)
            mods = list(payload.get("mods") or [])
            locks = [k for k in (payload.get("locks") or []) if k in mods]
            pins = payload.get("pins") or {}
            cat = {**allmods(c), **pins}
            missing = [k for k in mods if k not in cat]
            if missing:
                raise HTTPException(422, f"方案包含未入库组件：{', '.join(missing[:3])}")
            prepare_selection(mods, cat)
            local_shaders = app.state.shader_catalog(c, u["id"])
            shader_pins = {
                key: local_shaders.get(key) or entry
                for key, entry in (payload.get("shader_pins") or {}).items()
            }
            label = f"方案 · {row['name']}"
            next_draft = {
                "mods": mods,
                "locks": locks,
                "pins": pins,
                "shaders": list(payload.get("shaders") or []),
                "pack_tags": payload.get("pack_tags", []),
                "shader_pins": shader_pins,
                "history": history_with(old),
                "origin": {**payload.get("source", {}), "label": label, "preset_id": row["id"], "mods": list(mods)},
                "last": f"已切换方案：{row['name']}",
            }
            save_draft(c, u["id"], next_draft)
            return with_diff(next_draft)

    @app.delete("/api/pack/presets/{preset_id}")
    def delete_preset(preset_id: int, u=Depends(current)):
        with db.connect() as c:
            res = c.execute("DELETE FROM pack_presets WHERE id=? AND uid=?", (preset_id, u["id"]))
            if not res.rowcount:
                raise HTTPException(404, "整合包方案不存在")
            return {"ok": True}

    @app.post("/api/pack/import-mrpack")
    def import_mrpack(file: UploadFile = File(...), u=Depends(current)):
        raw = file.file.read(MAX_MRPACK_BYTES + 1)
        if len(raw) > MAX_MRPACK_BYTES:
            raise HTTPException(413, ".mrpack 文件不能超过 10 MB")
        try:
            with zipfile.ZipFile(io.BytesIO(raw)) as zf:
                if "modrinth.index.json" not in zf.namelist():
                    raise HTTPException(422, "压缩包内缺少 modrinth.index.json")
                index = json.loads(zf.read("modrinth.index.json").decode("utf-8"))
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(422, "无效的 .mrpack 文件或索引 JSON 格式错误") from exc

        if not isinstance(index, dict) or index.get("formatVersion") != 1 or index.get("game") != "minecraft":
            raise HTTPException(422, "仅支持 Modrinth formatVersion=1 的 Minecraft 整合包")
        deps = index.get("dependencies") or {}
        if deps.get("minecraft") != "1.20.1" or "fabric-loader" not in deps:
            raise HTTPException(422, "当前工作台仅支持 Minecraft 1.20.1 + Fabric 整合包")

        raw_files = [
            item
            for item in (index.get("files") or [])
            if isinstance(item, dict)
            and str(item.get("path") or "").startswith("mods/")
            and str(item.get("path") or "").endswith(".jar")
        ]
        raw_shader_files = [
            item
            for item in (index.get("files") or [])
            if isinstance(item, dict)
            and str(item.get("path") or "").startswith("shaderpacks/")
            and str(item.get("path") or "").lower().endswith((".zip", ".shaderpack"))
        ]
        if not raw_files and not raw_shader_files:
            raise HTTPException(422, ".mrpack 中没有包含 mods/*.jar 或 shaderpacks/*.zip 组件")
        if len(raw_files) > MAX_MRPACK_MODS:
            raise HTTPException(422, f"单次导入最多支持 {MAX_MRPACK_MODS} 个 Mod")

        with db.connect() as c:
            original = draft(c, u)
            cat = allmods(c)
            shader_cat = {}
            shader_catalog = getattr(app.state, "shader_catalog", None)
            if shader_catalog:
                shader_cat = shader_catalog(c, u["id"])
        service = getattr(app.state, "catalog_service", None)

        mods: list[str] = []
        pending_cache: list[dict] = []
        imported: list[dict] = []
        skipped: list[dict] = []
        shaders: list[str] = []
        shader_pins: dict[str, dict] = {}

        for item in raw_shader_files:
            path = str(item.get("path") or "")
            found = None
            hashes = item.get("hashes") or {}
            downloads = set(item.get("downloads") or [])
            for slug, entry in shader_cat.items():
                ef = entry.get("file") or {}
                eh = ef.get("hashes") or {}
                if any(hashes.get(a) and eh.get(a) and str(hashes[a]).lower() == str(eh[a]).lower()
                       for a in ("sha512", "sha1")) or downloads and set(ef.get("downloads") or []) & downloads:
                    found = slug
                    break
            if found:
                shaders.append(found)
                shader_pins[found] = shader_cat[found]
            else:
                try:
                    from atlas.resources.shaders import resolve_shader
                    match = next((MODRINTH_CDN_RE.fullmatch(str(url)) for url in downloads if MODRINTH_CDN_RE.fullmatch(str(url))), None)
                    if not match:
                        raise ValueError("缺少可识别的 Modrinth 下载地址")
                    key, entry = resolve_shader(match.group(1), match.group(2))
                    actual = entry['file']
                    if actual['path'] != path or not hashes.get('sha512') or hashes['sha512'].lower() != actual['hashes']['sha512']:
                        raise ValueError("光影文件路径或哈希与 Modrinth 不符")
                    shaders.append(key)
                    shader_pins[key] = entry
                except (HTTPException, ValueError) as exc:
                    skipped.append({"path": path, "reason": str(getattr(exc, 'detail', exc))})

        for item in raw_files:
            path = str(item.get("path") or "")
            slug = _match_cached_entry(item, cat)
            if slug:
                if slug not in mods:
                    mods.append(slug)
                    imported.append({"slug": slug, "title": cat[slug]["title"], "version": cat[slug]["version"]})
                continue

            url = _cdn_version_url(item)
            if not url or not service:
                skipped.append({"path": path, "reason": "缺少可识别的 Modrinth 下载地址"})
                continue
            try:
                with db.connect() as c:
                    target, newly = service.ensure_cached(c, url)
                for entry in newly:
                    cat[entry["slug"]] = entry
                    pending_cache.append(entry)
                if target["slug"] not in mods:
                    mods.append(target["slug"])
                    imported.append(
                        {"slug": target["slug"], "title": target["title"], "version": target["version"]}
                    )
            except HTTPException as exc:
                skipped.append({"path": path, "reason": str(exc.detail)})
            except Exception:
                skipped.append({"path": path, "reason": "解析 Modrinth 版本失败"})

        if not mods and not shaders:
            raise HTTPException(422, "未能识别出任何兼容的 Mod 或光影包")

        prepare_selection(mods, cat)

        pack_name = str(index.get("name") or file.filename or "外部整合包").strip()[:48]
        with db.connect() as c:
            begin_edit(c, u["id"], original)
            if pending_cache and service:
                service.save_entries(c, pending_cache)
            old = draft(c, u)
            label = f"导入 .mrpack · {pack_name}"
            next_draft = {
                "mods": mods,
                "locks": [],
                "pins": {k: cat[k] for k in mods},
                "shaders": shaders,
                "shader_pins": shader_pins,
                "history": history_with(old),
                "origin": {"label": label, "mods": list(mods)},
                "last": f"已导入整合包「{pack_name}」（{len(mods)} 个组件，{len(shaders)} 个光影包）",
            }
            save_draft(c, u["id"], next_draft)
            return {
                "draft": with_diff(next_draft),
                "pack_name": pack_name,
                "imported": imported,
                "shaders": shaders,
                "skipped": skipped,
            }
