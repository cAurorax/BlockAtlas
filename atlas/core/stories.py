"""User-story catalog published as a read-only API.

The single source of truth is ``docs/user-stories/stories.json`` — the same file
``python -m tests.integration.quality.verify_stories`` executes as acceptance checks.  Keeping
one file means the document, the API and the automated report can never drift
apart.
"""
from __future__ import annotations

import json
from pathlib import Path

from fastapi import Depends, HTTPException, Query

from .paths import PROJECT_ROOT

CATALOG = PROJECT_ROOT / "docs" / "user-stories" / "stories.json"


def load(path: Path = CATALOG) -> dict:
    """Read and lightly validate the catalog; a broken file must not break the app."""
    try:
        data = json.loads(path.read_text("utf-8"))
    except (OSError, ValueError) as exc:  # pragma: no cover - defensive
        raise HTTPException(500, f"用户故事清单无法解析：{exc}") from exc
    stories = data.get("stories") or []
    seen: set[str] = set()
    for story in stories:
        sid = str(story.get("id") or "")
        if not sid or sid in seen:
            raise HTTPException(500, f"用户故事编号缺失或重复：{sid or '(空)'}")
        seen.add(sid)
    return data


def summarize(story: dict) -> dict:
    return {
        "id": story.get("id"),
        "title": story.get("title"),
        "role": story.get("role"),
        "goal": story.get("goal"),
        "value": story.get("value"),
        "module": story.get("module"),
        "priority": story.get("priority"),
        "iteration": story.get("iteration"),
        "acceptance_count": len(story.get("acceptance") or []),
        "without_acceptance": not story.get("acceptance"),
    }


def install(app, db, current):
    def catalog() -> dict:
        return load()

    @app.get("/api/stories")
    def list_stories(
        module: str = Query(default="", max_length=40),
        priority: str = Query(default="", max_length=8),
        role: str = Query(default="", max_length=60),
        keyword: str = Query(default="", max_length=60),
        include_acceptance: bool = False,
        u=Depends(current),
    ):
        data = catalog()
        stories = list(data.get("stories") or [])
        if module:
            stories = [s for s in stories if s.get("module") == module]
        if priority:
            stories = [s for s in stories if s.get("priority") == priority]
        if role:
            stories = [s for s in stories if role in str(s.get("role") or "")]
        if keyword:
            stories = [
                s for s in stories
                if keyword in f"{s.get('id')} {s.get('title')} {s.get('goal')} {s.get('value')}"
            ]

        modules = []
        counts: dict[str, int] = {}
        for story in data.get("stories") or []:
            counts[story.get("module")] = counts.get(story.get("module"), 0) + 1
        for entry in data.get("modules") or []:
            modules.append({**entry, "count": counts.get(entry["key"], 0)})

        items = []
        for story in stories:
            if include_acceptance:
                items.append(story)
            else:
                items.append(summarize(story))

        return {
            "project": data.get("project"),
            "version": data.get("version"),
            "updated": data.get("updated"),
            "total": len(stories),
            "acceptance_total": sum(len(s.get("acceptance") or []) for s in stories),
            "modules": modules,
            "stories": items,
        }

    @app.get("/api/stories/{story_id}")
    def one_story(story_id: str, u=Depends(current)):
        for story in catalog().get("stories") or []:
            if str(story.get("id")).upper() == story_id.upper():
                return {**story, "acceptance_count": len(story.get("acceptance") or [])}
        raise HTTPException(404, "用户故事不存在")
