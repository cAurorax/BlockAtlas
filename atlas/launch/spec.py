"""Version pin, filesystem layout and optional-dependency loader.

Every sibling module reaches these through ``spec`` (``spec.minecraft_dir()``
and friends) so there is a single patch point for tests.
"""
from __future__ import annotations

import os
import re
import tempfile
import threading
from pathlib import Path

# Shared by the launcher, worlds, multiplayer and content sync. A directory
# change must not race another operation that uses the active installation.
launch_lock = threading.RLock()

MINECRAFT_VERSION = "1.20.1"
LOADER = "fabric"
LOADER_VERSION = "0.19.4"
LAUNCH_VERSION = f"fabric-loader-{LOADER_VERSION}-{MINECRAFT_VERSION}"

MEMORY_MIN = 1024
MEMORY_MAX = 32768
WIDTH_MIN = 640
HEIGHT_MIN = 480
SIZE_MAX = 7680
JVM_ARGS_MAX = 2000
# Flags that would fight the dedicated settings above (heap size) or break the
# command layout the launcher builds (class path / main class / module mode).
JVM_HEAP_FLAGS = (
    "-Xms",
    "-Xmx",
    "-Xmn",
    "-XX:InitialHeapSize",
    "-XX:MaxHeapSize",
    "-XX:MinHeapSize",
)
JVM_RESERVED_FLAGS = (
    "-cp",
    "-classpath",
    "--class-path",
    "-jar",
    "-p",
    "--module-path",
    "-m",
    "--module",
)
USERNAME_RE = re.compile(r"[A-Za-z0-9_]{1,16}")

# Java discovery: launcher runtimes first, then common vendor install roots.
JAVA_SEARCH_ROOTS = (
    r"C:\Program Files\Java",
    r"C:\Program Files\Eclipse Adoptium",
    r"C:\Program Files\Microsoft",
    r"C:\Program Files\Amazon Corretto",
    r"C:\Program Files\Zulu",
    r"C:\Program Files\BellSoft",
    r"C:\Program Files (x86)\Java",
    r"C:\Program Files (x86)\Eclipse Adoptium",
)
JAVA_SCAN_LIMIT = 40
JAVA_RELEASE_TIMEOUT = 8


def default_root() -> Path:
    base = os.environ.get("ATLAS_MVP_ROOT")
    if base:
        return Path(base).expanduser().resolve()
    return Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "BlockAtlas" / "mvp"


def root_dir() -> Path:
    """One install per launcher. Re-read the small pointer for the CLI and Web."""
    base = default_root()
    try:
        value = (base / ".blockatlas-install-root").read_text(encoding="utf-8").strip()
    except FileNotFoundError:
        return base
    return Path(value) if value else base


def instance_id(root: Path | None = None) -> str:
    """Stable identity for an installation, including Windows path aliases."""
    import hashlib

    canonical = os.path.normcase(str((root or root_dir()).resolve()))
    return hashlib.sha256(os.fsencode(canonical)).hexdigest()


def validated_root(value: str) -> Path:
    """Validate and canonicalize an installation without selecting or creating it."""
    from fastapi import HTTPException

    base = default_root()
    value = value.strip()
    if value and (not Path(value).is_absolute() or value.startswith(("\\\\", "//"))
                  or os.pathsep in value or any(ord(c) < 32 for c in value)):
        raise HTTPException(422, "请选择本机绝对路径，不能包含路径列表分隔符")
    try:
        path = Path(value) if value else base
        if path.name.lower() == ".minecraft":
            path = path.parent
        if os.name == "nt" and any(getattr(os.path, "isreserved", lambda _: False)(part) for part in path.parts[1:]):
            raise HTTPException(422, "安装路径包含无效字符")
        path = path.resolve()
        target = path / ".minecraft"
        if target.is_symlink() or getattr(target, "is_junction", lambda: False)():
            raise HTTPException(422, "请直接选择游戏目录，不要使用目录链接")
        ancestor = next(p for p in (target, *target.parents) if p.exists())
        if not ancestor.is_dir() or not os.access(ancestor, os.W_OK):
            raise HTTPException(422, "安装目录不存在或无法写入，请重新选择")
        return path
    except (StopIteration, OSError, ValueError, RuntimeError) as exc:
        raise HTTPException(422, "请检查安装路径和写入权限") from exc


def set_root(value: str) -> None:
    """Point future operations at a new installation without moving any data."""
    from fastapi import HTTPException

    base = default_root()
    path = validated_root(value)
    try:
        base.mkdir(parents=True, exist_ok=True)
        config = base / ".blockatlas-install-root"
        if path == base:
            config.unlink(missing_ok=True)
            return
        with tempfile.NamedTemporaryFile(dir=base, delete=False, suffix=".tmp") as f:
            tmp = Path(f.name)
        try:
            tmp.write_text(str(path), encoding="utf-8")
            tmp.replace(config)
        finally:
            tmp.unlink(missing_ok=True)
    except (StopIteration, OSError, ValueError, RuntimeError) as exc:
        raise HTTPException(422, "无法保存安装目录，请检查路径和写入权限") from exc


def minecraft_dir() -> Path:
    return root_dir() / ".minecraft"


def _mcl():
    try:
        import minecraft_launcher_lib as mcl
    except ImportError as exc:  # optional dependency, keep the app importable
        from fastapi import HTTPException

        raise HTTPException(
            503,
            "缺少 minecraft-launcher-lib，请执行 pip install -r requirements.txt 后重启服务",
        ) from exc
    return mcl


def offline_uuid(name: str) -> str:
    """Stable offline UUID, same scheme as mainstream launchers."""
    import hashlib
    import uuid

    digest = bytearray(hashlib.md5(f"OfflinePlayer:{name}".encode("utf-8")).digest())
    digest[6] = (digest[6] & 0x0F) | 0x30
    digest[8] = (digest[8] & 0x3F) | 0x80
    return str(uuid.UUID(bytes=bytes(digest)))
