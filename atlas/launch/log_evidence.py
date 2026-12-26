"""Group errors and prepare bounded, redacted evidence for diagnosis."""

from __future__ import annotations

import json
import re
from pathlib import Path

from .log_parser import EXC_RE, Block, ParsedLog, parse, read_log, redact, redact_player
from .log_rules import detect_render_conflict

# --------------------------------------------------------------------------- #
# Signatures and grouping
# --------------------------------------------------------------------------- #


def _exception_line(block: Block) -> str:
    for line in block.lines:
        if EXC_RE.match(line.strip()):
            return line.strip()
    return ""


def _signature(block: Block) -> str:
    """Group key: the message with volatile parts (numbers, ids) collapsed.

    The exception class is deliberately *not* part of the key: Fabric often
    logs the same failure once with a stack trace and once without, and those
    belong to one group.  The class is surfaced separately as ``exception``.
    """
    text = re.sub(r"\s+", " ", block.message).strip()
    text = re.sub(r"\b[0-9a-f]{8,}\b", "<id>", text, flags=re.IGNORECASE)
    text = re.sub(r"\d+", "<n>", text)
    return text[:100] or "(空消息)"


def _exception_class(block: Block) -> str:
    line = _exception_line(block)
    if not line:
        return ""
    match = EXC_RE.match(line.split(":", 1)[0])
    return match.group(1) if match else ""


def _stack(block: Block) -> list[str]:
    for position, line in enumerate(block.lines):
        if EXC_RE.match(line.strip()):
            return [item.strip() for item in block.lines[position : position + 14]]
    # No Java exception: keep the message plus a few continuation lines.
    return [block.message, *[line.strip() for line in block.lines[1:8]]]


def group_errors(parsed: ParsedLog, max_context: int = 3) -> list[dict]:
    """Merge repeated WARN/ERROR/FATAL records by level and signature."""
    groups: dict[tuple[str, str], dict] = {}
    order: list[tuple[str, str]] = []
    for position, block in enumerate(parsed.blocks):
        interesting = block.level in ("WARN", "ERROR", "FATAL")
        if not interesting and not _exception_line(block):
            continue
        if block.level in ("TRACE", "DEBUG"):
            continue
        signature = _signature(block)
        key = (block.level, signature)
        if key not in groups:
            before = parsed.blocks[position - 1].lines[-max_context:] if position else []
            after = (
                parsed.blocks[position + 1].lines[:max_context] if position + 1 < len(parsed.blocks) else []
            )
            groups[key] = {
                "level": block.level,
                "count": 0,
                "signature": signature,
                "exception": _exception_class(block),
                "first_line_no": block.index,
                "first_line": block.message[:300],
                "context_before": [line.strip() for line in before],
                "context_after": [line.strip() for line in after],
                "stack": _stack(block),
            }
            order.append(key)
        groups[key]["count"] += 1
    rank = {"FATAL": 0, "ERROR": 1, "WARN": 2, "INFO": 3, "": 4}
    rows = [groups[key] for key in order]
    rows.sort(key=lambda row: (rank.get(row["level"], 5), -row["count"], row["first_line_no"]))
    return rows


# --------------------------------------------------------------------------- #
# Evidence pack
# --------------------------------------------------------------------------- #


def _parse_version(value: str) -> tuple[str, str, str]:
    match = re.fullmatch(r"fabric-loader-([\d.]+)-([\d.]+)", value.strip())
    if match:
        return match.group(2), "fabric", match.group(1)
    if re.fullmatch(r"[\d.]+", value.strip()):
        return value.strip(), "", ""
    return "", "", ""


def _parse_memory(value: str) -> tuple:
    match = re.match(r"(\d+)\s*MB(?:\s*\((\w+)\))?", value.strip(), re.IGNORECASE)
    if not match:
        return None, ""
    return int(match.group(1)), (match.group(2) or "").lower()


def _size(payload) -> int:
    return len(json.dumps(payload, ensure_ascii=False).encode("utf-8"))


def _fit(evidence: dict, max_bytes: int) -> dict:
    """Trim groups, stacks and tail until the UTF-8 JSON fits the budget."""
    if _size(evidence) <= max_bytes:
        return evidence
    evidence["meta"]["truncated"] = True
    while len(evidence["errors"]) > 1 and _size(evidence) > max_bytes:
        evidence["errors"].pop()
    for group in evidence["errors"]:
        while len(group["stack"]) > 4 and _size(evidence) > max_bytes:
            group["stack"].pop()
    while len(evidence["tail"]) > 10 and _size(evidence) > max_bytes:
        evidence["tail"].pop(0)
    # Shrink long free-text fields before giving up on whole records.
    for _ in range(400):
        if _size(evidence) <= max_bytes:
            break
        longest, target = "", None
        for group in evidence["errors"]:
            for key in ("signature", "first_line"):
                value = group.get(key) or ""
                if len(value) > len(longest):
                    longest, target = value, (group, key)
        for line in evidence["tail"]:
            if len(line) > len(longest):
                longest, target = line, None
        if target and len(longest) >= 40:
            group, key = target
            group[key] = longest[: max(20, len(longest) // 2)] + "…"
        elif len(longest) >= 40:
            for index, line in enumerate(evidence["tail"]):
                if line == longest:
                    evidence["tail"][index] = longest[: max(20, len(longest) // 2)] + "…"
                    break
        elif evidence["tail"]:
            evidence["tail"].pop(0)
        elif evidence["errors"]:
            evidence["errors"].pop()
        elif "render_conflict" in evidence:
            evidence.pop("render_conflict")
        else:
            break
    return evidence


def _offline_mode(command: str) -> bool:
    """BlockAtlas only launches offline, which is visible through an empty token."""
    if not command:
        return False
    return bool(re.search(r"--accessToken\s+(\"\"|'')", command)) or "--accessToken" not in command


def build_evidence(
    text: str,
    *,
    path: str | Path = "",
    root: str | Path | None = None,
    exit_code: int | None = None,
    max_bytes: int = 16384,
    max_groups: int = 12,
    tail_lines: int = 60,
    parsed: ParsedLog | None = None,
) -> dict:
    """Build the redacted JSON evidence pack that is sent to a model."""
    parsed = parsed or parse(text)
    header = parsed.header
    minecraft, loader, loader_version = _parse_version(header.get("version", ""))
    memory_mb, memory_mode = _parse_memory(header.get("memory", ""))
    java_path = header.get("java", "")
    java_name = re.split(r"[\\/]", java_path.rstrip("\\/"))[-1] if java_path else ""
    player = header.get("username", "")

    def hide(value: str) -> str:
        return redact_player(redact(value, root), player)

    all_groups = group_errors(parsed)
    groups = all_groups[: max(1, int(max_groups))]
    errors = []
    for number, group in enumerate(groups, start=1):
        errors.append(
            {
                "id": number,
                "level": group["level"],
                "count": group["count"],
                "signature": hide(group["signature"]),
                "exception": hide(group.get("exception", "")),
                "first_line_no": group["first_line_no"],
                "first_line": hide(group["first_line"]),
                "context_before": [hide(line) for line in group["context_before"]],
                "context_after": [hide(line) for line in group["context_after"]],
                "stack": [hide(line) for line in group["stack"]],
            }
        )

    tail = [hide(line) for line in parsed.lines[-max(1, int(tail_lines)) :]] if parsed.lines else []
    evidence = {
        "path": hide(str(path)) if path else "",
        "meta": {
            "minecraft": minecraft,
            "loader": loader,
            "loader_version": loader_version,
            "java": hide(java_name),
            "memory_mb": memory_mb,
            "memory_mode": memory_mode,
            "window": hide(header.get("window", "")),
            "username": "<player>" if header.get("username") else "",
            "offline_mode": _offline_mode(header.get("command", "")),
            "exit_code": exit_code,
            "log_bytes": len(text.encode("utf-8")),
            "line_count": parsed.line_count,
            "truncated": False,
        },
        "stats": {
            "lines": parsed.line_count,
            "blocks": len(parsed.blocks),
            "levels": dict(parsed.levels),
            "error_groups": len(groups),
            "error_records": sum(group["count"] for group in groups),
        },
        "errors": errors,
        "tail": tail,
    }
    evidence["meta"]["truncated"] = len(groups) < len(all_groups)
    conflict = detect_render_conflict(parsed, hide)
    if conflict:
        evidence["render_conflict"] = conflict
    return _fit(evidence, max_bytes)


def build_evidence_from_file(
    path: str | Path,
    *,
    root: str | Path | None = None,
    exit_code: int | None = None,
    max_bytes: int = 16384,
    max_groups: int = 12,
    tail_lines: int = 60,
) -> dict:
    return build_evidence(
        read_log(path),
        path=path,
        root=root,
        exit_code=exit_code,
        max_bytes=max_bytes,
        max_groups=max_groups,
        tail_lines=tail_lines,
    )
