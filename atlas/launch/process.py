"""Running-game registry and the single auto-saved failure log."""
from __future__ import annotations

import os
import shutil
import subprocess
import threading
import time
import uuid
from pathlib import Path

from backend.auth.security import now

from . import spec

# --------------------------------------------------------------------------- #
# Process registry
# --------------------------------------------------------------------------- #


class GameProcess:
    """One running game, tracked so the UI can report and stop it."""

    def __init__(self, process: subprocess.Popen, log_path: Path, settings: dict):
        self.process = process
        self.log_path = log_path
        self.settings = settings
        self.started_at = now()
        self.stopped_by_user = False
        self.failed = False
        self.failure_log = ""
        self.chat_grant = None

    @property
    def pid(self) -> int:
        return self.process.pid

    def alive(self) -> bool:
        return self.process.poll() is None

    def snapshot(self) -> dict:
        return {
            "pid": self.pid,
            "running": self.alive(),
            "started_at": self.started_at,
            "exit_code": self.process.poll(),
            "log": str(self.log_path),
            "failed": self.failed,
            "failure_log": self.failure_log,
            "settings": self.settings,
        }


class GameRegistry:
    """Guards the single-game-at-a-time rule."""

    def __init__(self):
        self._lock = threading.Lock()
        self._current: GameProcess | None = None

    def get(self) -> GameProcess | None:
        with self._lock:
            current = self._current
        if current and not current.alive() and current.process.poll() is not None:
            return current  # keep the finished record so the UI can show the exit code
        return current

    def running(self) -> GameProcess | None:
        current = self.get()
        return current if current and current.alive() else None

    def retire_finished(self) -> None:
        with self._lock:
            if self._current and not self._current.alive():
                self._current = None

    def start(self, process: subprocess.Popen, log_path: Path, settings: dict, *, chat_grant=None) -> GameProcess:
        game = GameProcess(process, log_path, settings)
        game.chat_grant = chat_grant
        with self._lock:
            self._current = game
        threading.Thread(target=_watch_exit, args=(game,), daemon=True).start()
        return game

    def stop(self) -> dict:
        game = self.running()
        if not game:
            return {"ok": False, "reason": "当前没有正在运行的游戏"}
        game.stopped_by_user = True
        try:
            game.process.terminate()
            game.process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            game.process.kill()
        except OSError as exc:
            return {"ok": False, "reason": f"停止失败：{exc}"}
        with self._lock:
            self._current = game
        return {"ok": True, "pid": game.pid}


GAMES = GameRegistry()


# --------------------------------------------------------------------------- #
# Failure log (one auto-saved copy, overwritten on the next failure)
# --------------------------------------------------------------------------- #


FAILURE_LOG_NAME = "blockatlas-launch-failure.log"
LAST_FAILURE: dict = {}
_FAILURE_LOCK = threading.Lock()


def failure_log_path() -> Path:
    """The single auto-saved copy; overwritten on the next failure."""
    return spec.minecraft_dir() / "logs" / FAILURE_LOG_NAME


def save_failure_log(log_path: Path) -> str:
    temporary = None
    try:
        target = failure_log_path()
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.with_name(f'.{target.name}.{uuid.uuid4().hex}.tmp')
        shutil.copyfile(log_path, temporary)
        os.replace(temporary, target)
        return str(target)
    except OSError:
        return ""
    finally:
        if temporary:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass


def record_failure(log_path: Path, exit_code=None, reason: str = "", game=None) -> dict:
    with _FAILURE_LOCK:
        if game is not None and (GAMES.get() is not game or game.failed or game.stopped_by_user):
            return dict(LAST_FAILURE)
        saved = save_failure_log(log_path)
        LAST_FAILURE.clear()
        LAST_FAILURE.update(
            path=saved,
            log=str(log_path),
            exit_code=exit_code,
            reason=reason,
            stamp=f"{now()}-{time.time_ns()}",
        )
        if game is not None:
            game.failed = True
            game.failure_log = saved
        return dict(LAST_FAILURE)


def clear_failure() -> None:
    with _FAILURE_LOCK:
        LAST_FAILURE.clear()


def _watch_exit(game: "GameProcess") -> None:
    """Poll until the child exits; copy its log when the exit is a failure.

    ``poll()`` is used instead of ``wait()`` so a test double that resolves
    ``wait()`` immediately cannot change the process state behind our back.
    """
    while game.process.poll() is None:
        time.sleep(0.5)
    game.chat_grant = None
    code = game.process.poll()
    if code in (None, 0) or game.stopped_by_user or game.failed:
        return
    record_failure(game.log_path, code, f"游戏进程退出，退出码 {code}", game=game)
