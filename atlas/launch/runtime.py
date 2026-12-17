"""Runtime installation, install state and launch-command assembly."""
from __future__ import annotations

import threading

from fastapi import HTTPException

from backend.auth.security import now

from . import memory as ram
from . import settings as settings_store
from . import spec
from .tasks import ACTIVE as ACTIVE_STATES

# --------------------------------------------------------------------------- #
# Runtime installation
# --------------------------------------------------------------------------- #


class Cancelled(Exception):
    """A requested stop, distinct from a transport failure."""


class InstallTask:
    """One shared server-side task, independent of browser lifetimes."""

    ACTIVE = ACTIVE_STATES

    def __init__(self):
        self._lock = threading.Condition()
        self.version = 0
        self.reset()

    def reset(self):
        with self._lock:
            self.journal = None
            self.status = "idle"
            self.current = self.total = 0
            self.stage = self.detail = self.error = ""
            self.started_at = self.finished_at = ""
            self.version += 1

    def snapshot(self, user=None) -> dict:
        with self._lock:
            done = min(99, self.current * 100 // self.total) if self.total else 0
            if self.journal and user is not None and self.journal.uid != user["id"]:
                if self.status not in self.ACTIVE:
                    return {"status": "idle"}
                return {"status": self.status, "percent": done, "detail": "其他账号正在安装游戏"}
            return {
                **({"task_id": self.journal.id} if self.journal else {}),
                "status": self.status,
                "stage": self.stage,
                "detail": self.detail,
                "current": self.current,
                "total": self.total,
                "percent": 100 if self.status == "success" else done,
                "error": self.error,
                "started_at": self.started_at,
                "finished_at": self.finished_at,
                "version": self.version,
            }

    def _record(self):
        if self.journal:
            self.journal.record(self.snapshot())

    def _begin(self):
        self.reset()
        self.status = "running"
        self.stage = "读取清单"
        self.detail = "Minecraft · Java · Fabric"
        self.started_at = now()

    def start(self, job, *, journal=None) -> bool:
        with self._lock:
            if self.status in self.ACTIVE:
                return False
            self._begin()
            self.journal = journal
            try:
                self._record()
                threading.Thread(target=job, daemon=True, name="atlas-install").start()
            except Exception:
                if journal and journal.status:
                    self._finish("failed", "安装线程启动失败")
                else:
                    self.reset()
                raise
            return True

    def control(self, action):
        with self._lock:
            if action == "pause" and self.status == "running":
                self.status = "paused"
            elif action == "resume" and self.status == "paused":
                self.status = "running"
            elif action == "cancel" and self.status in ("running", "paused"):
                self.status = "cancelling"
            else:
                raise HTTPException(409, "下载状态已变化，请刷新后重试")
            self.version += 1
            self._record()
            self._lock.notify_all()

    def checkpoint(self):
        with self._lock:
            self._lock.wait_for(lambda: self.status != "paused")
            if self.status == "cancelling":
                raise Cancelled()

    def advance(self, amount=0, *, total=None, stage="", detail=""):
        with self._lock:
            self.checkpoint()
            if total is not None:
                self.total = total
            if stage:
                self.stage = stage
            self.detail = detail
            self.current += amount
            self.version += 1
            self._record()

    def run(self):
        from . import downloads

        with self._lock:
            if self.status not in self.ACTIVE:
                self._begin()
        try:
            self.checkpoint()
            publish = downloads.download_runtime(spec.minecraft_dir(), self)
            # Publish the version profile and finish as one operation with
            # respect to cancel. A fresh partial install is never launchable.
            with self._lock:
                self.checkpoint()
                publish()
                self._finish("success", "已完成")
        except Exception as exc:
            with self._lock:
                if self.status == "cancelling":
                    self._finish("cancelled", "已取消")
                else:
                    self._finish("failed", "下载失败", str(exc)[:400] or exc.__class__.__name__)
        return self.snapshot()

    def _finish(self, status, stage, error=""):
        self.status, self.stage, self.error = status, stage, error
        self.detail = ""
        self.finished_at = now()
        self.version += 1
        self._record()


INSTALL = InstallTask()


def install_runtime(task: InstallTask | None = None) -> dict:
    return (task or INSTALL).run()


def install_state() -> dict:
    """Empty version folders left by a cancelled installation do not count."""
    mc_dir = spec.minecraft_dir()
    versions = mc_dir / "versions"

    def exists(version, suffix):
        path = versions / version / (version + suffix)
        try:
            return path.is_file() and path.stat().st_size > 0
        except OSError:
            return False

    if INSTALL.snapshot()["status"] in INSTALL.ACTIVE:
        state, detail = "installing", "请先完成游戏本体安装"
    elif not (exists(spec.MINECRAFT_VERSION, ".json") and exists(spec.MINECRAFT_VERSION, ".jar")):
        state, detail = "not_installed", "尚未安装游戏本体"
    elif not exists(spec.LAUNCH_VERSION, ".json"):
        state, detail = "loader_missing", f"缺少 Fabric {spec.LOADER_VERSION} 档案"
    else:
        state, detail = "ready", "游戏本体与加载器已就绪"
    return {
        "minecraft": spec.MINECRAFT_VERSION,
        "loader": spec.LOADER,
        "loader_version": spec.LOADER_VERSION,
        "launch_version": spec.LAUNCH_VERSION,
        "instance_id": spec.instance_id(mc_dir.parent),
        "minecraft_dir": str(mc_dir),
        "install_dir": str(mc_dir.parent),
        "state": state,
        "launchable": state == "ready",
        "detail": detail,
    }


def require_installed():
    if not install_state()["launchable"]:
        raise HTTPException(409, "请先安装游戏本体")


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
    if install_state()["launchable"] and mods_dir.is_dir():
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


def build_command(c, settings: dict, draft, java: str, user=None) -> tuple[list[str], dict]:
    """Assemble the launch command and the effective settings behind it."""
    mcl = spec._mcl()
    stats = mod_stats(c, draft, user)
    if settings["memory_mode"] == "auto":
        plan = ram.recommend_memory(stats["planning_count"])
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
        "gameDirectory": str(spec.minecraft_dir()),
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
        "mod_count": stats["planning_count"],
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
