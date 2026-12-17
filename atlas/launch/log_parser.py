"""Launch log discovery, parsing and redaction. No model or HTTP dependencies."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path

from .spec import minecraft_dir as minecraft_dir
from .spec import root_dir as root_dir

ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")
# [12:34:57] [main/INFO]: message
HEADER_RE = re.compile(
    r"^\[(?P<time>\d{1,2}:\d{2}:\d{2})\]\s*"
    r"\[(?P<thread>[^/\]\[]+)/(?P<level>[A-Z]+)\]:\s?(?P<msg>.*)$"
)
# [main/INFO]: message (no timestamp)
HEADER_NOTIME_RE = re.compile(r"^\[(?P<thread>[^/\]\[]+)/(?P<level>[A-Z]+)\]:\s?(?P<msg>.*)$")
EXC_RE = re.compile(
    r"^(?:Caused by:\s*)?((?:[A-Za-z_$][\w$]*\.)+[A-Za-z_$][\w$]*"
    r"(?:Exception|Error|Throwable))\b"
)
HEADER_KEYS = {"time", "version", "username", "memory", "window", "java", "command"}
LEVELS = {"TRACE", "DEBUG", "INFO", "WARN", "ERROR", "FATAL"}
SEVERITIES = {"fatal", "error", "warning", "ok", "unknown"}


def logs_dir(root: str | Path | None = None) -> Path:
    base = Path(root).expanduser() if root else root_dir()
    return base / ".minecraft" / "logs"


def list_logs(root: str | Path | None = None, limit: int = 50) -> list[dict]:
    """Launch logs, newest first, with size and mtime."""
    folder = logs_dir(root)
    if not folder.is_dir():
        return []
    rows = []
    try:
        entries = sorted(
            (p for p in folder.glob("blockatlas-launch-*.log") if p.name != "blockatlas-launch-failure.log"),
            key=lambda item: (item.stat().st_mtime_ns, item.name),
            reverse=True,
        )
    except OSError:
        return []
    for path in entries[: max(1, int(limit))]:
        try:
            stat = path.stat()
        except OSError:
            continue
        rows.append({"path": str(path), "size": stat.st_size, "mtime": stat.st_mtime})
    return rows


def latest_log(root: str | Path | None = None) -> str:
    rows = list_logs(root, limit=1)
    return rows[0]["path"] if rows else ""


# --------------------------------------------------------------------------- #
# Parsing
# --------------------------------------------------------------------------- #


@dataclass
class Block:
    """One log record plus every continuation line that belongs to it."""

    index: int  # 1-based line number of the first line
    time: str
    thread: str
    level: str
    message: str
    lines: list[str] = field(default_factory=list)

    def end(self) -> int:
        return self.index + len(self.lines) - 1


@dataclass
class ParsedLog:
    lines: list[str]
    blocks: list[Block]
    levels: dict[str, int]
    line_levels: dict[int, str]
    header: dict

    @property
    def line_count(self) -> int:
        return len(self.lines)


def _clean(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _parse_header(lines: list[str]) -> dict:
    header: dict = {}
    for line in lines[:16]:
        if HEADER_RE.match(line):
            break
        match = re.match(r"^([a-z_]+)=(.*)$", line)
        if match and match.group(1) in HEADER_KEYS:
            header[match.group(1)] = match.group(2).strip()
    return header


def parse(text: str) -> ParsedLog:
    """Split a launcher log into header, blocks, levels and per-line levels."""
    lines = [ANSI_RE.sub("", line) for line in _clean(text).split("\n")]
    if lines and lines[-1] == "":
        lines.pop()

    blocks: list[Block] = []
    current: Block | None = None
    for number, line in enumerate(lines, start=1):
        match = HEADER_RE.match(line) or HEADER_NOTIME_RE.match(line)
        if match:
            current = Block(
                index=number,
                time=match.groupdict().get("time") or "",
                thread=match.group("thread"),
                level=match.group("level").upper(),
                message=match.group("msg"),
                lines=[line],
            )
            blocks.append(current)
            continue
        if current is None:
            current = Block(index=number, time="", thread="", level="", message=line, lines=[line])
            blocks.append(current)
        else:
            current.lines.append(line)

    levels: dict[str, int] = {}
    line_levels: dict[int, str] = {}
    for block in blocks:
        if block.level:
            levels[block.level] = levels.get(block.level, 0) + 1
        for number in range(block.index, block.end() + 1):
            line_levels[number] = block.level

    return ParsedLog(
        lines=lines,
        blocks=blocks,
        levels=levels,
        line_levels=line_levels,
        header=_parse_header(lines),
    )


def read_log(path: str | Path) -> str:
    return Path(path).read_text("utf-8", errors="replace")


# --------------------------------------------------------------------------- #
# Redaction
# --------------------------------------------------------------------------- #


def _redaction_pairs(root: str | Path | None = None) -> list[tuple[str, str]]:
    home = str(Path.home())
    profile = os.environ.get("USERPROFILE") or ""
    local = os.environ.get("LOCALAPPDATA") or ""
    game = str(Path(root).expanduser() if root else root_dir())
    raw = {
        home: "<home>",
        profile: "<home>",
        local: "<localappdata>",
        game: "<game>",
    }
    pairs: dict[str, str] = {}
    for prefix, label in raw.items():
        if len(prefix) < 4:
            continue
        for variant in {prefix, prefix.replace("\\", "/"), prefix.replace("/", "\\")}:
            pairs[variant] = label
    return sorted(pairs.items(), key=lambda item: len(item[0]), reverse=True)


def redact(text: str, root: str | Path | None = None) -> str:
    """Remove the launch command, user paths and the offline username."""
    if not text:
        return text
    value = str(text)
    value = re.sub(r"(?m)^command=.*$", "command=<redacted>", value)
    value = re.sub(
        r"(?i)(\b(?:(?:access[_-]?|refresh[_-]?|BLOCKATLAS_CHAT_)?token|x-blockatlas-game|atlas_session|api[_-]?key|password|authorization|sessionid)"
        r"""["']?(?:\s*[:=]\s*|\s+)["']?(?:Bearer\s+)?)[^\s"']+""",
        r"\1<redacted>",
        value,
    )
    value = re.sub(r"(?i)\bBearer\s+\S+|\bsk-[A-Za-z0-9_-]{16,}", "<redacted>", value)
    value = re.sub(r"(?i)\[CHAT\].*", "[CHAT] <redacted>", value)
    for needle, label in _redaction_pairs(root):
        value = re.sub(re.escape(needle), label, value, flags=re.IGNORECASE)
    value = re.sub(r"(?i)(?:[A-Z]:[\\/]Users|/home|/Users)[\\/][^\\/\r\n]+", "<home>", value)
    value = re.sub(r"(?i)\busername=\S+", "username=<player>", value)
    value = re.sub(r"(?i)Setting user:\s*\S+", "Setting user: <player>", value)
    return value


def redact_player(text: str, name: str) -> str:
    """Also hide the offline player name, which the header itself reveals."""
    if not text or not name or len(name) < 3:
        return text
    return re.sub(re.escape(name), "<player>", text, flags=re.IGNORECASE)
