"""Co-op lobby: Radmin VPN aware Minecraft server hosting and one-click join.

The launcher control API stays loopback-only. The Minecraft server itself listens
on 0.0.0.0 when a non-local mode is selected, and the invite address is the
Radmin/LAN address rather than 127.0.0.1.
"""
from __future__ import annotations

import json
import re
import shutil
import socket
import subprocess
import threading
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from fastapi import Depends, HTTPException, Request
from pydantic import BaseModel, Field

from backend.security import now
from .launch import process as game_proc, java as java_env, memory as ram, runtime, settings as settings_store, spec


SCHEMA = """
CREATE TABLE IF NOT EXISTS coop_sessions(
 id INTEGER PRIMARY KEY,
 host INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 mode TEXT NOT NULL,
 address TEXT NOT NULL,
 port INTEGER NOT NULL,
 status TEXT NOT NULL,
 created_at TEXT NOT NULL,
 stopped_at TEXT
);
CREATE TABLE IF NOT EXISTS coop_members(
 session INTEGER NOT NULL REFERENCES coop_sessions(id) ON DELETE CASCADE,
 uid INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 username TEXT NOT NULL,
 ready INTEGER NOT NULL DEFAULT 0,
 joined_at TEXT NOT NULL,
 PRIMARY KEY(session,uid)
);
"""

FABRIC_SERVER_JAR = "https://meta.fabricmc.net/v2/versions/loader/1.20.1/0.19.4/1.0.1/server/jar"
RADMIN_DOWNLOAD = "https://www.radmin-vpn.com/"


class ServerInput(BaseModel):
    mode: str = Field(default="radmin", pattern="^(radmin|lan|local)$")
    port: int = Field(default=25565, ge=1024, le=65535)
    memory_mb: int = Field(default=2048, ge=1024, le=8192)
    address: str = Field(default="", max_length=120)


class JoinInput(BaseModel):
    host: str = Field(min_length=3, max_length=120, pattern=r"^[A-Za-z0-9._:-]+$")
    port: int = Field(default=25565, ge=1024, le=65535)
    java_path: str = Field(default="", max_length=500)
    memory_mb: int = Field(default=0, ge=0, le=32768)
    width: int = Field(default=0, ge=0, le=7680)
    height: int = Field(default=0, ge=0, le=7680)
    username: str = Field(default="", max_length=16)


class ReadyInput(BaseModel):
    ready: bool = True


def _require_loopback(request: Request) -> None:
    import os
    import socket as _socket

    if os.environ.get("ATLAS_ALLOW_REMOTE_LAUNCH") == "1":
        return
    host = request.client.host if request.client else ""
    try:
        if host in ("127.0.0.1", "::1", "localhost"):
            return
        if host and _socket.gethostbyname(host) in ("127.0.0.1", "::1"):
            return
    except OSError:
        pass
    raise HTTPException(403, "仅允许在本机启动联机服务或游戏")


def _radmin_ip() -> str:
    if not re.match(r"^win32", __import__("sys").platform):
        return ""
    try:
        result = subprocess.run(
            ["ipconfig", "/all"], capture_output=True, text=True,
            encoding="utf-8", errors="ignore", timeout=6,
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    for block in re.split(r"\n\s*\n", result.stdout or ""):
        if "radmin" not in block.lower():
            continue
        for line in block.splitlines():
            if "ipv4" in line.lower():
                match = re.findall(r"\d{1,3}(?:\.\d{1,3}){3}", line)
                if match:
                    return match[-1]
    return ""


def _lan_ip() -> str:
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect(("8.8.8.8", 80))
        return sock.getsockname()[0]
    except OSError:
        return ""
    finally:
        sock.close()


def install(app, db, current, all_mods, draft_of):
    with db.connect() as con:
        con.executescript(SCHEMA)

    state = {"process": None, "session": None, "log": None, "address": "", "mode": ""}
    lock = threading.Lock()

    def server_dir() -> Path:
        return spec.root_dir() / "coop-server"

    def ensure_server_dir() -> Path:
        path = server_dir()
        path.mkdir(parents=True, exist_ok=True)
        (path / "mods").mkdir(exist_ok=True)
        return path

    def jar_path() -> Path:
        return server_dir() / "fabric-server.jar"

    def log_path() -> Path:
        return server_dir() / "server.log"

    def ensure_jar() -> Path:
        root = ensure_server_dir()
        target = root / "fabric-server.jar"
        if target.is_file() and target.stat().st_size > 1000:
            return target
        temp = target.with_suffix(".jar.download")
        with urllib.request.urlopen(FABRIC_SERVER_JAR, timeout=90) as response, temp.open("wb") as out:
            shutil.copyfileobj(response, out)
        if temp.stat().st_size < 1000:
            temp.unlink(missing_ok=True)
            raise HTTPException(502, "Fabric 服务端下载异常，请稍后重试")
        temp.replace(target)
        return target

    def whitelist(con) -> None:
        rows = con.execute(
            "SELECT u.username AS account, COALESCE(NULLIF(ls.username,''), u.username) AS mc "
            "FROM users u LEFT JOIN launch_settings ls ON ls.uid=u.id"
        ).fetchall()
        names, entries = set(), []
        for row in rows:
            name = row["mc"] or row["account"]
            if not spec.USERNAME_RE.fullmatch(name) or name in names:
                continue
            names.add(name)
            entries.append({"uuid": spec.offline_uuid(name), "name": name})
        (server_dir() / "whitelist.json").write_text(json.dumps(entries, ensure_ascii=False), encoding="utf-8")

    def configure(con, port: int) -> None:
        root = ensure_server_dir()
        (root / "eula.txt").write_text("eula=true\n", encoding="utf-8")
        (root / "server.properties").write_text(
            "\n".join([
                f"server-port={port}",
                "server-ip=0.0.0.0",
                "online-mode=false",
                "white-list=true",
                "enforce-whitelist=true",
                "max-players=20",
                "view-distance=8",
                "simulation-distance=6",
                "motd=BlockAtlas Co-op",
                "",
            ]),
            encoding="utf-8",
        )
        whitelist(con)

    def snapshot() -> dict:
        with lock:
            process = state["process"]
            running = bool(process and process.poll() is None)
            return {
                "running": running,
                "pid": process.pid if process else None,
                "mode": state["mode"],
                "address": state["address"] or "",
                "session": state["session"],
                "log": str(log_path()),
            }

    def tail_log(limit: int = 120) -> str:
        path = log_path()
        if not path.is_file():
            return ""
        lines = path.read_text(encoding="utf-8", errors="ignore").splitlines()
        return "\n".join(lines[-limit:])

    def member_name(con, user, override: str = "") -> str:
        if override and spec.USERNAME_RE.fullmatch(override):
            return override
        row = con.execute("SELECT username FROM launch_settings WHERE uid=?", (user["id"],)).fetchone()
        name = (row["username"] if row else "") or user["username"]
        return name if spec.USERNAME_RE.fullmatch(name) else "BlockAtlas"

    @app.get("/api/coop/status")
    def status(user=Depends(current)):
        radmin = _radmin_ip()
        return {
            "radmin": {
                "detected": bool(radmin),
                "address": radmin,
                "download_url": RADMIN_DOWNLOAD,
                "steps": [
                    "从官网下载并安装 Radmin VPN（安装时允许虚拟网卡驱动）",
                    "所有玩家加入同一个 Radmin 网络",
                    "回到这里点「刷新检测」，房主复制虚拟地址开服",
                ],
            },
            "lan_address": _lan_ip(),
            "server": snapshot(),
            "fabric_jar": jar_path().is_file(),
            "logs": tail_log(40),
        }

    @app.post("/api/coop/radmin/refresh")
    def refresh_radmin(user=Depends(current)):
        return {"detected": bool(_radmin_ip()), "address": _radmin_ip()}

    @app.post("/api/coop/server/start")
    def start_server(request: Request, body: ServerInput, user=Depends(current)):
        _require_loopback(request)
        with lock:
            if state["process"] and state["process"].poll() is None:
                raise HTTPException(409, "联机服务已经在运行")
        if body.mode == "radmin":
            address = body.address.strip() or _radmin_ip()
            if not address:
                raise HTTPException(422, "没有检测到 Radmin 虚拟 IP，请先安装并加入同一个 Radmin 网络")
        elif body.mode == "lan":
            address = _lan_ip()
            if not address:
                raise HTTPException(422, "没有检测到局域网 IP")
        else:
            address = "127.0.0.1"

        jar = ensure_jar()
        with db.connect() as con:
            configure(con, body.port)
            java = java_env.resolve_java(con, "")
        if not java:
            raise HTTPException(409, "找不到 Java，请先在安装游戏页完成一键安装")

        log_file = log_path().open("ab", buffering=0)
        command = [java, f"-Xmx{body.memory_mb}M", "-jar", str(jar), "nogui"]
        log_file.write(("=== BlockAtlas co-op server ===\n" + now() + "\n" + " ".join(command) + "\n\n").encode("utf-8"))
        process = subprocess.Popen(command, cwd=str(server_dir()), stdout=log_file, stderr=subprocess.STDOUT)
        with db.connect() as con:
            cur = con.execute(
                "INSERT INTO coop_sessions(host,mode,address,port,status,created_at) VALUES(?,?,?,?,?,?)",
                (user["id"], body.mode, address, body.port, "running", now()),
            )
            session_id = cur.lastrowid
            con.execute(
                "INSERT OR REPLACE INTO coop_members(session,uid,username,ready,joined_at) VALUES(?,?,?,?,?)",
                (session_id, user["id"], member_name(con, user), 1, now()),
            )
        with lock:
            state.update(process=process, session=session_id, log=log_file, address=address, mode=body.mode)
        return {"ok": True, "address": address, "port": body.port, "session": session_id, "command": command}

    @app.post("/api/coop/server/stop")
    def stop_server(request: Request, user=Depends(current)):
        _require_loopback(request)
        with lock:
            process = state["process"]
            if process and process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    process.kill()
            if state["log"]:
                state["log"].close()
            session = state["session"]
            state.update(process=None, log=None, session=None, address="", mode="")
        if session:
            with db.connect() as con:
                con.execute("UPDATE coop_sessions SET status='stopped', stopped_at=? WHERE id=?", (now(), session))
        return {"ok": True}

    @app.get("/api/coop/logs")
    def logs(user=Depends(current)):
        return {"text": tail_log(160)}

    @app.get("/api/coop/session")
    def session(user=Depends(current)):
        with db.connect() as con:
            row = con.execute("SELECT * FROM coop_sessions ORDER BY id DESC LIMIT 1").fetchone()
            if not row:
                return {"session": None, "members": []}
            members = [
                {"uid": m["uid"], "username": m["username"], "ready": bool(m["ready"])}
                for m in con.execute("SELECT * FROM coop_members WHERE session=? ORDER BY joined_at", (row["id"],))
            ]
            return {"session": dict(row), "members": members}

    @app.post("/api/coop/ready")
    def ready(body: ReadyInput, user=Depends(current)):
        with db.connect() as con:
            row = con.execute("SELECT id FROM coop_sessions ORDER BY id DESC LIMIT 1").fetchone()
            if not row:
                raise HTTPException(409, "当前没有联机会话")
            con.execute(
                "INSERT OR REPLACE INTO coop_members(session,uid,username,ready,joined_at) VALUES(?,?,?,?,?)",
                (row["id"], user["id"], member_name(con, user), int(body.ready), now()),
            )
        return {"ok": True}

    @app.post("/api/coop/join")
    def join(request: Request, body: JoinInput, user=Depends(current)):
        _require_loopback(request)
        if game_proc.GAMES.running():
            raise HTTPException(409, "已有游戏在运行，请先停止")
        with db.connect() as c:
            install_state = runtime.install_state()
            if install_state["state"] != "ready":
                raise HTTPException(409, install_state["detail"])
            stored = settings_store.load_settings(c, user["id"])
            java = java_env.resolve_java(c, body.java_path or stored["java_path"])
        if not java:
            raise HTTPException(409, "找不到可用的 Java")
        settings = {
            "memory_mode": "manual" if body.memory_mb else stored["memory_mode"],
            "memory_mb": body.memory_mb or stored["memory_mb"],
            "width": body.width or stored["width"],
            "height": body.height or stored["height"],
            "jvm_args": stored["jvm_args"],
            "username": body.username or stored["username"],
        }
        if not spec.MEMORY_MIN <= int(settings["memory_mb"]) <= ram.memory_ceiling():
            raise HTTPException(422, "内存设置超出本机允许范围")
        if not spec.USERNAME_RE.fullmatch(settings["username"]):
            raise HTTPException(422, "离线用户名需为 1-16 位字母、数字或下划线")
        with db.connect() as c:
            command, effective = runtime.build_command(c, settings, draft_of(c, user), java, user)
        command.extend(["--server", body.host, "--port", str(body.port)])

        log_dir = spec.minecraft_dir() / "logs"
        log_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-%f")
        client_log = log_dir / f"blockatlas-coop-{stamp}.log"
        with client_log.open("xb", buffering=0) as out:
            out.write(("=== BlockAtlas co-op join ===\n" + now() + "\n" + " ".join(command) + "\n\n").encode("utf-8"))
            process = subprocess.Popen(command, cwd=str(spec.minecraft_dir()), stdout=out, stderr=subprocess.STDOUT)
        game_proc.GAMES.retire_finished()
        game_proc.clear_failure()
        game = game_proc.GAMES.start(process, client_log, effective | {"server": body.host, "port": body.port})

        with db.connect() as c:
            row = c.execute("SELECT id FROM coop_sessions ORDER BY id DESC LIMIT 1").fetchone()
            if row:
                c.execute(
                    "INSERT OR REPLACE INTO coop_members(session,uid,username,ready,joined_at) VALUES(?,?,?,?,?)",
                    (row["id"], user["id"], settings["username"], 1, now()),
                )
        return {"ok": True, "game": game.snapshot(), "server": f"{body.host}:{body.port}"}
