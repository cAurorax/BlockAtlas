"""HTTP routes for the 启动游戏 feature (settings, install, launch, logs)."""
from __future__ import annotations

import json
import hashlib
import os
import queue
import shutil
import socket
import subprocess
import sys
import threading
from datetime import datetime, timezone
from pathlib import Path

from fastapi import Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel

from backend.security import now
from .. import ai_settings
from . import (
    diagnosis,
    dialogs,
    java as java_env,
    log_analysis,
    logs as log_files,
    memory as ram,
    mods_sync,
    process as game_proc,
    runtime,
    settings as settings_store,
    spec,
)


# --------------------------------------------------------------------------- #
# Routes
# --------------------------------------------------------------------------- #


class ModSyncInput(BaseModel):
    remove_extra: bool = False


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


def install(app, db, current, admin, get_post, draft):
    with db.connect() as c:
        c.executescript(settings_store.SCHEMA)
        settings_store.ensure_columns(c)

    # ---- settings ---------------------------------------------------------

    @app.get("/api/launch/settings")
    def read_settings(user=Depends(current)):
        with db.connect() as c:
            stats = runtime.mod_stats(c, draft, user)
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
                "state": runtime.install_state(),
                "mods": stats,
                "mod_sync": mods_sync.sync_plan(c, draft, user),
                "mod_sync_task": mods_sync.MOD_SYNC.snapshot(),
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
        with db.connect() as c:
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

    @app.get("/api/launch/install")
    def install_progress(user=Depends(current)):
        return {"task": runtime.INSTALL.snapshot(), "state": runtime.install_state()}

    @app.post("/api/launch/install", status_code=202)
    def install_start(request: Request, user=Depends(current)):
        _require_loopback(request)
        if game_proc.GAMES.running():
            raise HTTPException(409, "游戏正在运行，请先停止再安装")
        if not runtime.INSTALL.start(lambda: runtime.install_runtime(runtime.INSTALL)):
            raise HTTPException(409, "已有安装任务在进行中")
        return {"task": runtime.INSTALL.snapshot(), "state": runtime.install_state()}

    # ---- mod sync ---------------------------------------------------------

    @app.post('/api/launch/folders/{kind}')
    def open_content_folder(kind: str, request: Request, user=Depends(current)):
        _require_loopback(request)
        if kind not in ('mods', 'shaderpacks'):
            raise HTTPException(404, '未知的游戏目录')
        folder = spec.minecraft_dir() / kind
        try:
            folder.mkdir(parents=True, exist_ok=True)
            if sys.platform == 'win32':
                os.startfile(str(folder))
            else:
                subprocess.Popen(['open' if sys.platform == 'darwin' else 'xdg-open', str(folder)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError as exc:
            raise HTTPException(503, '无法打开文件夹') from exc
        return {'ok': True}

    @app.get("/api/launch/mods/plan")
    def mod_sync_plan(user=Depends(current)):
        with db.connect() as c:
            return {
                "plan": mods_sync.sync_plan(c, draft, user),
                "task": mods_sync.MOD_SYNC.snapshot(),
            }

    @app.post("/api/launch/mods/sync", status_code=202)
    def mod_sync_start(body: ModSyncInput, request: Request, user=Depends(current)):
        _require_loopback(request)
        if game_proc.GAMES.running():
            raise HTTPException(409, "游戏正在运行，请先停止再同步 Mod")
        with db.connect() as c:
            s = draft(c, user)
            cat = {k: json.loads(v) for k, v in c.execute("SELECT slug,data FROM resources")}
            cat.update(s.get("pins") or {})
            missing_slugs = [slug for slug in (s.get("mods") or []) if slug not in cat]
            if missing_slugs:
                raise HTTPException(422, f"草稿中存在未入库组件：{', '.join(missing_slugs[:3])}")
            entries = [cat[slug] for slug in (s.get("mods") or [])]
            plan = mods_sync.sync_plan(c, draft, user)
        if not mods_sync.MOD_SYNC.start(
            lambda: mods_sync.sync_mods_to_dir(
                entries,
                remove_extra=body.remove_extra,
                task=mods_sync.MOD_SYNC,
            ),
            total=len(entries),
        ):
            raise HTTPException(409, "已有 Mod 同步任务在进行中")
        return {"task": mods_sync.MOD_SYNC.snapshot(), "plan": plan}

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
            "install": runtime.INSTALL.snapshot(),
            "failure": failure,
        }

    @app.post("/api/launch/start")
    def start(request: Request, body: settings_store.LaunchInput, user=Depends(current)):
        _require_loopback(request)
        if game_proc.GAMES.running():
            raise HTTPException(409, "已有游戏在运行，请先停止")
        state = runtime.install_state()
        if state["state"] != "ready":
            raise HTTPException(409, state["detail"])
        with db.connect() as c:
            stored = settings_store.load_settings(c, user["id"])
            java = java_env.resolve_java(c, body.java_path or stored["java_path"])
            if not java:
                raise HTTPException(
                    409,
                    "找不到可用的 Java。请在设置里扫描本机 Java，或先安装 Minecraft 游戏本体",
                )

        settings = {
            "memory_mode": stored["memory_mode"],
            "memory_mb": body.memory_mb or stored["memory_mb"],
            "width": body.width or stored["width"],
            "height": body.height or stored["height"],
            "jvm_args": stored["jvm_args"],
            "username": body.username or stored["username"],
        }
        if body.memory_mb:
            settings["memory_mode"] = "manual"
        ceiling = ram.memory_ceiling()
        if not spec.MEMORY_MIN <= int(settings["memory_mb"]) <= ceiling:
            raise HTTPException(
                422,
                f"内存需在 {spec.MEMORY_MIN}-{ceiling} MB 之间（不超过本机内存的 70%）",
            )
        if not spec.USERNAME_RE.fullmatch(settings["username"]):
            raise HTTPException(422, "离线用户名需为 1-16 位字母、数字或下划线")

        with db.connect() as c:
            command, effective = runtime.build_command(c, settings, draft, java, user)
        executable = Path(command[0]) if command else None
        if executable and executable.is_absolute() and not executable.is_file():
            raise HTTPException(409, f"Java 不存在：{executable}")

        log_dir = spec.minecraft_dir() / "logs"
        log_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-%f")
        log_path = log_dir / f"blockatlas-launch-{stamp}.log"
        game_proc.GAMES.retire_finished()
        game_proc.clear_failure()
        log_file = open(log_path, "xb", buffering=0)
        try:
            log_file.write(
                (
                    "=== BlockAtlas launch ===\n"
                    f"time={now()}\n"
                    f"version={spec.LAUNCH_VERSION}\n"
                    f"username={effective['username']}\n"
                    f"memory={effective['memory_mb']}MB ({effective['memory_mode']})\n"
                    f"window={effective['width']}x{effective['height']}\n"
                    f"jvm_args={subprocess.list2cmdline(effective['jvm_args'])}\n"
                    f"java={java}\n"
                    f"command={subprocess.list2cmdline(command)}\n\n"
                ).encode("utf-8")
            )
            process = subprocess.Popen(
                command,
                cwd=str(spec.minecraft_dir()),
                stdout=log_file,
                stderr=subprocess.STDOUT,
            )
        except OSError as exc:
            log_file.close()
            # A process that never spawned still has a header-only log worth
            # keeping; record it as a failure so the UI can offer the dialog.
            game_proc.record_failure(log_path, None, f"启动失败：{exc}")
            raise HTTPException(409, f"启动失败：{exc}") from exc
        finally:
            log_file.close()

        game = game_proc.GAMES.start(process, log_path, effective)
        return {"ok": True, "game": game.snapshot()}

    @app.post("/api/launch/stop")
    def stop(request: Request, user=Depends(current)):
        _require_loopback(request)
        return game_proc.GAMES.stop()

    # ---- log export / pick / reveal ---------------------------------------

    def current_log() -> Path:
        game = game_proc.GAMES.get()
        if game and Path(game.log_path).is_file():
            return Path(game.log_path)
        latest = log_analysis.latest_log()
        if latest:
            return Path(latest)
        raise HTTPException(409, "还没有可用的启动日志")

    @app.post("/api/launch/logs/export")
    def export_log(request: Request, user=Depends(current)):
        """Open the native Save dialog and copy the current log there."""
        _require_loopback(request)
        source = current_log()
        chosen = dialogs.choose_save_path(source.parent, dialogs.export_filename(source))
        if not chosen:
            return {"ok": False, "cancelled": True}
        target = Path(chosen)
        if target.suffix.lower() not in (".log", ".txt"):
            target = target.with_suffix(".log")
        try:
            shutil.copyfile(source, target)
        except OSError as exc:
            raise HTTPException(409, f"导出失败：{exc}") from exc
        return {"ok": True, "path": str(target), "source": str(source)}

    @app.post("/api/launch/logs/pick")
    def pick_log(request: Request, user=Depends(current)):
        """Open the native Open dialog, defaulting to the launcher log folder."""
        _require_loopback(request)
        folder = spec.minecraft_dir() / "logs"
        folder.mkdir(parents=True, exist_ok=True)
        chosen = dialogs.choose_open_path(folder)
        if not chosen:
            return {"cancelled": True}
        candidate = Path(chosen).expanduser().resolve()
        if not candidate.is_file():
            raise HTTPException(404, "日志文件不存在")
        log_files.remember_picked(candidate)
        return {"path": str(candidate), "name": candidate.name, "size": candidate.stat().st_size}

    @app.post("/api/launch/logs/reveal")
    def reveal_log(body: settings_store.RevealInput, request: Request, user=Depends(current)):
        """Show the failure log in Explorer (select the file)."""
        _require_loopback(request)
        target = Path(body.path).expanduser() if body.path.strip() else game_proc.failure_log_path()
        if not target.is_file():
            raise HTTPException(404, "还没有保存的失败日志")
        logs = (spec.minecraft_dir() / "logs").resolve()
        resolved = target.resolve()
        if logs != resolved and logs not in resolved.parents:
            raise HTTPException(403, "只能定位启动日志目录中的文件")
        dialogs.reveal_in_explorer(resolved)
        return {"ok": True, "path": str(resolved)}

    @app.get("/api/launch/logs/download")
    def download_log(user=Depends(current)):
        """Browser fallback when a native Save dialog is unavailable."""
        source = current_log()
        return FileResponse(source, media_type="text/plain", filename=dialogs.export_filename(source))

    @app.get("/api/launch/failure")
    def last_failure(user=Depends(current)):
        with game_proc._FAILURE_LOCK:
            return dict(game_proc.LAST_FAILURE) if game_proc.LAST_FAILURE else {}

    @app.post("/api/launch/logs/analyze")
    def analyze_log(
        request: Request,
        file: UploadFile | None = File(default=None),
        path: str = Form(default=""),
        use_latest: bool = Form(default="false"),
        followup: bool = Form(default="true"),
        user=Depends(current),
    ):
        """Stream an AI (or rule-based) diagnosis of one log file over SSE.

        The UI normally opens the native Open dialog first, then posts
        ``path`` here; ``file`` is the fallback for non-Windows browsers and
        ``use_latest`` analyses the newest launcher log.
        """
        raw = b""
        name = ""
        source_path = None
        if file is not None:
            raw = file.file.read(4 * 1024 * 1024 + 1)
            if len(raw) > 4 * 1024 * 1024:
                raise HTTPException(413, "日志文件不能超过 4 MB")
            name = (file.filename or "uploaded.log")[:200]
        elif path.strip():
            candidate = log_files.allowed_log_path(path.strip())
            source_path = candidate
            raw = candidate.read_bytes()
            name = candidate.name
        elif str(use_latest).lower() not in ("true", "1", "on"):
            raise HTTPException(422, "请选择一个日志文件")
        else:
            latest = log_analysis.latest_log()
            if not latest:
                raise HTTPException(409, "没有找到启动日志，请先启动一次游戏或上传日志文件")
            source_path = Path(latest)
            raw = source_path.read_bytes()
            name = source_path.name

        text = raw.decode("utf-8", errors="replace")
        parsed = log_analysis.parse(text)
        if not parsed.blocks:
            raise HTTPException(422, "这个文件看起来不是 Minecraft 启动日志")

        cfg = ai_settings.player_config(db, "text", user["id"])
        evidence = log_analysis.build_evidence(text, path=name, parsed=parsed)
        game = game_proc.GAMES.get()
        if game and source_path and Path(game.log_path).resolve() == source_path.resolve():
            evidence["meta"]["exit_code"] = game.process.poll()
        elif source_path:
            with game_proc._FAILURE_LOCK:
                failure = dict(game_proc.LAST_FAILURE)
            if failure and str(source_path.resolve()) in {str(Path(p).resolve()) for p in (failure.get('path'), failure.get('log')) if p}:
                evidence["meta"]["exit_code"] = failure.get("exit_code")
        use_model = bool(cfg.enabled)
        allow_followup = str(followup).lower() in ("true", "1", "on")

        def emit(event: str, payload: dict) -> str:
            return f"event: {event}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"

        def stream():
            collected = []
            yield emit("start", {
                "file": name,
                "bytes": len(raw),
                "sha256": hashlib.sha256(raw).hexdigest()[:12],
                "lines": parsed.line_count,
                "mode": "在线模型" if use_model else "本地规则",
                "model": cfg.model if use_model else "",
                "offline_mode": evidence["meta"].get("offline_mode", False),
            })
            if not use_model:
                result = log_analysis.local_diagnosis(evidence)
                yield emit("result", result)
                yield emit("done", {"ok": True})
                return
            # The transport callback is synchronous, so it queues text that the
            # generator drains between work steps.  This keeps stages ordering
            # without turning the analyzer into a generator.
            stages: queue.Queue = queue.Queue()

            def progress(stage, payload=None):
                stages.put({"stage": stage, "text": diagnosis.stage_text(stage, payload)})

            box: dict = {}

            def work():
                try:
                    box["result"] = log_analysis.analyze(
                        evidence,
                        cfg,
                        parsed=parsed,
                        allow_followup=allow_followup,
                        progress=progress,
                    )
                except Exception as exc:  # noqa: BLE001 - reported over the stream
                    box["error"] = str(exc)[:300] or exc.__class__.__name__

            worker = threading.Thread(target=work, daemon=True)
            worker.start()
            while worker.is_alive() or not stages.empty():
                try:
                    stage = stages.get(timeout=0.2)
                except queue.Empty:
                    continue
                yield emit("stage", stage)
            worker.join(timeout=1)
            if "error" in box:
                yield emit("error", {"message": box["error"]})
                yield emit("done", {"ok": False})
                return
            result = box.get("result") or {}
            yield emit("result", result)
            yield emit("done", {"ok": True, "partial": bool(result.get("partial"))})

        return StreamingResponse(
            stream(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
        )

    @app.get("/api/launch/logs")
    def logs(offset: int = -1, lines: int = 120, user=Depends(current)):
        """Tail the launcher log, either the last ``lines`` or from ``offset``.

        ``offset`` is a byte position.  Passing it back lets the log panel
        append only what is new instead of re-rendering the whole tail, which
        is what made the panel flicker.
        """
        game = game_proc.GAMES.get()
        if not game:
            return {"path": "", "text": "", "offset": 0, "reset": True, "running": False}
        limit = max(1, min(int(lines), 500))
        try:
            size = game.log_path.stat().st_size
        except OSError:
            return {
                "path": str(game.log_path),
                "text": "",
                "offset": 0,
                "reset": offset < 0,
                "running": game.alive(),
            }
        if offset < 0 or offset > size:
            text = game.log_path.read_text("utf-8", errors="replace")
            tail = "\n".join(text.splitlines()[-limit:])
            return {
                "path": str(game.log_path),
                "text": tail,
                "offset": size,
                "reset": True,
                "running": game.alive(),
            }
        if offset == size:
            return {
                "path": str(game.log_path),
                "text": "",
                "offset": size,
                "reset": False,
                "running": game.alive(),
            }
        with open(game.log_path, "rb") as handle:
            handle.seek(offset)
            chunk = handle.read()
        # Only emit whole lines so a multi-byte character or a half-written
        # line is never decoded as garbage; retry next poll instead.
        cut = chunk.rfind(b"\n")
        if cut == -1:
            if game.alive():
                return {
                    "path": str(game.log_path),
                    "text": "",
                    "offset": offset,
                    "reset": False,
                    "running": True,
                }
            cut = len(chunk) - 1
        complete = chunk[: cut + 1]
        return {
            "path": str(game.log_path),
            "text": complete.decode("utf-8", errors="replace"),
            "offset": offset + len(complete),
            "reset": False,
            "running": game.alive(),
        }
