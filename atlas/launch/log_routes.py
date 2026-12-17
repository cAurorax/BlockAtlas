"""Log attachments, incremental reads, exports and streamed diagnosis."""

from __future__ import annotations

import asyncio
import hashlib
import json
import queue
import shutil
import threading
from collections import deque
from contextvars import copy_context
from pathlib import Path

from fastapi import Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, Field

from atlas.ai import usage as ai_usage

from . import diagnosis, dialogs, log_analysis, runtime, spec
from . import logs as log_files
from . import process as game_proc
from . import settings as settings_store


class LogSelection(BaseModel):
    source: str = Field(min_length=1, max_length=255)
    numbers: list[int] = Field(min_length=1, max_length=80)
    digest: str = Field(pattern=r"^[0-9a-f]{64}$")


def install(app, db, current, require_loopback):
    launch_lock = spec.launch_lock
    # ---- log export / pick / reveal ---------------------------------------

    def current_log() -> Path:
        runtime.require_installed()
        game = game_proc.GAMES.get()
        if game and Path(game.log_path).is_file():
            return Path(game.log_path)
        latest = log_analysis.latest_log()
        if latest:
            return Path(latest)
        raise HTTPException(409, "还没有可用的启动日志")

    @app.post("/api/launch/logs/export")
    async def export_log(request: Request, user=Depends(current)):
        """Open the native Save dialog and copy the current log there."""
        require_loopback(request)
        source = current_log()
        chosen = await dialogs.choose_for_request(
            request, dialogs.choose_save_path, source.parent, dialogs.export_filename(source)
        )
        if not chosen:
            return {"ok": False, "cancelled": True}
        target = Path(chosen)
        if target.suffix.lower() not in (".log", ".txt"):
            target = target.with_suffix(".log")
        try:
            await asyncio.to_thread(shutil.copyfile, source, target)
        except OSError as exc:
            raise HTTPException(409, f"导出失败：{exc}") from exc
        return {"ok": True, "path": str(target), "source": str(source)}

    app.state.log_attachments = attachments = log_files.LogAttachments()

    def attach_path(uid, root, path: Path, *, picked=False):
        try:
            candidate = path.resolve()
            if not picked and (
                (root / "logs").resolve() != candidate.parent or candidate.parent.parent != root.resolve()
            ):
                raise HTTPException(403, "日志不在当前游戏目录中，请手动选择")
            with candidate.open("rb") as stream:
                return attachments.attach(uid, root, candidate.name, stream, log_exit_code(candidate))
        except OSError:
            raise HTTPException(409, "无法读取这份日志，请重新选择") from None

    @app.post("/api/launch/logs/attachment")
    def attach_log(request: Request, file: UploadFile | None = File(default=None), user=Depends(current)):
        """Prepare a reference only. A model never runs until the player sends a chat turn."""
        require_loopback(request)
        with launch_lock:
            runtime.require_installed()
            root = spec.minecraft_dir()
            if file is None:
                game = game_proc.GAMES.get()
                candidates = [
                    game.log_path if game else None,
                    log_analysis.latest_log(),
                    root / "logs" / "latest.log",
                    game_proc.failure_log_path(),
                ]
                latest = next((Path(p) for p in candidates if p and Path(p).is_file()), None)
                if not latest:
                    raise HTTPException(409, "还没有可用的启动日志，可以手动选择文件")
        if file is not None:
            return attachments.attach(user["id"], root, file.filename or "uploaded.log", file.file)
        return attach_path(user["id"], root, latest)

    @app.post("/api/launch/logs/selection")
    def select_log(request: Request, selection: LogSelection, user=Depends(current)):
        require_loopback(request)
        with launch_lock:
            root = spec.minecraft_dir()
            path = current_log()
            # Only the server chooses the file. Never open a client-supplied path.
            if (
                selection.source != path.name
                or path.resolve().parent != (root / "logs").resolve()
                or path.is_symlink()
            ):
                raise HTTPException(409, "启动日志已切换，请刷新后重新选取")
        return attachments.attach_selection(user["id"], root, path, selection.numbers, selection.digest)

    @app.post("/api/launch/logs/pick")
    async def pick_log(request: Request, attach: bool = False, user=Depends(current)):
        """Open the native Open dialog, defaulting to the launcher log folder."""
        require_loopback(request)
        with launch_lock:
            runtime.require_installed()
            folder = spec.minecraft_dir() / "logs"
        folder.mkdir(parents=True, exist_ok=True)
        chosen = await dialogs.choose_for_request(request, dialogs.choose_open_path, folder)
        if not chosen:
            return {"cancelled": True}
        candidate = Path(chosen).expanduser().resolve()
        if not candidate.is_file():
            raise HTTPException(404, "日志文件不存在")
        if attach:
            return await asyncio.to_thread(attach_path, user["id"], folder.parent, candidate, picked=True)
        log_files.remember_picked(candidate)
        return {"path": str(candidate), "name": candidate.name, "size": candidate.stat().st_size}

    @app.post("/api/launch/logs/reveal")
    def reveal_log(body: settings_store.RevealInput, request: Request, user=Depends(current)):
        """Show the failure log in Explorer (select the file)."""
        require_loopback(request)
        runtime.require_installed()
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

    def log_exit_code(path):
        if path is not None:
            game = game_proc.GAMES.get()
            if game and Path(game.log_path).resolve() == path.resolve():
                return game.process.poll()
            with game_proc._FAILURE_LOCK:
                failure = dict(game_proc.LAST_FAILURE)
            if path.resolve() in {Path(p).resolve() for p in (failure.get("path"), failure.get("log")) if p}:
                return failure.get("exit_code")
        return None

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
        if file is None:
            runtime.require_installed()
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

        # In split deployments the local worker has no model credentials.
        cfg = None
        if app.state.mode == "standalone":
            from atlas.ai import settings as ai_settings

            cfg = ai_settings.player_config(db, "text", user["id"])
        evidence = log_analysis.build_evidence(
            text, path=name, parsed=parsed, exit_code=log_exit_code(source_path)
        )
        use_model = bool(cfg and cfg.enabled)
        allow_followup = str(followup).lower() in ("true", "1", "on")

        def emit(event: str, payload: dict) -> str:
            return f"event: {event}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"

        def stream():
            yield emit(
                "start",
                {
                    "file": name,
                    "bytes": len(raw),
                    "sha256": hashlib.sha256(raw).hexdigest()[:12],
                    "lines": parsed.line_count,
                    "mode": "在线模型" if use_model else "本地规则",
                    "model": cfg.model if use_model else "",
                    "offline_mode": evidence["meta"].get("offline_mode", False),
                },
            )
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

            @ai_usage.purpose("日志诊断")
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

            worker = threading.Thread(target=copy_context().run, args=(work,), daemon=True)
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
        runtime.require_installed()
        game = game_proc.GAMES.get()
        path = Path(game.log_path) if game else None
        if not path:
            latest = log_analysis.latest_log()
            if not latest:
                return {"path": "", "text": "", "offset": 0, "reset": True, "running": False}
            path = Path(latest)
            if path.is_symlink():
                raise HTTPException(409, "请手动选择日志文件")
        running = bool(game and game.alive())
        limit = max(1, min(int(lines), 500))
        try:
            size = path.stat().st_size
        except OSError:
            return {
                "path": str(path),
                "text": "",
                "offset": 0,
                "reset": offset < 0,
                "running": running,
            }
        if offset < 0 or offset > size:
            # Use the same complete-line boundary as incremental reads.
            rows = deque(maxlen=limit)
            count = size = 0
            with path.open("rb") as stream:
                for raw in stream:
                    if running and not raw.endswith(b"\n"):
                        break
                    size += len(raw)
                    count += 1
                    rows.append(raw.rstrip(b"\r\n").decode("utf-8", errors="replace"))
            return {
                "path": str(path),
                "first_line": count - len(rows) + 1,
                "line_count": len(rows),
                "text": "\n".join(rows),
                "offset": size,
                "reset": True,
                "running": running,
            }
        if offset == size:
            return {
                "path": str(path),
                "text": "",
                "offset": size,
                "reset": False,
                "running": running,
            }
        with open(path, "rb") as handle:
            handle.seek(offset)
            chunk = handle.read()
        # Only emit whole lines so a multi-byte character or a half-written
        # line is never decoded as garbage; retry next poll instead.
        cut = chunk.rfind(b"\n") if running else len(chunk) - 1
        if cut == -1:
            if running:
                return {
                    "path": str(path),
                    "text": "",
                    "offset": offset,
                    "reset": False,
                    "running": True,
                }
            cut = len(chunk) - 1
        complete = chunk[: cut + 1]
        return {
            "path": str(path),
            "text": complete.decode("utf-8", errors="replace"),
            "offset": offset + len(complete),
            "reset": False,
            "running": running,
        }
