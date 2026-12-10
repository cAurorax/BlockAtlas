"""Shaderpack selections and safe synchronization into the game directory."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import threading
from copy import deepcopy
from pathlib import Path

from fastapi import Depends, HTTPException, Request
from pydantic import BaseModel, Field

from backend.security import now
from .launch import spec

MAX_SHADER_BYTES = 512 * 1024 * 1024


class ShaderSelection(BaseModel):
    slugs: list[str] = Field(default_factory=list, max_length=40)
    project_id: str | None = Field(default=None, max_length=64)


def _safe_filename(entry: dict, slug: str) -> str:
    file_info = entry.get("file") or {}
    raw = str(file_info.get("path") or entry.get("filename") or f"{slug}.zip")
    name = Path(raw.replace("\\", "/")).name
    if not name.lower().endswith((".zip", ".shaderpack")) or name in {"", ".", ".."}:
        raise HTTPException(422, f"光影文件名无效：{name[:80]}")
    return name[:180]


def _hash(path: Path, algo: str) -> str:
    h = hashlib.new(algo)
    with path.open("rb") as f:
        while chunk := f.read(1024 * 1024):
            h.update(chunk)
    return h.hexdigest().lower()


def _expected_hashes(entry: dict) -> dict:
    hashes = ((entry.get("file") or {}).get("hashes") or {})
    return {a: str(hashes[a]).lower() for a in ("sha512", "sha1") if hashes.get(a)}


def _verified(path: Path, entry: dict) -> bool:
    if not path.is_file():
        return False
    hashes = _expected_hashes(entry)
    return not hashes or all(_hash(path, algo) == digest for algo, digest in hashes.items())


class ShaderSyncTask:
    def __init__(self):
        self.lock = threading.Lock()
        self.status = "idle"
        self.current = self.total = 0
        self.error = self.detail = ""
        self.version = 0

    def snapshot(self):
        with self.lock:
            return {"status": self.status, "current": self.current, "total": self.total,
                    "percent": int(self.current * 100 / self.total) if self.total else 0,
                    "error": self.error, "detail": self.detail, "version": self.version}

    def start(self, job, total):
        with self.lock:
            if self.status == "running":
                return False
            self.status, self.current, self.total = "running", 0, total
            self.error, self.detail = "", "正在准备光影包"
            self.version += 1
        threading.Thread(target=job, daemon=True).start()
        return True


SHADER_SYNC = ShaderSyncTask()


def sync_plan(draft_state: dict) -> dict:
    folder = spec.minecraft_dir() / "shaderpacks"
    pins = draft_state.get("shader_pins") or {}
    items, expected = [], set()
    for slug in draft_state.get("shaders") or []:
        entry = pins.get(slug) or {}
        name = _safe_filename(entry, slug)
        expected.add(name)
        path = folder / name
        items.append({"slug": slug, "title": entry.get("title") or slug, "filename": name,
                      "status": "synced" if _verified(path, entry) else ("outdated" if path.is_file() else "missing")})
    extras = []
    if folder.is_dir():
        extras = [{"filename": p.name, "size": p.stat().st_size} for p in folder.iterdir()
                  if p.is_file() and p.suffix.lower() in {".zip", ".shaderpack"} and p.name not in expected]
    missing = sum(x["status"] != "synced" for x in items)
    return {"shaderpacks_dir": str(folder), "total_selected": len(items),
            "synced_count": len(items) - missing, "missing_count": missing,
            "extra_count": len(extras), "items": items, "extras": extras,
            "in_sync": missing == 0 and not extras}


def sync_shaderpacks(draft_state: dict, task: ShaderSyncTask | None = None, copier=None) -> dict:
    task = task or SHADER_SYNC
    copy_file = copier or shutil.copyfile
    target_dir = spec.minecraft_dir() / "shaderpacks"
    try:
        target_dir.mkdir(parents=True, exist_ok=True)
        slugs = draft_state.get("shaders") or []
        pins = draft_state.get("shader_pins") or {}
        for i, slug in enumerate(slugs, 1):
            entry = pins.get(slug) or {}
            filename = _safe_filename(entry, slug)
            src_value = entry.get("local_path") or entry.get("file_path")
            src = Path(str(src_value)).expanduser().resolve() if src_value else None
            dest = target_dir / filename
            if not _verified(dest, entry):
                temp = dest.with_name(f".{dest.name}.{os.getpid()}.part")
                try:
                    if src and src.is_file():
                        if src.stat().st_size > MAX_SHADER_BYTES or not _verified(src, entry):
                            raise ValueError(f"{entry.get('title') or slug} 文件校验失败")
                        copy_file(src, temp)
                    else:
                        from .shaders import _download, _safe_file
                        f = entry.get('file') or {}
                        hashes = f.get('hashes') or {}
                        candidate = {'files': [{'primary': True, 'filename': filename, 'url': (f.get('downloads') or [''])[0], 'size': f.get('fileSize'), 'hashes': hashes}]}
                        _, _, url, size, sha1, sha512 = _safe_file(candidate)
                        temp.write_bytes(_download(url, size, sha1, sha512))
                    if not _verified(temp, entry):
                        raise ValueError(f"{entry.get('title') or slug} 复制后校验失败")
                    os.replace(temp, dest)
                finally:
                    temp.unlink(missing_ok=True)
            with task.lock:
                task.current, task.detail, task.version = i, f"已安装 {entry.get('title') or slug}", task.version + 1
        with task.lock:
            task.status, task.detail, task.error = "success", "光影包安装完成", ""
            task.current, task.version = len(slugs), task.version + 1
    except Exception as exc:
        with task.lock:
            task.status, task.error, task.detail = "failed", str(exc)[:400], "光影包安装失败"
            task.version += 1
    return task.snapshot()


def find_iris(catalog: dict) -> str | None:
    for slug, item in catalog.items():
        if slug.lower() == "iris" or str(item.get("id") or item.get("project_id") or "") == "YL57xq9U":
            return slug
    return None


def _complete_iris_dependencies(state: dict, catalog: dict) -> list[str]:
    """Add Iris and its required mods without changing existing pins or locks."""
    mods = list(state.get("mods") or [])
    locks = set(state.get("locks") or [])
    additions: list[str] = []
    iris = find_iris({**catalog, **(state.get("pins") or {})})
    if not iris:
        return additions
    queue = [iris]
    visited: set[str] = set()
    involved: set[str] = set()
    while queue:
        slug = queue.pop(0)
        if slug in visited:
            continue
        visited.add(slug)
        involved.add(slug)
        existing_pins = state.get("pins") or {}
        item = (existing_pins.get(slug) if slug in mods else None) or catalog.get(slug) or existing_pins.get(slug)
        if not item:
            raise HTTPException(422, f"Iris 依赖 {slug} 不在资源库中，无法安全加入")
        if slug not in mods and slug in locks:
            raise HTTPException(409, f"Iris 所需的 {item.get('title') or slug} 已锁定但不在草稿中")
        if slug not in mods:
            mods.append(slug)
            additions.append(slug)
        queue.extend(item.get("required") or [])

    # Check conflicts in both declaration directions, including Iris' transitive dependencies.
    for slug in involved:
        item = catalog.get(slug) or (state.get("pins") or {}).get(slug) or {}
        conflicts = set(item.get("conflicts") or []) & set(mods)
        for other in mods:
            other_item = (state.get("pins") or {}).get(other) or catalog.get(other) or {}
            if slug in (other_item.get("conflicts") or []):
                conflicts.add(other)
        conflicts.discard(slug)
        if conflicts:
            labels = []
            for other in sorted(conflicts):
                other_item = (state.get("pins") or {}).get(other) or catalog.get(other) or {}
                labels.append(other_item.get("title") or other)
            title = item.get("title") or slug
            raise HTTPException(422, f"{title} 与当前草稿冲突：{'、'.join(labels)}")

    state["mods"] = mods
    pins = dict(state.get("pins") or {})
    for slug in additions:
        pins[slug] = catalog.get(slug) or pins[slug]
    state["pins"] = pins
    return additions


def install(app, db, current, draft, shader_catalog):
    @app.get("/api/pack/shaders")
    def get_selection(u=Depends(current)):
        with db.connect() as c:
            s = draft(c, u)
            catalog = {k: json.loads(v) for k, v in c.execute("SELECT slug,data FROM resources")}
            iris = find_iris(catalog)
            return {"shaders": list(s.get("shaders") or []),
                    "iris": {"available": iris is not None, "mod_slug": iris,
                             "installed": iris in (s.get("mods") or []) if iris else False}}

    @app.post("/api/pack/shaders")
    def set_selection(body: ShaderSelection, u=Depends(current)):
        slugs = list(dict.fromkeys(body.slugs))
        resolved = None
        if body.project_id:
            from .shaders import resolve_shader
            resolved = resolve_shader(body.project_id)
            if resolved[0] not in slugs:
                slugs.append(resolved[0])
        with db.connect() as c:
            original = draft(c, u)
            before = json.dumps(original, ensure_ascii=False, sort_keys=True)
            catalog = {**shader_catalog(c, u["id"]), **(original.get("shader_pins") or {})}
            if resolved:
                catalog[resolved[0]] = resolved[1]
            missing = [slug for slug in slugs if slug not in catalog]
            if missing:
                raise HTTPException(422, f"光影库中找不到：{', '.join(missing[:3])}")
            s = deepcopy(original)
            s["shaders"] = slugs
            pins = dict(s.get("shader_pins") or {})
            pins.update({slug: catalog[slug] for slug in slugs})
            s["shader_pins"] = {slug: pins[slug] for slug in slugs}
            iris_error = ""
            mod_catalog = {k: json.loads(v) for k, v in c.execute("SELECT slug,data FROM resources")}
            mod_catalog.update(s.get("pins") or {})
            iris = find_iris(mod_catalog)
            newly = []
            # Fabric's actual JAR metadata establishes this compatible pair. The
            # Modrinth Iris listing points at a beta Sodium build and is too strict.
            sodium = mod_catalog.get('sodium') or {}
            current_iris = mod_catalog.get(iris) if iris else None
            if slugs and sodium.get('id') == 'OihdIimA' and (not current_iris or current_iris.get('id') != 's5eFLITc'):
                if iris and iris in (s.get('locks') or []):
                    raise HTTPException(422, '已锁定的 Iris 与 Sodium 版本可能不兼容，请先解锁 Iris')
                service = getattr(app.state, 'catalog_service', None)
                if service:
                    try:
                        available = {k: v for k, v in mod_catalog.items() if k not in ('iris', 'sodium')}
                        entries = service.provider.resolve_release('https://modrinth.com/mod/iris/version/s5eFLITc', available, auto_deps=True)
                        compatible = next(x for x in entries if x.get('slug') == 'iris')
                        mod_catalog['iris'] = compatible
                        s.setdefault('pins', {})['iris'] = compatible
                        newly = [x for x in entries if x.get('slug') != 'sodium']
                        iris = 'iris'
                    except Exception as exc:
                        raise HTTPException(422, '无法获取与 Sodium 0.5.13 兼容的 Iris，请检查网络后重试') from exc
            if slugs and not iris:
                service = getattr(app.state, "catalog_service", None)
                if service:
                    try:
                        _, newly = service.ensure_cached(c, "iris")
                        mod_catalog.update({entry["slug"]: entry for entry in newly})
                        iris = find_iris(mod_catalog)
                    except HTTPException as exc:
                        iris_error = str(exc.detail)
                        # The newest Iris may pin a different Sodium version. Try older
                        # releases against the existing catalog instead of replacing it.
                        if "版本不匹配" in iris_error:
                            import urllib.parse
                            try:
                                provider = service.provider
                                params = urllib.parse.urlencode({"game_versions": '["1.20.1"]', "loaders": '["fabric"]'})
                                versions = provider._remote("project/iris/version?" + params)
                                for candidate in versions:
                                    if candidate.get("version_type") != "release":
                                        continue
                                    try:
                                        entries = provider.resolve_release("https://modrinth.com/mod/iris/version/" + candidate['id'], mod_catalog, auto_deps=True)
                                    except HTTPException:
                                        continue
                                    newly = [entry for entry in entries if entry['slug'] not in mod_catalog]
                                    mod_catalog.update({entry['slug']: entry for entry in newly})
                                    iris = find_iris(mod_catalog)
                                    if iris:
                                        iris_error = ""
                                        break
                            except Exception:
                                pass
                    except Exception:
                        iris_error = "无法从 Modrinth 获取 Iris，请检查网络后重试"
            if slugs:
                if iris:
                    if iris in (s.get("mods") or []) and iris in (s.get("pins") or {}):
                        mod_catalog[iris] = s["pins"][iris]
                    _complete_iris_dependencies(s, mod_catalog)
                else:
                    raise HTTPException(422, iris_error or "无法获取 Iris 前置，请检查网络后重试")
            if s.get("mods") != original.get("mods") or s.get("shaders") != original.get("shaders"):
                from . import postpacks
                s["history"] = (s.get("history") or []) + [postpacks.packed_draft(original)]
                s["history"] = s["history"][-30:]
            c.execute("BEGIN IMMEDIATE")
            if json.dumps(draft(c, u), ensure_ascii=False, sort_keys=True) != before:
                raise HTTPException(409, "另一端刚刚修改了草稿，请刷新后重试")
            if newly:
                app.state.catalog_service.save_entries(c, newly)
            c.execute("INSERT OR REPLACE INTO drafts VALUES(?,?)", (u["id"], json.dumps(s, ensure_ascii=False)))
            return {"shaders": slugs,
                    "iris": {"available": iris is not None, "mod_slug": iris,
                             "installed": iris in (s.get("mods") or []) if iris else False,
                             "error": iris_error}}

    @app.get("/api/launch/shaders/plan")
    def shader_plan(u=Depends(current)):
        with db.connect() as c:
            return {"plan": sync_plan(draft(c, u)), "task": SHADER_SYNC.snapshot()}

    @app.post("/api/launch/shaders/sync", status_code=202)
    def shader_sync(request: Request, u=Depends(current)):
        from .launch.routes import _require_loopback
        from .launch.process import GAMES
        _require_loopback(request)
        if GAMES.running():
            raise HTTPException(409, "游戏正在运行，请先停止再安装光影包")
        with db.connect() as c:
            state = draft(c, u)
        if not SHADER_SYNC.start(lambda: sync_shaderpacks(state), len(state.get("shaders") or [])):
            raise HTTPException(409, "已有光影包同步任务在进行中")
        return {"task": SHADER_SYNC.snapshot(), "plan": sync_plan(state)}
