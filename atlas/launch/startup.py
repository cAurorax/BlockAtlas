"""Prepare and spawn a game. The caller holds spec.launch_lock throughout."""

import subprocess
from datetime import datetime, timezone
from pathlib import Path

from fastapi import HTTPException

from backend.auth.security import now

from . import game_chat, mods_sync, runtime, spec
from . import java as java_env
from . import memory as ram
from . import process as game_proc
from . import settings as settings_store


def resolve_settings(db, body, user):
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
    return settings, java


def start_game(db, draft, body, user, request):
    settings, java = resolve_settings(db, body, user)
    try:
        mods_sync.ensure_fabric_api()
    except (OSError, ValueError) as exc:
        raise HTTPException(409, f"无法准备 Fabric API，游戏未启动。{exc}") from exc
    try:
        major = java_env._major(java_env._java_release(Path(java))["version"])
        mods_sync.check_installed(str(major) if major else None)
    except (OSError, ValueError) as exc:
        raise HTTPException(409, f"游戏未启动。{exc}") from exc
    with db.connect() as c:
        command, effective = runtime.build_command(c, settings, draft, java, user)
    executable = Path(command[0]) if command else None
    if executable and executable.is_absolute() and not executable.is_file():
        raise HTTPException(409, f"Java 不存在：{executable}")
    env = game_chat.game_environment()
    grant = game_chat.Grant(request) if body.game_chat else None
    if grant:
        env.update(grant.attach(command))
        effective["game_chat"] = True
    return spawn(command, effective, env, grant, java)


def spawn(command, effective, env, grant, java):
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
            env=env,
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
    game = game_proc.GAMES.start(process, log_path, effective, chat_grant=grant)
    return {"ok": True, "game": game.snapshot()}
