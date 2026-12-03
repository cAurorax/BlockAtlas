"""Heap planning from physical memory and the number of mods."""
from __future__ import annotations

import os

from . import spec


# --------------------------------------------------------------------------- #
# Memory planning
# --------------------------------------------------------------------------- #


def machine_info() -> dict:
    """Total and available physical memory in MB, plus the logical CPU count."""
    total_mb = 0
    available_mb = 0
    try:
        total_mb = int(os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") // (1024 * 1024))
    except (AttributeError, ValueError, OSError):
        total_mb = 0
    if total_mb:
        try:
            available_mb = int(os.sysconf("SC_AVPHYS_PAGES") * os.sysconf("SC_PAGE_SIZE") // (1024 * 1024))
        except (AttributeError, ValueError, OSError):
            available_mb = 0
    if not total_mb and os.name == "nt":
        total_mb, available_mb = _windows_memory()
    return {
        "total_mb": total_mb,
        "available_mb": available_mb or total_mb,
        "cpus": os.cpu_count() or 1,
    }


def memory_ceiling(machine: dict | None = None) -> int:
    """Largest heap this machine should ever be asked for.

    The JVM reserves the whole -Xmx, so planning more than the machine can
    back leads to a failed allocation or heavy swapping.  We cap manual input
    at 70% of physical RAM (a little higher than the 60% used for the
    recommendation, because manual means the player insists).
    """
    machine = machine or machine_info()
    total = int(machine.get("total_mb") or 0)
    if not total:
        return spec.MEMORY_MAX
    ceiling = int(total * 0.7) // 256 * 256
    return max(spec.MEMORY_MIN, min(spec.MEMORY_MAX, ceiling))


def _windows_memory() -> tuple[int, int]:
    """Read total/free RAM via ctypes so no extra dependency is needed."""
    try:
        import ctypes

        class MemoryStatus(ctypes.Structure):
            _fields_ = [
                ("dwLength", ctypes.c_ulong),
                ("dwMemoryLoad", ctypes.c_ulong),
                ("ullTotalPhys", ctypes.c_ulonglong),
                ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong),
                ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong),
                ("ullAvailVirtual", ctypes.c_ulonglong),
                ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
            ]

        status = MemoryStatus()
        status.dwLength = ctypes.sizeof(MemoryStatus)
        if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
            return 0, 0
        return (
            int(status.ullTotalPhys // (1024 * 1024)),
            int(status.ullAvailPhys // (1024 * 1024)),
        )
    except Exception:  # noqa: BLE001 - memory stats are advisory only
        return 0, 0


def recommend_memory(mod_count: int, machine: dict | None = None) -> dict:
    """Suggest a heap size from mod count and the machine's own limits.

    Rule of thumb for 1.20.1 + Fabric: the base game needs ~2 GB, and every mod
    adds roughly 60 MB of loader/metadata overhead.  The result is clamped so we
    never hand the JVM more than 60% of physical RAM (the OS, drivers and the
    launcher all need headroom) and never less than the 1024 MB floor.
    """
    machine = machine or machine_info()
    mods = max(0, int(mod_count))
    wanted = 2048 + mods * 60

    total = int(machine.get("total_mb") or 0)
    reasons = [
        f"{mods} 个 Mod 按每个约 60 MB 叠加" if mods else "原版基线 2048 MB",
    ]
    if total:
        ceiling = max(spec.MEMORY_MIN, min(spec.MEMORY_MAX, int(total * 0.6) // 256 * 256))
        wanted = min(wanted, ceiling)
        reasons.append(f"本机 {total // 1024} GB 内存，上限取其 60%（{ceiling} MB）")
        available = int(machine.get("available_mb") or total)
        if available and wanted > available:
            usable = max(spec.MEMORY_MIN, int(available * 0.8) // 256 * 256)
            wanted = min(wanted, usable)
            reasons.append(f"当前可用 {available // 1024} GB，按 80% 收缩到 {usable} MB")
    else:
        wanted = min(wanted, spec.MEMORY_MAX)
        reasons.append("未能读取物理内存，按上限截断")

    suggested = max(spec.MEMORY_MIN, min(spec.MEMORY_MAX, wanted // 256 * 256 or spec.MEMORY_MIN))
    return {
        "suggested_mb": suggested,
        "mod_count": mods,
        "machine": machine,
        "reasons": reasons,
    }
