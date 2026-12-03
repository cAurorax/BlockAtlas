"""Settings table, custom JVM arguments and request models."""
from __future__ import annotations

from pathlib import Path

from pydantic import BaseModel, Field, field_validator

from backend.security import now

from . import memory as ram, spec


# --------------------------------------------------------------------------- #
# Launch settings persistence
# --------------------------------------------------------------------------- #


def parse_jvm_args(text: str) -> list[str]:
    """Split the custom JVM argument string into argv tokens.

    Whitespace separates arguments; single or double quotes group a token so
    ``-Dfoo="hello world"`` stays one argument.  Backslashes are kept as-is so
    Windows paths in ``-D`` properties are not mangled (``shlex`` on POSIX
    would eat them).  Memory flags are rejected because the dedicated memory
    setting already owns ``-Xms`` / ``-Xmx``; structural flags are rejected
    because they would break the command the launcher assembles.
    """
    raw = (text or "").strip()
    if not raw:
        return []
    if len(raw) > spec.JVM_ARGS_MAX:
        raise ValueError(f"自定义 JVM 参数不能超过 {spec.JVM_ARGS_MAX} 个字符")
    tokens: list[str] = []
    buffer: list[str] = []
    quote: str | None = None
    for char in raw:
        if quote:
            if char == quote:
                quote = None
            else:
                buffer.append(char)
        elif char in ("'", '"'):
            quote = char
        elif char.isspace():
            if buffer:
                tokens.append("".join(buffer))
                buffer = []
        else:
            buffer.append(char)
    if quote:
        raise ValueError("自定义 JVM 参数中的引号未闭合")
    if buffer:
        tokens.append("".join(buffer))
    for token in tokens:
        if not token.startswith("-"):
            raise ValueError(f"自定义 JVM 参数「{token}」不是以 - 开头的选项")
        if token.startswith(spec.JVM_HEAP_FLAGS):
            raise ValueError("自定义 JVM 参数不能包含 -Xms / -Xmx / -Xmn，堆内存请用上方「内存分配」设置")
        if token.startswith(spec.JVM_RESERVED_FLAGS):
            raise ValueError(f"自定义 JVM 参数不能包含启动器保留的 {token.split('=', 1)[0]} 选项")
    return tokens


SCHEMA = """
CREATE TABLE IF NOT EXISTS java_runtimes (
 path TEXT PRIMARY KEY, version TEXT NOT NULL DEFAULT '', vendor TEXT NOT NULL DEFAULT '',
 arch TEXT NOT NULL DEFAULT '', major INTEGER NOT NULL DEFAULT 0,
 source TEXT NOT NULL DEFAULT 'system', seen_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS launch_settings (
 uid INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
 memory_mode TEXT NOT NULL DEFAULT 'auto',
 memory_mb INTEGER NOT NULL DEFAULT 4096,
 width INTEGER NOT NULL DEFAULT 1280,
 height INTEGER NOT NULL DEFAULT 720,
 jvm_args TEXT NOT NULL DEFAULT '',
 java_path TEXT NOT NULL DEFAULT '',
 username TEXT NOT NULL DEFAULT 'BlockAtlas',
 updated_at TEXT NOT NULL
);
"""

DEFAULT_SETTINGS = {
    "memory_mode": "auto",
    "memory_mb": 4096,
    "width": 1280,
    "height": 720,
    "jvm_args": "",
    "java_path": "",
    "username": "BlockAtlas",
}


def ensure_columns(c) -> None:
    """Add columns introduced after a database was first created.

    ``CREATE TABLE IF NOT EXISTS`` never alters an existing table, so installs
    upgraded from an older build would otherwise miss ``jvm_args``.
    """
    columns = {row["name"] for row in c.execute("PRAGMA table_info(launch_settings)")}
    if "jvm_args" not in columns:
        c.execute(
            "ALTER TABLE launch_settings ADD COLUMN jvm_args TEXT NOT NULL DEFAULT ''"
        )


def load_settings(c, uid: int) -> dict:
    row = c.execute("SELECT * FROM launch_settings WHERE uid=?", (uid,)).fetchone()
    if not row:
        return dict(DEFAULT_SETTINGS)
    data = dict(DEFAULT_SETTINGS)
    data.update({key: row[key] for key in row.keys() if key in DEFAULT_SETTINGS})
    return data


def save_settings(c, uid: int, data: dict) -> dict:
    payload = dict(DEFAULT_SETTINGS)
    payload.update({key: data[key] for key in data if key in DEFAULT_SETTINGS})
    c.execute(
        "INSERT INTO launch_settings(uid,memory_mode,memory_mb,width,height,"
        "jvm_args,java_path,username,updated_at)"
        " VALUES(?,?,?,?,?,?,?,?,?)"
        " ON CONFLICT(uid) DO UPDATE SET memory_mode=excluded.memory_mode,"
        " memory_mb=excluded.memory_mb,width=excluded.width,height=excluded.height,"
        " jvm_args=excluded.jvm_args,"
        " java_path=excluded.java_path,"
        " username=excluded.username,"
        " updated_at=excluded.updated_at",
        (
            uid,
            payload["memory_mode"],
            payload["memory_mb"],
            payload["width"],
            payload["height"],
            payload["jvm_args"],
            payload["java_path"],
            payload["username"],
            now(),
        ),
    )
    return payload


# --------------------------------------------------------------------------- #
# Request models
# --------------------------------------------------------------------------- #


class LaunchSettingsInput(BaseModel):
    memory_mode: str = Field(default="auto", max_length=8)
    memory_mb: int = Field(default=4096)
    width: int = Field(default=1280)
    height: int = Field(default=720)
    jvm_args: str = Field(default="", max_length=spec.JVM_ARGS_MAX)
    java_path: str = Field(default="", max_length=500)
    username: str = Field(default="BlockAtlas", max_length=16)

    @field_validator("memory_mode")
    @classmethod
    def check_mode(cls, value: str) -> str:
        if value not in ("auto", "manual"):
            raise ValueError("内存模式只能是 auto 或 manual")
        return value

    @field_validator("jvm_args")
    @classmethod
    def check_jvm_args(cls, value: str) -> str:
        try:
            parse_jvm_args(value)
        except ValueError as exc:
            raise ValueError(str(exc)) from exc
        return (value or "").strip()

    @field_validator("memory_mb")
    @classmethod
    def check_memory(cls, value: int) -> int:
        ceiling = ram.memory_ceiling()
        if not spec.MEMORY_MIN <= int(value) <= ceiling:
            raise ValueError(f"内存需在 {spec.MEMORY_MIN}-{ceiling} MB 之间（不超过本机内存的 70%）")
        return int(value)

    @field_validator("width")
    @classmethod
    def check_width(cls, value: int) -> int:
        if not spec.WIDTH_MIN <= int(value) <= spec.SIZE_MAX:
            raise ValueError(f"窗口宽度需在 {spec.WIDTH_MIN}-{spec.SIZE_MAX} 之间")
        return int(value)

    @field_validator("height")
    @classmethod
    def check_height(cls, value: int) -> int:
        if not spec.HEIGHT_MIN <= int(value) <= spec.SIZE_MAX:
            raise ValueError(f"窗口高度需在 {spec.HEIGHT_MIN}-{spec.SIZE_MAX} 之间")
        return int(value)

    @field_validator("username")
    @classmethod
    def check_username(cls, value: str) -> str:
        if not spec.USERNAME_RE.fullmatch(value or ""):
            raise ValueError("离线用户名需为 1-16 位字母、数字或下划线")
        return value


class LaunchInput(BaseModel):
    memory_mb: int = Field(default=0)
    width: int = Field(default=0)
    height: int = Field(default=0)
    java_path: str = Field(default="", max_length=500)
    username: str = Field(default="", max_length=16)
    trial_profile_id: int | None = Field(default=None, ge=0, le=2**63 - 1)


class JavaScanInput(BaseModel):
    store: bool = True


class RevealInput(BaseModel):
    path: str = Field(default="", max_length=1000)
