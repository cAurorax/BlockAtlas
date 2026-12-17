"""Public log analysis API shared by the launch routes and standalone TUI."""

from __future__ import annotations

from .log_evidence import build_evidence, build_evidence_from_file, group_errors
from .log_model import FINAL_NOTE, SYSTEM_PROMPT, analyze, normalize_result, run_queries
from .log_parser import (
    ANSI_RE,
    EXC_RE,
    HEADER_KEYS,
    HEADER_NOTIME_RE,
    HEADER_RE,
    LEVELS,
    SEVERITIES,
    Block,
    ParsedLog,
    latest_log,
    list_logs,
    logs_dir,
    minecraft_dir,
    parse,
    read_log,
    redact,
    redact_player,
    root_dir,
)
from .log_rules import BENIGN_PATTERNS, EXIT_RULES, RULES, drop_benign_causes, local_diagnosis

__all__ = [
    "ANSI_RE",
    "HEADER_RE",
    "HEADER_NOTIME_RE",
    "EXC_RE",
    "HEADER_KEYS",
    "LEVELS",
    "SEVERITIES",
    "Block",
    "ParsedLog",
    "root_dir",
    "minecraft_dir",
    "logs_dir",
    "list_logs",
    "latest_log",
    "parse",
    "read_log",
    "redact",
    "redact_player",
    "group_errors",
    "build_evidence",
    "build_evidence_from_file",
    "local_diagnosis",
    "drop_benign_causes",
    "normalize_result",
    "run_queries",
    "analyze",
    "RULES",
    "EXIT_RULES",
    "SYSTEM_PROMPT",
    "FINAL_NOTE",
    "BENIGN_PATTERNS",
]
