"""Plan and transactionally mirror the selected Mod and shader archives."""
from __future__ import annotations

import hashlib
import io
import json
import os
import re
import tempfile
import threading
import urllib.request
import zipfile
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from atlas.packs.dependencies.engine import analyze, errors
from atlas.packs.dependencies.metadata import INVALID, read_manifest
from atlas.packs.foundation import FABRIC_API, fabric_release
from backend.auth.security import now

from . import spec
from .verify_downloads import verify_downloads

KINDS = {"mods": (".jar",), "shaderpacks": (".zip", ".shaderpack")}
LABELS = {"mods": "Mod", "shaderpacks": "光影包"}
LIMITS = {"mods": 128 * 1024 * 1024, "shaderpacks": 512 * 1024 * 1024}
BACKUPS = ".blockatlas-backups"
CHUNK = 64 * 1024


def _check_path(path):
    if path.is_symlink() or getattr(path, "is_junction", lambda: False)():
        raise ValueError(f"请先移除或改用实际目录，不能同步链接：{path.name}")


def _inventory(root, kind):
    """Only top-level game archives are managed. Ignore directories and configs."""
    _check_path(root)
    folder = root / kind
    _check_path(folder)
    files = {}
    if folder.exists():
        for path in sorted(folder.iterdir(), key=lambda p: p.name.casefold()):
            if path.suffix.lower() not in KINDS[kind]:
                continue
            _check_path(path)
            if not path.is_file():
                continue
            key = path.name.casefold()
            if key in files:
                raise ValueError(f"存在仅大小写不同的文件：{path.name}")
            stat = path.stat()
            files[key] = (path.name, stat.st_size, stat.st_mtime_ns, stat.st_ino)
    return files


def _hashes(entry):
    raw = (entry.get("file") or {}).get("hashes") or {}
    return {a: str(raw[a]).lower() for a in ("sha512", "sha1") if raw.get(a)}


def _verified(path, hashes):
    digests = {a: hashlib.new(a) for a in hashes}
    with path.open("rb") as stream:
        while data := stream.read(CHUNK):
            for digest in digests.values():
                digest.update(data)
    return bool(hashes) and all(digests[a].hexdigest() == v for a, v in hashes.items())


def _fabric_metadata(path):
    try:
        with zipfile.ZipFile(path) as jar:
            meta = jar.getinfo("fabric.mod.json")
            if meta.file_size <= 256 * 1024:
                data = json.loads(jar.read(meta))
                if isinstance(data, dict):
                    return data
    except (KeyError, ValueError, RuntimeError, zipfile.BadZipFile, NotImplementedError):
        pass
    return {}


def verify_jars(paths, java=None):
    installed = {}
    for path in paths:
        if path.name.startswith("."):
            continue
        try:
            meta = read_manifest(path)
        except INVALID as exc:
            raise ValueError(f"无法读取 {path.name} 的 Fabric 清单，请确认文件完整并适用于 Fabric。") from exc
        installed[path.name] = {"title": meta["id"], "fabric": meta}
    report = analyze(installed, installed, managed=False, java=java)
    problems = errors(report)
    if problems:
        raise ValueError(problems[0]["message"] + "。请在工作台检查「依赖与冲突」后再同步。")
    return report


def check_installed(java=None):
    root = spec.minecraft_dir()
    return verify_jars((root / "mods" / item[0] for item in _inventory(root, "mods").values()), java)


def _installed_api(folder, found, name, size, hashes, *, allow_other):
    """Recognise a renamed jar by digest, never by a filename prefix."""
    if name.casefold() in found:
        return name
    for filename, length, *_ in found.values():
        if length == size and _verified(folder / filename, hashes):
            return filename
    if allow_other:
        # A player may already use another release for this Minecraft version.
        # Only accept its own top-level mod id, not a bundled fabric submodule.
        for filename, *_ in found.values():
            data = _fabric_metadata(folder / filename)
            if data.get("id") == FABRIC_API and str(data.get("version")).endswith("+" + spec.MINECRAFT_VERSION):
                return filename
    return name


def _source(entry, kind):
    f = entry.get("file") or {}
    local = entry.get("local_path") or entry.get("file_path")
    if kind == "shaderpacks" and local and Path(local).is_file():
        return Path(local)
    return next((url for url in f.get("downloads") or []
                 if isinstance(url, str) and url.startswith("https://cdn.modrinth.com/")), None)


def _open_download(url):
    request = urllib.request.Request(url, headers={"User-Agent": "BlockAtlas-DirectorySync/1.0"})
    return urllib.request.urlopen(request, timeout=30)


@dataclass
class Transfer:
    kind: str
    name: str
    title: str
    size: int
    source: Path | str
    hashes: dict
    slug: str


class Batch:
    """A preview and the precise set of files its confirmation can affect."""

    def __init__(self, groups, *, remove_extra=True):
        self.root = spec.minecraft_dir()
        self.groups = groups
        self.remove_extra = remove_extra
        self.pack = None
        self.original = {}
        self.plans = {}
        self.transfers: list[Transfer] = []
        self.replaced: list[Path] = []
        self.invalid = []
        for kind, entries in groups.items():
            found = self.original[kind] = _inventory(self.root, kind)
            items, wanted = [], set()
            for slug, entry in entries.items():
                f = entry.get("file") or {}
                name = Path(str(f.get("path") or entry.get("filename") or slug + KINDS[kind][0]).replace("\\", "/")).name
                title = entry.get("title") or slug
                size = int(f.get("fileSize") or 0)
                hashes = _hashes(entry)
                installed_api = False
                if kind == "mods" and slug == FABRIC_API:
                    installed = _installed_api(self.root / kind, found, name, size, hashes,
                                               allow_other=not self.remove_extra)
                    installed_api = installed != name
                    name = installed
                key = name.casefold()
                valid = (key.endswith(KINDS[kind]) and not re.search(r'[:*?"<>|\x00-\x1f]', name)
                         and not getattr(os.path, "isreserved", lambda _: False)(name)
                         and key not in wanted and hashes and 0 <= size <= LIMITS[kind])
                wanted.add(key)
                current = found.get(key)
                if not valid:
                    status = "invalid"
                elif current and (installed_api or _verified(self.root / kind / current[0], hashes)):
                    status = "synced"
                else:
                    source = _source(entry, kind)
                    if not source:
                        status = "invalid"
                    else:
                        status = "outdated" if current else "missing"
                        if current:
                            self.replaced.append(Path(kind, current[0]))
                        self.transfers.append(Transfer(kind, name, title, size, source, hashes, slug))
                if status == "invalid":
                    self.invalid.append(title)
                items.append({"slug": slug, "title": title, "version": entry.get("version") or "",
                              "filename": name, "size": size, "status": status})

            extras = [{"filename": v[0], "size": v[1]} for k, v in found.items() if k not in wanted]
            if remove_extra:
                self.replaced.extend(Path(kind, x["filename"]) for x in extras)
            synced = sum(item["status"] == "synced" for item in items)
            self.plans[kind] = {
                f"{kind}_dir": str(self.root / kind), "items": items, "extras": extras,
                "total_selected": len(items), "synced_count": synced, "missing_count": len(items) - synced,
                "extra_count": len(extras), "in_sync": synced == len(items) and not extras,
            }
        self.revision = self.fingerprint(self.original, groups)

    def fingerprint(self, inventory, groups):
        content = json.dumps([str(self.root), inventory, groups], sort_keys=True, default=str)
        return hashlib.sha256(content.encode()).hexdigest()

    def _selected_files(self):
        mods = dict(self.groups.get("mods", {}))
        for item in self.plans.get("mods", {}).get("items", []):
            if item["status"] != "synced":
                continue
            key = item["slug"]
            path = self.root / "mods" / self.original["mods"][item["filename"].casefold()][0]
            try:
                mods[key] = {**mods[key], "fabric": read_manifest(path)}
            except INVALID as exc:
                raise ValueError(f"无法读取 {path.name} 的 Fabric 清单，请重新选择文件。") from exc
        return mods

    def preview(self):
        mods = self._selected_files()
        report = analyze(mods, mods)
        if errors(report):
            raise ValueError(errors(report)[0]["message"] + "。请在工作台检查依赖与冲突。")
        if self.invalid:
            raise ValueError(
                "组件缺少有效的版本、文件校验或下载信息，请重新选择：" + "、".join(self.invalid[:3])
            )
        _check_path(self.root / BACKUPS)
        return {
            "validation": report,
            "revision": self.revision,
            "plans": self.plans,
            "backup_root": str(self.root / BACKUPS),
        }

    def _publish(self, staging, read_groups):
        # Recheck after downloading so a stale confirmation cannot remove a new
        # user file or apply a different draft. Keep originals until rollback ends.
        if self.root != spec.minecraft_dir():
            raise ValueError("游戏目录已切换，请重新同步")
        current = {kind: _inventory(self.root, kind) for kind in self.groups}
        if self.revision != self.fingerprint(current, read_groups() if read_groups else self.groups):
            raise ValueError("草稿或游戏目录已变更，请重新预览")
        if "mods" in self.groups:
            removed = set(self.replaced)
            paths = [
                self.root / "mods" / row[0]
                for row in current["mods"].values()
                if Path("mods", row[0]) not in removed
            ]
            paths.extend(staging / "mods" / t.name for t in self.transfers if t.kind == "mods")
            verify_jars(paths)
        for kind in self.groups:
            (self.root / kind).mkdir(exist_ok=True)
        backup = None
        if self.replaced:
            folder = self.root / BACKUPS
            _check_path(folder)
            folder.mkdir(exist_ok=True)
            backup = Path(tempfile.mkdtemp(dir=folder, prefix=datetime.now().strftime("%Y%m%d-%H%M%S-")))
            for kind in self.groups:
                (backup / kind).mkdir()
        moved, installed = [], []
        try:
            for relative in self.replaced:
                (self.root / relative).rename(backup / relative)
                moved.append(relative)
            for transfer in self.transfers:
                relative = Path(transfer.kind, transfer.name)
                target = self.root / relative
                if target.exists() or target.is_symlink():
                    raise ValueError(f"文件已变更，请重新预览：{target.name}")
                (staging / relative).rename(target)
                installed.append(relative)
        except Exception:
            for relative in reversed(installed):
                (self.root / relative).rename(staging / relative)
            for relative in reversed(moved):
                (backup / relative).rename(self.root / relative)
            raise
        return str(backup) if backup else ""

    def execute(self, task, *, read_groups=None, downloader=None, install=None):
        try:
            self.preview()
            total = len(self.transfers)
            skipped = sum(x["synced_count"] for x in self.plans.values())
            sizes = [file.size for file in self.transfers]
            task.update(status="running", total=total, skipped=skipped, detail="准备同步")
            remote = [file for file in self.transfers if isinstance(file.source, str)]
            if remote:
                task.update(detail="联网核验所选版本、依赖和文件哈希")
                verify_downloads({**self.groups,"mods":self._selected_files()}, remote)
            self.root.mkdir(exist_ok=True, parents=True)
            with tempfile.TemporaryDirectory(dir=self.root, prefix=".blockatlas-sync-") as tmp:
                staging = Path(tmp)
                for kind in self.groups:
                    (staging / kind).mkdir()
                complete = 0
                for i, file in enumerate(self.transfers):
                    local = isinstance(file.source, Path)
                    label = ("复制" if local else "下载") + LABELS[file.kind]
                    task.update(detail=f"{label} · {file.title}", current=i, group=file.kind, file_percent=0)
                    if local:
                        stream = file.source.open("rb")
                    elif downloader:
                        stream = io.BytesIO(downloader(file.source))
                    else:
                        stream = _open_download(file.source)
                    with stream as src, (staging / file.kind / file.name).open("xb") as dst:
                        size = int(getattr(src, "headers", {}).get("Content-Length") or file.size)
                        sizes[i] = size
                        estimated = sum(sizes) if all(sizes) else 0
                        digests = {a: hashlib.new(a) for a in file.hashes}
                        received = 0
                        while data := src.read(CHUNK):
                            if install:
                                install.checkpoint()
                            received += len(data)
                            if received > LIMITS[file.kind]:
                                raise ValueError(f"{file.title} 超过文件大小上限")
                            for digest in digests.values():
                                digest.update(data)
                            dst.write(data)
                            if install:
                                install.advance(len(data), detail=file.name)
                            fraction = min(1, received / size) if size else 0
                            ratio = (complete + received) / estimated if estimated else (i + fraction) / total
                            task.update(percent=min(99, int(100 * ratio)), file_percent=int(fraction * 100),
                                        bytes_done=complete + received, bytes_total=estimated)
                    if not all(digests[a].hexdigest() == v for a, v in file.hashes.items()):
                        raise ValueError(f"{file.title} 文件校验失败，请重新选择该版本")
                    sizes[i] = received
                    complete += received
                    task.update(current=i + 1, downloaded=i + 1, file_percent=100)
                task.update(detail="应用目录变更", percent=99, group="")
                if install:
                    install.checkpoint()
                with spec.launch_lock:
                    backup = self._publish(staging, read_groups)
            removed = len(self.replaced) - sum(x["status"] == "outdated"
                                             for plan in self.plans.values() for x in plan["items"])
            task.update(status="success", percent=100, removed=removed, backup=backup, finished_at=now(),
                        detail=f"同步完成 · 写入 {total} 个，保留 {skipped} 个，移除 {removed} 个")
        except Exception as exc:
            task.update(status="failed", error=str(exc)[:400] or exc.__class__.__name__,
                        detail="同步失败", finished_at=now())
        return task.snapshot()


class SyncTask:
    """The directory belongs to the launcher, not the tab that started a transfer."""

    def __init__(self):
        self._lock = threading.RLock()
        self.reset()

    def reset(self):
        with self._lock:
            self.data = dict(status="idle", detail="", current=0, total=0, percent=0, group="", file_percent=0,
                             bytes_done=0, bytes_total=0, downloaded=0, skipped=0, removed=0, backup="",
                             error="", started_at="", finished_at="", version=0)
            self.owner = None
            self.journal = None

    def snapshot(self, user=None):
        with self._lock:
            if user is not None and self.owner and user["id"] != self.owner:
                if self.data["status"] != "running":
                    return {"status": "idle"}
                return {"status": "running", "percent": self.data["percent"], "detail": "其他账号正在同步"}
            return dict(self.data)

    def update(self, **fields):
        with self._lock:
            self.data.update(fields)
            self.data["version"] += 1
            if self.journal:
                self.journal.record(self.data)

    def start(self, batch, user, read_groups=None, *, journal=None):
        with self._lock:
            if self.data["status"] == "running":
                return False
            self.reset()
            self.owner = user["id"]
            self.journal = journal
            if journal:
                self.data["task_id"] = journal.id
            try:
                self.update(status="running", started_at=now(), detail="准备同步", total=len(batch.transfers))
                threading.Thread(target=batch.execute, args=(self,), kwargs={"read_groups": read_groups},
                                 daemon=True, name="atlas-sync").start()
            except Exception:
                if journal and journal.status:
                    self.update(status="failed", detail="同步线程启动失败", finished_at=now())
                else:
                    self.reset()
                raise
            return True


MOD_SYNC = SyncTask()


def selected(c, draft_fn, user):
    return groups_for(c, draft_fn(c, user))


def groups_for(c, draft):
    # Split clients already supply every pin. Standalone installs can still
    # have unpinned defaults; fetch only the missing rows, not the whole catalog.
    catalog = dict(draft.get("pins") or {})
    catalog[FABRIC_API] = fabric_release()
    missing = [k for k in draft.get("mods") or [] if k not in catalog]
    for start in range(0, len(missing), 400):
        chunk = missing[start:start + 400]
        marks = ",".join("?" for _ in chunk)
        for key, data in c.execute(f"SELECT slug,data FROM resources WHERE slug IN ({marks})", chunk):
            catalog[key] = json.loads(data)
    return {"mods": {**{slug: catalog.get(slug) or {} for slug in draft.get("mods") or []},
                     FABRIC_API: catalog[FABRIC_API]},
            "shaderpacks": {slug: (draft.get("shader_pins") or {}).get(slug) or {}
                            for slug in draft.get("shaders") or []}}


def sync_plan(c, draft_fn, user):
    # A linked or inaccessible mods folder must not prevent the player from
    # opening launcher settings and choosing another installation.
    try:
        return Batch({"mods": selected(c, draft_fn, user)["mods"]}).plans["mods"]
    except (ValueError, OSError) as exc:
        return {"in_sync": False, "error": str(exc)}


def sync_mods_to_dir(entries, remove_extra=False, task=None, downloader=None):
    """Single-directory adapter retained for existing integrations."""
    mods = {item["slug"]: item for item in entries}
    mods[FABRIC_API] = fabric_release()
    batch = Batch({"mods": mods}, remove_extra=remove_extra)
    return batch.execute(task or MOD_SYNC, downloader=downloader)


def ensure_fabric_api(*, install=None):
    """Repair only Fabric API. Never mirror the player's draft during launch."""
    release = fabric_release()
    batch = Batch({"mods": {FABRIC_API: release}}, remove_extra=False)
    batch.preview()
    if not batch.transfers:
        return
    if install:
        install.checkpoint()
        install.advance(total=install.total + batch.transfers[0].size, stage="安装 Fabric API",
                        detail="核验 Fabric API " + release["version"])
    result = batch.execute(SyncTask(), install=install)
    if result["status"] != "success":
        raise ValueError("Fabric API 自动安装失败：" + result["error"])
