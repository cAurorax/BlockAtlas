"""Runtime installation, install state and launch-command assembly."""
from __future__ import annotations

import threading
from pathlib import Path

from fastapi import HTTPException

from backend.security import now

from . import memory as ram, settings as settings_store, spec


# --------------------------------------------------------------------------- #
# Runtime installation
# --------------------------------------------------------------------------- #


class InstallTask:
    """One background install of Minecraft + the Fabric loader.

    Progress is kept in memory and read by polling.  ``version`` bumps on every
    change so the UI can tell whether it needs to repaint anything at all —
    that is what keeps the progress bar from flickering.
    """

    def __init__(self):
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self.reset()

    def reset(self) -> None:
        with self._lock:
            self.status = "idle"  # idle|running|success|failed
            self.stage = ""
            self.detail = ""
            self.current = 0
            self.total = 0
            self.error = ""
            self.started_at = ""
            self.finished_at = ""
            self.version = getattr(self, "version", 0) + 1

    def snapshot(self) -> dict:
        with self._lock:
            return {
                "status": self.status,
                "stage": self.stage,
                "detail": self.detail,
                "current": self.current,
                "total": self.total,
                "percent": int(self.current * 100 / self.total) if self.total else 0,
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

    def start(self, job) -> bool:
        """Mark running *before* spawning the thread.

        The POST response carries this snapshot, so the worker must not be the
        one to flip the state — otherwise the reply still says ``idle`` and the
        UI never starts polling.
        """
        with self._lock:
            if self.status == "running":
                return False
            self.status = "running"
            self.stage = ""
            self.detail = "准备开始"
            self.current = 0
            self.total = 2
            self.error = ""
            self.started_at = now()
            self.finished_at = ""
            self.version += 1
        self._thread = threading.Thread(target=job, daemon=True)
        self._thread.start()
        return True


INSTALL = InstallTask()


def _make_callback(task: InstallTask):
    """Adapt minecraft-launcher-lib's callback dict to the task record.

    The library reports ``max``/``progress``/``setStatus`` per download step;
    those numbers restart for every artifact, so the bar would jump backwards.
    We only forward the human-readable status line and use our own coarse
    stage counter for the percentage.
    """

    def set_status(text: str) -> None:
        task.update(detail=str(text)[:180])

    def set_progress(value: int) -> None:
        # Keep the fine-grained number out of the bar; it is not monotonic.
        return None

    def set_max(value: int) -> None:
        return None

    return {"setStatus": set_status, "setProgress": set_progress, "setMax": set_max}


def install_runtime(task: InstallTask | None = None) -> dict:
    """Download Minecraft + Fabric into the shared ``.minecraft`` directory.

    This is the piece that makes the launch feature verifiable on a fresh
    machine: without it ``install_state()`` reports ``not_installed`` and the
    launch button stays disabled.
    """
    task = task or INSTALL
    mcl = spec._mcl()
    target = str(spec.minecraft_dir())
    spec.minecraft_dir().mkdir(parents=True, exist_ok=True)

    try:
        task.update(
            status="running",
            stage="Minecraft",
            detail="准备下载游戏本体",
            current=0,
            total=2,
            error="",
            started_at=now(),
            finished_at="",
        )
        mcl.install.install_minecraft_version(
            spec.MINECRAFT_VERSION, target, callback=_make_callback(task)
        )
        task.update(
            stage="Fabric",
            detail=f"安装 Fabric {spec.LOADER_VERSION}",
            current=1,
        )
        loader = mcl.mod_loader.get_mod_loader(spec.LOADER)
        # The loader installer needs a JVM; prefer the Mojang runtime we just
        # downloaded so a machine without a system Java still works.
        java = _bundled_java()
        loader.install(
            spec.MINECRAFT_VERSION,
            target,
            loader_version=spec.LOADER_VERSION,
            callback=_make_callback(task),
            java=java or None,
        )
        task.update(
            stage="完成",
            detail="游戏本体与加载器已安装",
            current=2,
            status="success",
            finished_at=now(),
        )
    except Exception as exc:  # noqa: BLE001 - surface the reason to the UI
        task.update(
            status="failed",
            stage="失败",
            detail="",
            error=str(exc)[:400] or exc.__class__.__name__,
            finished_at=now(),
        )
    return task.snapshot()


def _bundled_java() -> str:
    """Path to the Mojang runtime that ships with this version, if present."""
    candidates = sorted(
        (spec.minecraft_dir() / "runtime").glob("*/windows-x64/*/bin/java.exe")
    )
    return str(candidates[0]) if candidates else ""


def install_state() -> dict:
    """Whether the pinned 1.20.1 + Fabric runtime is actually installed."""
    mc_dir = spec.minecraft_dir()
    versions = mc_dir / "versions"
    planned = {
        "minecraft": spec.MINECRAFT_VERSION,
        "loader": spec.LOADER,
        "loader_version": spec.LOADER_VERSION,
        "launch_version": spec.LAUNCH_VERSION,
        "spec.minecraft_dir": str(mc_dir),
    }
    if not (versions / spec.LAUNCH_VERSION).is_dir():
        if not (versions / spec.MINECRAFT_VERSION).is_dir():
            state, detail = "not_installed", "尚未安装游戏本体"
        else:
            state, detail = "loader_missing", f"缺少 Fabric {spec.LOADER_VERSION} 档案"
        return {
            **planned,
            "state": state,
            "launchable": False,
            "detail": detail,
        }
    return {
        **planned,
        "state": "ready",
        "launchable": True,
        "detail": "游戏本体与加载器已就绪",
    }


def mod_stats(c=None, draft=None, user=None) -> dict:
    """Count the mods a launch would actually load.

    ``installed`` is what really sits in ``.minecraft/mods``.  ``selected`` is
    the size of the player's current pack draft — the mods they are building
    towards.  Auto memory uses the larger of the two so the plan stays sane
    both before and after a pack gets installed.
    """
    mods_dir = spec.minecraft_dir() / "mods"
    count = 0
    size = 0
    if mods_dir.is_dir():
        for path in mods_dir.iterdir():
            if path.is_file() and path.name.endswith(".jar"):
                count += 1
                try:
                    size += path.stat().st_size
                except OSError:
                    pass
    selected = 0
    if c is not None and draft is not None and user is not None:
        try:
            selected = len(draft(c, user).get("mods") or [])
        except Exception:  # noqa: BLE001 - recommendation is advisory
            selected = 0
    return {
        "installed": count,
        "installed_bytes": size,
        "selected": selected,
        "planning_count": max(count, selected),
    }


def build_command(c, settings: dict, draft, java: str, user=None, *, game_dir=None, trial_mod_count=None) -> tuple[list[str], dict]:
    """Assemble the launch command and the effective settings behind it."""
    mcl = spec._mcl()
    mod_count = mod_stats(c, draft, user)["planning_count"] if trial_mod_count is None else trial_mod_count
    if settings["memory_mode"] == "auto":
        plan = ram.recommend_memory(mod_count)
        memory = int(plan["suggested_mb"])
    else:
        memory = int(settings["memory_mb"])
    username = settings["username"]
    try:
        custom_jvm = settings_store.parse_jvm_args(settings.get("jvm_args") or "")
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc

    options = {
        "username": username,
        "uuid": spec.offline_uuid(username),
        "token": "",
        "gameDirectory": str(spec.minecraft_dir() if game_dir is None else game_dir),
        "launcherName": "BlockAtlas",
        "launcherVersion": "1.0",
        "customResolution": True,
        "resolutionWidth": str(int(settings["width"])),
        "resolutionHeight": str(int(settings["height"])),
        "jvmArguments": ["-Xms512M", f"-Xmx{memory}M", *custom_jvm],
    }
    if java:
        options["executablePath"] = java
    command = mcl.command.get_minecraft_command(
        spec.LAUNCH_VERSION, str(spec.minecraft_dir()), options
    )
    command = ["" if arg in ("${clientid}", "${auth_xuid}") else arg for arg in command]
    effective = {
        "memory_mb": memory,
        "memory_mode": settings["memory_mode"],
        "mod_count": mod_count,
        "width": int(settings["width"]),
        "height": int(settings["height"]),
        "jvm_args": custom_jvm,
        "java_path": java,
        "username": username,
        "launch_version": spec.LAUNCH_VERSION,
        "minecraft": spec.MINECRAFT_VERSION,
        "loader": spec.LOADER,
        "loader_version": spec.LOADER_VERSION,
    }
    return command, effective
