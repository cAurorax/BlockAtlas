"""Local Java discovery, vendor probing and runtime catalog."""
from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path

from backend.auth.security import now

from . import spec

# --------------------------------------------------------------------------- #
# Java discovery
# --------------------------------------------------------------------------- #


def _java_release(executable: Path) -> dict:
    """Read ``java -XshowSettings:properties -version`` for vendor/version info."""
    info = {"version": "", "vendor": "", "arch": ""}
    try:
        done = subprocess.run(
            [str(executable), "-XshowSettings:properties", "-version"],
            capture_output=True,
            timeout=spec.JAVA_RELEASE_TIMEOUT,
        )
    except (OSError, subprocess.SubprocessError):
        return info
    text = (done.stderr or b"").decode("utf-8", "replace")
    for line in text.splitlines():
        stripped = line.strip()
        for key, label in (
            ("java.version = ", "version"),
            ("java.vendor = ", "vendor"),
            ("os.arch = ", "arch"),
        ):
            if stripped.startswith(key):
                info[label] = stripped[len(key):].strip()
    return info


def _major(version: str) -> int:
    """Normalise a Java version string to its feature release (8, 17, 21, …).

    Java ≤ 8 reports ``1.8.0_401`` / ``1.7.0_80``, so the leading ``1`` is a
    scheme marker rather than the feature version.
    """
    parts = re.findall(r"\d+", version or "")
    if not parts:
        return 0
    first = int(parts[0])
    if first == 1 and len(parts) > 1:
        return int(parts[1])
    return first


def _candidate_paths() -> list[Path]:
    found: list[Path] = []
    seen: set[str] = set()

    def add(path: Path):
        try:
            resolved = path.resolve()
        except OSError:
            return
        key = str(resolved).lower()
        if key in seen or not resolved.is_file():
            return
        seen.add(key)
        found.append(resolved)

    # 1. Mojang runtime bundled under the shared Minecraft directory.
    for runtime_entry in sorted((spec.minecraft_dir() / "runtime").glob("*/windows-x64/*/bin/java.exe")):
        add(runtime_entry)

    # 2. PATH and JAVA_HOME.
    for name in ("java.exe", "java"):
        hit = shutil.which(name)
        if hit:
            add(Path(hit))
    home = os.environ.get("JAVA_HOME")
    if home:
        add(Path(home) / "bin" / "java.exe")
        add(Path(home) / "bin" / "java")

    # 3. Common vendor install roots (one level deep for the jdk dir).
    for base in spec.JAVA_SEARCH_ROOTS:
        base_path = Path(base)
        if not base_path.is_dir():
            continue
        for child in sorted(base_path.iterdir()):
            if child.is_dir():
                add(child / "bin" / "java.exe")
                add(child / "jre" / "bin" / "java.exe")
                for nested in sorted(child.glob("*/bin/java.exe")):
                    add(nested)
    return found[:spec.JAVA_SCAN_LIMIT]


def scan_java() -> list[dict]:
    """Discover local Java executables, newest major version first."""
    # _candidate_paths already resolves symlinks for each executable.
    mojang_root = spec.minecraft_dir().resolve()
    rows = []
    for executable in _candidate_paths():
        release = _java_release(executable)
        major = _major(release["version"])
        rows.append(
            {
                "path": str(executable),
                "version": release["version"],
                "vendor": release["vendor"],
                "arch": release["arch"],
                "major": major,
                "source": "mojang" if executable.is_relative_to(mojang_root) else "system",
            }
        )
    rows.sort(key=lambda row: (-row["major"], row["path"].lower()))
    return rows


def java_catalog(c) -> list[dict]:
    """Every Java runtime this install has ever seen, newest major first."""
    return [
        {
            "path": row["path"],
            "version": row["version"],
            "vendor": row["vendor"],
            "arch": row["arch"],
            "major": row["major"],
            "source": row["source"],
            "seen_at": row["seen_at"],
        }
        for row in c.execute(
            "SELECT path,version,vendor,arch,major,source,seen_at"
            " FROM java_runtimes ORDER BY major DESC, path"
        )
    ]


def remember_java(c, rows: list[dict]) -> None:
    for row in rows:
        c.execute(
            "INSERT INTO java_runtimes(path,version,vendor,arch,major,source,seen_at)"
            " VALUES(?,?,?,?,?,?,?)"
            " ON CONFLICT(path) DO UPDATE SET version=excluded.version,"
            " vendor=excluded.vendor,arch=excluded.arch,major=excluded.major,"
            " source=excluded.source,seen_at=excluded.seen_at",
            (
                row["path"],
                row["version"],
                row["vendor"],
                row["arch"],
                row["major"],
                row["source"],
                now(),
            ),
        )


def resolve_java(c, preferred: str = "") -> str:
    """Pick the Java executable for launch.

    Order: the player's explicit choice if still present, then the Mojang
    runtime that shipped with this Minecraft version (the combination Mojang
    itself tests), then a Java 17–21 install, then anything we know.
    """
    candidates = java_catalog(c)
    known = {row["path"]: row for row in candidates}
    if preferred:
        chosen = known.get(preferred)
        if chosen and Path(preferred).is_file():
            return preferred
    # A freshly installed game already includes a JVM. No manual Java scan
    # should be needed before the first launch or after changing directories.
    bundled = spec.minecraft_dir() / "runtime" / "java-runtime-gamma"
    if os.name == "nt":
        bundled_paths = bundled.glob("windows-*/java-runtime-gamma/bin/java.exe")
    else:
        bundled_paths = bundled.glob("*/java-runtime-gamma/**/bin/java")
    for candidate in sorted(bundled_paths):
        if candidate.is_file():
            return str(candidate)
    # Mojang ships java-runtime-gamma (17) for 1.20.1; it is the safest pick.
    for row in candidates:
        if row["source"] == "mojang" and 17 <= row["major"] <= 21 and Path(row["path"]).is_file():
            return row["path"]
    for row in candidates:
        if 17 <= row["major"] <= 21 and Path(row["path"]).is_file():
            return row["path"]
    for row in candidates:
        if row["major"] >= 17 and Path(row["path"]).is_file():
            return row["path"]
    for row in candidates:
        if Path(row["path"]).is_file():
            return row["path"]
    return ""
