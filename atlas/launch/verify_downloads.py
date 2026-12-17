"""Uncached Modrinth checks before a directory transaction downloads anything."""

import json
import re
import urllib.parse
import urllib.request
from http.client import HTTPException

from atlas.packs.dependencies.engine import analyze, errors
from atlas.packs.dependencies.metadata import modrinth_edges
from atlas.resources.providers import ModrinthProvider


def _versions(ids):
    # Serial batches bound URL length and keep only one API request in flight.
    query = urllib.parse.urlencode({"ids": json.dumps(ids, separators=(",", ":"))})
    request = urllib.request.Request(
        ModrinthProvider.API_BASE + "versions?" + query,
        headers={"User-Agent": "BlockAtlas-DirectorySync/1.0"},
    )
    try:
        with urllib.request.urlopen(request, timeout=12) as response:
            return {row["id"]: row for row in json.load(response)}
    except (OSError, HTTPException, ValueError, TypeError, KeyError) as exc:
        raise ValueError("无法联网核验 Modrinth 版本，已暂停下载，请检查网络后重试。") from exc


def _project(entry):
    if entry.get("project_id"):
        return entry["project_id"]
    # Older catalog entries only recorded the CDN URL.
    for url in entry["file"]["downloads"]:
        match = re.match(r"https://cdn\.modrinth\.com/data/([A-Za-z0-9]+)/", url)
        if match:
            return match[1]


def verify_downloads(groups, transfers):
    selected = dict(groups.get("mods", {}))
    projects = {_project(item): slug for slug, item in selected.items()}
    ids = []
    for file in transfers:
        entry = groups[file.kind][file.slug]
        key = entry.get("id")
        if not re.fullmatch("[A-Za-z0-9_-]{1,64}", key or "") or not _project(entry):
            raise ValueError(f"{file.title} 缺少有效的项目或版本 ID，请重新选择。")
        ids.append(key)

    unique = list(dict.fromkeys(ids))
    releases = {}
    for start in range(0, len(unique), 50):
        releases.update(_versions(unique[start : start + 50]))
    for key, file in zip(ids, transfers):
        entry = groups[file.kind][file.slug]
        release = releases.get(key)
        loader = "fabric" if file.kind == "mods" else "iris"
        try:
            if (
                not release
                or release["project_id"] != _project(entry)
                or release["version_type"] != "release"
                or release.get("status") in ("archived", "draft", "scheduled", "unknown")
                or ModrinthProvider.GAME_VERSION not in release["game_versions"]
                or loader not in release["loaders"]
            ):
                raise ValueError(f"{file.title} 的所选版本不可用或不兼容，请重新选择。")
            if not any(
                row["url"] == file.source
                and row["filename"] == file.name
                and (not file.size or row["size"] == file.size)
                and all(row["hashes"].get(a, "").lower() == h for a, h in file.hashes.items())
                for row in release["files"]
            ):
                raise ValueError(f"{file.title} 的下载文件或哈希已变化，请重新选择版本。")
            if file.kind == "mods":
                edges = modrinth_edges(release, lambda ref: projects.get(ref, ref))
                selected[file.slug] = {**entry, **edges}
        except (KeyError, TypeError, AttributeError) as exc:
            raise ValueError(f"{file.title} 的 Modrinth 版本信息不完整，请稍后重试。") from exc
    problems = errors(analyze(selected, selected))
    if problems:
        # Older snapshots may predate manifest collection. Reconcile conflicting
        # API pins against the real file before refusing an otherwise valid pair.
        missing = {
            row[side]
            for row in problems
            for side in ("source", "target")
            if row[side] in selected and not selected[row[side]].get("fabric")
        }
        if missing:
            provider = ModrinthProvider()
            for key in sorted(missing)[:8]:
                selected[key] = provider.enrich(selected[key])
            problems = errors(analyze(selected, selected))
    if problems:
        raise ValueError("依赖不兼容，" + problems[0]["message"])
