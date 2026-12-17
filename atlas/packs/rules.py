"""Offline selection rules shared by staging, snapshot validation and diagnostics."""

from __future__ import annotations

from fastapi import HTTPException

from .dependencies.engine import analyze, errors, index
from .foundation import FABRIC_API


def dependency_matches(entry, dep, catalog):
    key = entry.get("slug") or next((s for s, v in catalog.items() if v is entry), "_source")
    report = analyze({**catalog, key: entry}, [*catalog, key])
    return not any(row["source"] == key and row["target"] == dep for row in errors(report))


def require_valid(catalog, mods, *, kinds=None):
    report = analyze(catalog, mods)
    for row in errors(report):
        if not kinds or row["kind"] in kinds:
            raise HTTPException(422, row["message"])
    return report


def validate_versions(catalog, mods):
    require_valid(catalog, mods, kinds={"version", "duplicate", "environment"})


def complete_dependencies(mods, catalog, *, removing=(), allow_missing=False):
    """Expand transitively in declaration order, once per component, even for cycles."""
    mods[:] = [key for key in mods if key != FABRIC_API]
    blocked = set(removing)
    added = []
    available = index(catalog)
    while True:
        report = analyze(catalog, mods)
        before = len(mods)
        problems = errors(report)
        # A missing project may itself provide an unresolved Fabric ID.
        known = [r for r in problems if r["kind"] == "missing" and r["target"] in catalog]
        for row in known or problems:
            if row["kind"] == "unknown" and not allow_missing:
                raise HTTPException(422, row["message"])
            if row["kind"] != "missing":
                continue
            target = row["target"]
            dep = available.get(target, (target, None))[0]
            if dep in blocked:
                raise HTTPException(422, f"{row['source']} 仍需要 {dep}")
            if dep in added:
                continue
            if dep not in catalog or dep in mods:
                if allow_missing:
                    continue
                raise HTTPException(422, row["message"] + "，请联网重新加入")
            mods.append(dep)
            added.append(dep)
        if before == len(mods):
            return added


def check_conflicts(mods, catalog):
    require_valid(catalog, mods, kinds={"conflict"})


def prepare_selection(mods, catalog):
    """Strict additions expand dependencies before validating the resulting graph."""
    added = complete_dependencies(mods, catalog)
    require_valid(catalog, mods)
    return added


def symmetric_conflicts(mods: list[str], cat: dict[str, dict]) -> list[tuple[str, str]]:
    return sorted(
        {
            tuple(sorted((row["source"], row["target"])))
            for row in errors(analyze(cat, mods))
            if row["kind"] in ("version", "conflict", "duplicate")
        }
    )


def missing_deps(mods: list[str], cat: dict[str, dict]) -> list[str]:
    return list(
        dict.fromkeys(row["target"] for row in errors(analyze(cat, mods)) if row["kind"] == "missing")
    )
