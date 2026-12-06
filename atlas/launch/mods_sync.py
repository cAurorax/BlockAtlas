"""Sync the player's current pack draft into ``.minecraft/mods``."""
from __future__ import annotations

import hashlib
import json
import os
import re
import threading
import urllib.error
import urllib.request
import zipfile
import shutil
from pathlib import Path

from backend.security import now

from . import spec

JAR_NAME_RE = re.compile(r"^[\w.+() -]+\.jar$")
MODRINTH_CDN_PREFIX = "https://cdn.modrinth.com/"
DOWNLOAD_TIMEOUT = 30
MAX_MOD_BYTES = 128 * 1024 * 1024


def _file_hash(path: Path, algorithm: str) -> str:
    digest = hashlib.new(algorithm)
    with open(path, "rb") as handle:
        while chunk := handle.read(65536):
            digest.update(chunk)
    return digest.hexdigest().lower()


def _expected_hash(hashes: dict) -> tuple[str, str] | None:
    if not isinstance(hashes, dict):
        return None
    for algo in ("sha512", "sha1"):
        val = hashes.get(algo)
        if isinstance(val, str) and val.strip():
            return algo, val.strip().lower()
    return None


def _entry_filename(slug: str, file_info: dict) -> str:
    raw = str(file_info.get("path") or "").strip()
    name = Path(raw).name if raw else f"{slug}.jar"
    return name


def _is_entry_synced(target: Path, hashes: dict) -> bool:
    if not target.is_file():
        return False
    expected = _expected_hash(hashes)
    if not expected:
        return True
    algo, digest = expected
    try:
        return _file_hash(target, algo) == digest
    except OSError:
        return False


def sync_plan(c, draft_fn, user) -> dict:
    """Compare the user's current pack draft against ``.minecraft/mods``."""
    s = draft_fn(c, user)
    cat = {k: json.loads(v) for k, v in c.execute("SELECT slug,data FROM resources")}
    cat.update(s.get("pins") or {})

    mods_dir = spec.minecraft_dir() / "mods"
    items: list[dict] = []
    expected_names: set[str] = set()
    synced_count = 0
    missing_count = 0

    for slug in s.get("mods") or []:
        entry = cat.get(slug) or {}
        file_info = entry.get("file") or {}
        filename = _entry_filename(slug, file_info)
        hashes = file_info.get("hashes") or {}
        downloads = file_info.get("downloads") or []
        url = str(downloads[0]) if downloads else ""
        target = mods_dir / filename

        if not JAR_NAME_RE.fullmatch(filename) or not url.startswith(MODRINTH_CDN_PREFIX):
            status = "invalid"
            missing_count += 1
        else:
            expected_names.add(filename)
            if not target.is_file():
                status = "missing"
                missing_count += 1
            elif _is_entry_synced(target, hashes):
                status = "synced"
                synced_count += 1
            else:
                status = "outdated"
                missing_count += 1

        items.append(
            {
                "slug": slug,
                "title": entry.get("title") or slug,
                "version": entry.get("version") or "",
                "filename": filename,
                "size": int(file_info.get("fileSize") or 0),
                "status": status,
            }
        )

    extras: list[dict] = []
    if mods_dir.is_dir():
        for path in sorted(mods_dir.iterdir(), key=lambda p: p.name.lower()):
            if path.is_file() and path.suffix.lower() == ".jar" and path.name not in expected_names:
                try:
                    size = path.stat().st_size
                except OSError:
                    size = 0
                extras.append({"filename": path.name, "size": size})

    return {
        "mods_dir": str(mods_dir),
        "total_selected": len(items),
        "synced_count": synced_count,
        "missing_count": missing_count,
        "extra_count": len(extras),
        "in_sync": missing_count == 0 and len(extras) == 0,
        "items": items,
        "extras": extras,
    }


class SyncTask:
    """Thread-safe progress record for background Mod synchronization."""

    def __init__(self):
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self.reset()

    def reset(self) -> None:
        with self._lock:
            self.status = "idle"  # idle|running|success|failed
            self.detail = ""
            self.current = 0
            self.total = 0
            self.downloaded = 0
            self.skipped = 0
            self.removed = 0
            self.error = ""
            self.started_at = ""
            self.finished_at = ""
            self.version = getattr(self, "version", 0) + 1

    def snapshot(self) -> dict:
        with self._lock:
            return {
                "status": self.status,
                "detail": self.detail,
                "current": self.current,
                "total": self.total,
                "percent": int(self.current * 100 / self.total) if self.total else 0,
                "downloaded": self.downloaded,
                "skipped": self.skipped,
                "removed": self.removed,
                "error": self.error,
                "started_at": self.started_at,
                "finished_at": self.finished_at,
                "version": self.version,
            }

    def update(self, **fields) -> None:
        with self._lock:
            for key, value in fields.items():
                setattr(self, key, value)
            self.version += 1

    def start(self, job, total: int = 0) -> bool:
        with self._lock:
            if self.status == "running":
                return False
            self.status = "running"
            self.detail = "准备同步 Mod"
            self.current = 0
            self.total = total
            self.downloaded = 0
            self.skipped = 0
            self.removed = 0
            self.error = ""
            self.started_at = now()
            self.finished_at = ""
            self.version += 1
        self._thread = threading.Thread(target=job, daemon=True)
        self._thread.start()
        return True


MOD_SYNC = SyncTask()


def _download_bytes(url: str) -> bytes:
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "BlockAtlas-ModSync/1.0"},
    )
    with urllib.request.urlopen(req, timeout=DOWNLOAD_TIMEOUT) as response:
        data = response.read(MAX_MOD_BYTES + 1)
    if len(data) > MAX_MOD_BYTES:
        raise ValueError("单个 Mod 文件体积超过上限（128 MB）")
    return data


def sync_mods_to_dir(
    entries: list[dict],
    remove_extra: bool = False,
    task: SyncTask | None = None,
    downloader=None,
) -> dict:
    """Download missing/outdated Mod jars into ``.minecraft/mods`` with hash checks."""
    task = task or MOD_SYNC
    fetch = downloader or _download_bytes
    mods_dir = spec.minecraft_dir() / "mods"
    mods_dir.mkdir(parents=True, exist_ok=True)
    total = len(entries)

    try:
        task.update(
            status="running",
            detail="正在校验草稿文件清单",
            current=0,
            total=total,
            downloaded=0,
            skipped=0,
            removed=0,
            error="",
            started_at=now(),
            finished_at="",
        )
        expected_names: set[str] = set()
        prepared: list[tuple[dict, str, str, dict]] = []
        for entry in entries:
            slug = str(entry.get("slug") or "")
            file_info = entry.get("file") or {}
            filename = _entry_filename(slug, file_info)
            downloads = file_info.get("downloads") or []
            url = str(downloads[0]) if downloads else ""
            if not JAR_NAME_RE.fullmatch(filename):
                raise ValueError(f"{entry.get('title') or slug} 的文件名不合法：{filename}")
            if not url.startswith(MODRINTH_CDN_PREFIX):
                raise ValueError(f"{entry.get('title') or slug} 缺少有效的 Modrinth 下载链接")
            expected_names.add(filename)
            prepared.append((entry, filename, url, file_info.get("hashes") or {}))

        downloaded = 0
        skipped = 0
        for idx, (entry, filename, url, hashes) in enumerate(prepared, 1):
            title = entry.get("title") or entry.get("slug") or filename
            target = mods_dir / filename
            if _is_entry_synced(target, hashes):
                skipped += 1
                task.update(
                    current=idx,
                    skipped=skipped,
                    detail=f"已存在且校验通过：{title}",
                )
                continue

            task.update(detail=f"正在下载 {title} ({idx}/{total})")
            payload = fetch(url)
            expected = _expected_hash(hashes)
            if expected:
                algo, digest = expected
                actual = hashlib.new(algo, payload).hexdigest().lower()
                if actual != digest:
                    raise ValueError(f"{title} 文件校验失败（{algo} 不匹配）")

            part = mods_dir / f".{filename}.{os.getpid()}.part"
            try:
                part.write_bytes(payload)
                os.replace(part, target)
            finally:
                if part.exists():
                    part.unlink(missing_ok=True)

            downloaded += 1
            task.update(
                current=idx,
                downloaded=downloaded,
                detail=f"已安装 {title}",
            )

        # Disable older Iris/Sodium files only when the draft contains their
        # replacement. Keeping both versions makes Fabric reject startup.
        selected_ids = {str(x.get('slug') or '').lower() for x in entries} & {'iris', 'sodium'}
        if selected_ids:
            for old in mods_dir.glob('*.jar'):
                if old.name in expected_names:
                    continue
                try:
                    with zipfile.ZipFile(old) as archive:
                        if archive.getinfo('fabric.mod.json').file_size > 1024 * 1024:
                            continue
                        meta = json.loads(archive.read('fabric.mod.json'))
                    if str(meta.get('id') or '').lower() not in selected_ids:
                        continue
                    backup = mods_dir / '.blockatlas-disabled'
                    backup.mkdir(exist_ok=True)
                    dest = backup / old.name
                    if dest.exists():
                        dest = backup / (old.stem + '-' + os.urandom(4).hex() + old.suffix)
                    shutil.move(str(old), str(dest))
                except (OSError, ValueError, KeyError, zipfile.BadZipFile):
                    continue
        removed = 0
        if remove_extra and mods_dir.is_dir():
            for path in list(mods_dir.iterdir()):
                if path.is_file() and path.suffix.lower() == ".jar" and path.name not in expected_names:
                    path.unlink()
                    removed += 1

        summary = f"同步完成：新安装 {downloaded} 个，跳过已同步 {skipped} 个"
        if removed:
            summary += f"，清理旧 Mod {removed} 个"
        task.update(
            status="success",
            current=total,
            downloaded=downloaded,
            skipped=skipped,
            removed=removed,
            detail=summary,
            finished_at=now(),
        )
    except Exception as exc:  # noqa: BLE001 - surface reason cleanly to UI
        task.update(
            status="failed",
            error=str(exc)[:400] or exc.__class__.__name__,
            detail="同步失败",
            finished_at=now(),
        )
    return task.snapshot()
