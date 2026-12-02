"""Version pin, filesystem layout and optional-dependency loader.

Every sibling module reaches these through ``spec`` (``spec.minecraft_dir()``
and friends) so there is a single patch point for tests.
"""
from __future__ import annotations

import os
import re
from pathlib import Path

from fastapi import HTTPException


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


def root_dir() -> Path:
    """Shared Minecraft directory, mirroring the launcher layout."""
    base = os.environ.get("ATLAS_MVP_ROOT")
    if base:
        return Path(base).expanduser().resolve()
    return Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "BlockAtlas" / "mvp"


def minecraft_dir() -> Path:
    return root_dir() / ".minecraft"


def _mcl():
    try:
        import minecraft_launcher_lib as mcl
    except ImportError as exc:  # optional dependency, keep the app importable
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
