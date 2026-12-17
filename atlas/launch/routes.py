"""HTTP routes for the 启动游戏 feature (settings, install, launch, logs)."""
from __future__ import annotations

import os
import socket
import subprocess
import sys
from pathlib import Path

from fastapi import Depends, HTTPException, Request
from pydantic import BaseModel, Field

from backend.database.connection import Database

from . import (
    dialogs,
    game_chat,
    log_routes,
    mods_sync,
    runtime,
    spec,
    startup,
)
from . import java as java_env
from . import memory as ram
from . import process as game_proc
from . import settings as settings_store
from .instances import InstanceRegistry
from .log_routes import LogSelection as LogSelection
from .tasks import TaskManager

# --------------------------------------------------------------------------- #
# Routes
# --------------------------------------------------------------------------- #


class DirectoryInput(BaseModel):
    path: str = Field(max_length=1024)


class RegisterInstance(DirectoryInput):
    name: str = Field(default="", max_length=64)


class ModSyncInput(BaseModel):
    remove_extra: bool = False


class SyncInput(BaseModel):
    revision: str = Field(pattern=r"^[a-f0-9]{64}$")
    confirm_removal: bool = False


def _require_loopback(request: Request) -> None:
    """Only let the machine that runs the server start a game."""
    if os.environ.get("ATLAS_ALLOW_REMOTE_LAUNCH") == "1":
        return
    host = request.client.host if request.client else ""
    try:
        if host in ("127.0.0.1", "::1", "localhost"):
            return
        if host and socket.gethostbyname(host) in ("127.0.0.1", "::1"):
            return
    except OSError:
        pass
    raise HTTPException(403, "仅允许在本机（127.0.0.1）启动游戏")


def _open_folder(folder: Path) -> None:
    if sys.platform == 'win32':
        os.startfile(str(folder))
    else:
        subprocess.Popen(['open' if sys.platform == 'darwin' else 'xdg-open', str(folder)],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def install(app, db, current, admin, get_post, draft):
    app.add_middleware(game_chat.GameChatAccess)
    with db.connect() as c:
        settings_store.initialize(c)

    local = Database(Path(db.path).parent / "local-runtime.sqlite3")
    app.state.instances = instances = InstanceRegistry(local)
    app.state.launch_tasks = tasks = TaskManager(local)

    def install_snapshot(user):
        return tasks.snapshot(user["id"], "install", runtime.INSTALL.snapshot(user))

    def sync_snapshot(user):
        return tasks.snapshot(user["id"], "sync", mods_sync.MOD_SYNC.snapshot(user))

    # ---- settings ---------------------------------------------------------

    @app.get("/api/launch/settings")
    def read_settings(user=Depends(current)):
        with spec.launch_lock, db.connect() as c:
            state = runtime.install_state()
            # One draft snapshot for both estimates and sync. In local mode
            # fetching it twice would cross the network and could mix revisions.
            selected = draft(c, user)

            def current_draft(connection, player):
                return selected

            stats = runtime.mod_stats(c, current_draft, user)
            settings = settings_store.load_settings(c, user["id"])
            machine = ram.machine_info()
            ceiling = ram.memory_ceiling(machine)
            # A stored manual value may exceed this machine's ceiling (for
            # example after moving the data folder); surface a safe value.
            if int(settings["memory_mb"]) > ceiling:
                settings["memory_mb"] = ceiling
            return {
                "settings": settings,
                "recommendation": ram.recommend_memory(stats["planning_count"], machine),
                "java": java_env.java_catalog(c),
                "state": state,
                "mods": stats,
                "mod_sync": mods_sync.sync_plan(c, current_draft, user) if state["launchable"] else {},
                "mod_sync_task": sync_snapshot(user) if state["launchable"] else {},
                "limits": {
                    "memory_min": spec.MEMORY_MIN,
                    "memory_max": ceiling,
                    "width_min": spec.WIDTH_MIN,
                    "height_min": spec.HEIGHT_MIN,
                    "size_max": spec.SIZE_MAX,
                },
                "pinned": {
                    "minecraft": spec.MINECRAFT_VERSION,
                    "loader": spec.LOADER,
                    "loader_version": spec.LOADER_VERSION,
                },
            }

    @app.put("/api/launch/settings")
    def write_settings(body: settings_store.LaunchSettingsInput, user=Depends(current)):
        with spec.launch_lock, db.connect() as c:
            if body.java_path and not Path(body.java_path).is_file():
                raise HTTPException(422, "所选 Java 路径不存在，请重新扫描")
            saved = settings_store.save_settings(
                c,
                user["id"],
                {
                    "memory_mode": body.memory_mode,
                    "memory_mb": body.memory_mb,
                    "width": body.width,
                    "height": body.height,
                    "jvm_args": body.jvm_args,
                    "java_path": body.java_path,
                    "username": body.username,
                },
            )
            return {"settings": saved}

    # ---- java -------------------------------------------------------------

    @app.get("/api/launch/java")
    def list_java(user=Depends(current)):
        with db.connect() as c:
            return {"items": java_env.java_catalog(c)}

    @app.post("/api/launch/java/scan")
    def scan_java_route(body: settings_store.JavaScanInput, user=Depends(current)):
        rows = java_env.scan_java()
        if body.store:
            with db.connect() as c:
                java_env.remember_java(c, rows)
        with db.connect() as c:
            return {"found": rows, "items": java_env.java_catalog(c)}

    @app.get("/api/launch/java/recommended")
    def java_recommended(user=Depends(current)):
        with db.connect() as c:
            current_settings = settings_store.load_settings(c, user["id"])
            path = java_env.resolve_java(c, current_settings["java_path"])
            return {
                "path": path,
                "exists": bool(path) and Path(path).is_file(),
            }

    # ---- runtime install --------------------------------------------------

    # Serialize the path switch with task startup and game process creation.
    launch_lock = spec.launch_lock

    def require_idle():
        if game_proc.GAMES.running():
            raise HTTPException(409, "游戏正在运行，请先停止")
        if mods_sync.MOD_SYNC.snapshot()["status"] == "running":
            raise HTTPException(409, "正在同步游戏目录，请稍后重试")
        if runtime.INSTALL.snapshot()["status"] in runtime.INSTALL.ACTIVE:
            raise HTTPException(409, "已有安装任务，请先完成或取消")

    def activate(key, user):
        require_idle()
        instances.select(key)
        runtime.INSTALL.reset()
        mods_sync.MOD_SYNC.reset()
        game_proc.GAMES.retire_finished()
        game_proc.clear_failure()
        return install_progress(user)

    @app.get("/api/launch/instances")
    def list_instances(request: Request, user=Depends(current)):
        _require_loopback(request)
        with launch_lock:
            return instances.listing(user["id"])

    @app.post("/api/launch/instances")
    def register_instance(body: RegisterInstance, request: Request, user=Depends(current)):
        _require_loopback(request)
        with launch_lock:
            root = spec.validated_root(body.path)
            return instances.register(root, body.name).describe()

    @app.post("/api/launch/instances/{instance_id}/select")
    def select_instance(instance_id: str, request: Request, user=Depends(current)):
        _require_loopback(request)
        with launch_lock:
            return activate(instance_id, user)

    @app.get("/api/launch/tasks")
    def list_tasks(request: Request, user=Depends(current)):
        _require_loopback(request)
        with launch_lock:
            return {"instance_id": spec.instance_id(), "items": tasks.list_tasks(user["id"])}

    @app.get("/api/launch/install")
    def install_progress(user=Depends(current)):
        with launch_lock:
            return {"task": install_snapshot(user), "state": runtime.install_state()}

    @app.post("/api/launch/install/pick")
    async def pick_directory(request: Request, user=Depends(current)):
        _require_loopback(request)
        require_idle()
        path = await dialogs.choose_for_request(request, dialogs.choose_install_directory, spec.root_dir())
        return {"path": path, "cancelled": not path}

    @app.put("/api/launch/install/directory")
    def set_directory(body: DirectoryInput, request: Request, user=Depends(current)):
        _require_loopback(request)
        with launch_lock:
            require_idle()
            return activate(instances.register(spec.validated_root(body.path)).id, user)

    def start_install(user, retry_of=None):
        require_idle()
        journal = tasks.journal(user["id"], "install", retry_of=retry_of)
        if not runtime.INSTALL.start(lambda: runtime.install_runtime(runtime.INSTALL), journal=journal):
            raise HTTPException(409, "已有安装任务在进行中")
        return install_progress(user)

    @app.post("/api/launch/install", status_code=202)
    def install_start(request: Request, user=Depends(current)):
        _require_loopback(request)
        with launch_lock:
            return start_install(user)

    @app.post("/api/launch/install/{action}")
    def install_control(action: str, request: Request, user=Depends(current)):
        _require_loopback(request)
        if action not in ("pause", "resume", "cancel"):
            raise HTTPException(404, "未知的安装操作")
        with launch_lock:
            journal = runtime.INSTALL.journal
            if journal and journal.uid != user["id"]:
                raise HTTPException(403, "仅任务发起者可以控制安装任务")
            runtime.INSTALL.control(action)
            return install_progress(user)

    # ---- mod sync ---------------------------------------------------------

    @app.post('/api/launch/folders/{kind}')
    def open_content_folder(kind: str, request: Request, user=Depends(current)):
        _require_loopback(request)
        if kind not in ('mods', 'shaderpacks', 'saves'):
            raise HTTPException(404, '未知的游戏目录')
        with launch_lock:
            runtime.require_installed()
            folder = spec.minecraft_dir() / kind
            if kind == 'saves':
                # Resolve exactly the same directory as the archive listing.
                from atlas.worlds.routes import saves_directory
                folder = saves_directory()
        try:
            folder.mkdir(parents=True, exist_ok=True)
            _open_folder(folder)
        except OSError as exc:
            raise HTTPException(503, '无法打开文件夹') from exc
        return {'ok': True}

    def selection(user, kind=None):
        with db.connect() as c:
            groups = mods_sync.selected(c, draft, user)
        return {kind: groups[kind]} if kind else groups

    def plan_for(user, kind=None, remove_extra=True):
        runtime.require_installed()
        try:
            with db.connect() as c:
                state = draft(c, user)
                groups = mods_sync.groups_for(c, state)
            batch = mods_sync.Batch({kind: groups[kind]} if kind else groups, remove_extra=remove_extra)
            if not kind:
                origin = state.get("origin") or {}
                keys = ("commit_id", "branch_id", "version_id", "preset_id", "label")
                batch.pack = {"source": {key: origin[key] for key in keys if key in origin},
                              "mods": list(groups["mods"]), "shaders": list(groups["shaderpacks"]),
                              "revision": batch.revision}
            return batch
        except (OSError, ValueError) as exc:
            raise HTTPException(422, str(exc)) from exc

    def checked_preview(batch):
        try:
            return batch.preview()
        except (OSError, ValueError) as exc:
            raise HTTPException(422, str(exc)) from exc

    def begin(batch, user, kind=None, retry_of=None):
        if kind and batch.replaced:
            raise HTTPException(409, "请在工作台使用目录同步，预览并确认替换或移除文件")
        journal = tasks.journal(user["id"], "sync", retry_of=retry_of, folder=kind,
                                revision=batch.revision, remove_extra=batch.remove_extra, pack=batch.pack)
        if not mods_sync.MOD_SYNC.start(batch, user, lambda: selection(user, kind), journal=journal):
            raise HTTPException(409, "已有同步任务在进行中")
        return {"task": sync_snapshot(user)}

    @app.get("/api/launch/sync")
    def content_progress(user=Depends(current)):
        return {"task": sync_snapshot(user)}

    @app.get("/api/launch/sync/plan")
    def sync_preview(request: Request, user=Depends(current)):
        _require_loopback(request)
        with launch_lock:
            require_idle()
            return checked_preview(plan_for(user))

    @app.post("/api/launch/sync", status_code=202)
    def sync_start(body: SyncInput, request: Request, user=Depends(current)):
        _require_loopback(request)
        with launch_lock:
            require_idle()
            batch = plan_for(user)
            checked_preview(batch)
            if batch.revision != body.revision:
                raise HTTPException(409, "草稿或目录已变更，请重新预览")
            if batch.replaced and not body.confirm_removal:
                raise HTTPException(409, "请确认要替换和移除的文件")
            return begin(batch, user)

    @app.post("/api/launch/tasks/{task_id}/retry", status_code=202)
    def retry_task(task_id: str, request: Request, body: SyncInput | None = None, user=Depends(current)):
        _require_loopback(request)
        with launch_lock:
            kind, params = tasks.retry_params(user["id"], task_id)
            if kind == "install":
                return start_install(user, task_id)
            require_idle()
            folder = params["folder"]
            batch = plan_for(user, folder, params["remove_extra"])
            checked_preview(batch)
            if batch.revision != params["revision"] or (body and body.revision != batch.revision):
                raise HTTPException(409, "草稿或目录已变更，请重新预览并发起同步")
            if batch.replaced and not (body and body.confirm_removal):
                raise HTTPException(409, "请重新预览并确认要替换和移除的文件")
            return begin(batch, user, folder, retry_of=task_id)

    # Keep the single-folder API for older clients. All three entry points
    # share the same job, locking, stream verification and rollback.
    @app.get("/api/launch/mods/plan")
    def mod_sync_plan(user=Depends(current)):
        with launch_lock:
            return {"plan": plan_for(user, "mods").plans["mods"], "task": sync_snapshot(user)}

    @app.get("/api/launch/shaders/plan")
    def shader_sync_plan(user=Depends(current)):
        with launch_lock:
            return {"plan": plan_for(user, "shaderpacks").plans["shaderpacks"], "task": sync_snapshot(user)}

    @app.post("/api/launch/mods/sync", status_code=202)
    def mod_sync_start(body: ModSyncInput, request: Request, user=Depends(current)):
        _require_loopback(request)
        with launch_lock:
            require_idle()
            batch = plan_for(user, "mods", body.remove_extra)
            checked_preview(batch)
            return {**begin(batch, user, "mods"), "plan": batch.plans["mods"]}

    @app.post("/api/launch/shaders/sync", status_code=202)
    def shader_sync_start(request: Request, user=Depends(current)):
        _require_loopback(request)
        with launch_lock:
            require_idle()
            batch = plan_for(user, "shaderpacks", False)
            checked_preview(batch)
            return {**begin(batch, user, "shaderpacks"), "plan": batch.plans["shaderpacks"]}

    # ---- memory -----------------------------------------------------------

    @app.get("/api/launch/memory")
    def memory_plan(user=Depends(current)):
        machine = ram.machine_info()
        with db.connect() as c:
            stats = runtime.mod_stats(c, draft, user)
        return {
            "machine": machine,
            "mods": stats,
            "recommendation": ram.recommend_memory(stats["planning_count"], machine),
            "limits": {
                "min": spec.MEMORY_MIN,
                "max": ram.memory_ceiling(machine),
            },
        }

    # ---- process ----------------------------------------------------------

    @app.get("/api/launch/status")
    def status(user=Depends(current)):
        game = game_proc.GAMES.get()
        # Guarantee a failure copy exists before the UI polls: the watcher
        # may still be sleeping when a crash is noticed.
        if game and not game.alive() and not game.stopped_by_user and not game.failed:
            code = game.process.poll()
            if code not in (None, 0):
                game_proc.record_failure(game.log_path, code, f"游戏进程退出，退出码 {code}", game=game)
        with game_proc._FAILURE_LOCK:
            failure = dict(game_proc.LAST_FAILURE) if game_proc.LAST_FAILURE else None
        return {
            "running": bool(game and game.alive()),
            "game": game.snapshot() if game else None,
            "state": runtime.install_state(),
            "install": install_snapshot(user),
            "sync": sync_snapshot(user),
            "failure": failure,
        }

    @app.post("/api/launch/start")
    def start(request: Request, body: settings_store.LaunchInput, user=Depends(current)):
        _require_loopback(request)
        with launch_lock:
            require_idle()
            runtime.require_installed()
            return startup.start_game(db, draft, body, user, request)

    @app.post("/api/launch/stop")
    def stop(request: Request, user=Depends(current)):
        _require_loopback(request)
        return game_proc.GAMES.stop()

    log_routes.install(app, db, current, _require_loopback)
