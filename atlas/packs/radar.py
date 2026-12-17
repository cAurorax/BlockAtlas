"""Describe the mix of an active pack. User labels are independent of classification."""
from __future__ import annotations

import re
from typing import Annotated

from fastapi import Depends, HTTPException
from pydantic import BaseModel, Field, StringConstraints

from atlas.ai.tools import plans as assistant_plans
from atlas.launch import memory
from backend.core.policy import mask_words, sensitive_words

from . import shaderpacks
from .dependencies.engine import analyze
from .rules import missing_deps as _missing_deps
from .rules import symmetric_conflicts as _symmetric_conflicts
from .service import save_draft

# The order of the axes stays fixed across packs. Each Mod contributes one vote,
# split equally across its distinct gameplay categories, not one vote per tag.
AXES = {
    "冒险": {"adventure", "worldgen", "mobs", "equipment", "minigame"},
    "科技": {"technology", "transportation", "storage"},
    "魔法": {"magic"},
    "建造": {"decoration", "building"},
    "优化": {"optimization", "performance"},
    "辅助": {"utility", "management", "social", "economy", "food", "game-mechanics"},
}
HINTS = {
    "冒险": r"冒险|地牢|探索|群系|世界生成|\b(adventure|dungeons?|bosses|biomes?|worldgen|exploration)\b",
    "科技": r"科技|机械|自动化|工业|\b(tech|technology|automation|machines?|industrial|mekanism|techreborn)\b",
    "魔法": r"魔法|法术|巫术|\b(magic|spells?|wizardry|botania|thaumcraft)\b",
    "建造": r"建造|建筑|装饰|家具|\b(building|decoration|decorative|furniture|architectural)\b",
    "优化": r"优化|帧率|\b(optimization|optimizations|performance|fps|sodium|lithium|ferritecore|entityculling|immediatelyfast)\b",
    "辅助": r"辅助|地图|配方|光影|\b(utility|minimap|maps?|recipes?|hud|jei|emi|rei|fallingtree|journeymap|iris|appleskin)\b",
}


def classify(slug, entry):
    categories = {name.lower() for name in entry.get("categories") or []}
    if slug == "fabric-api":
        return []
    matches = [name for name, keys in AXES.items() if keys & categories]
    if matches or "library" in categories:
        return matches
    # Legacy pins may have been saved before categories were recorded.
    for field in (slug, entry.get("title"), entry.get("description")):
        text = (field or "").lower().replace("_", " ")
        if text == "create":
            return ["科技"]
        found = [name for name, pattern in HINTS.items() if re.search(pattern, text)]
        if found:
            return found
    return []


def profile(state, catalog, *, local=True):
    mods = state["mods"]
    items = {**catalog, **(state.get("pins") or {})}
    votes = dict.fromkeys(AXES, 0)
    names = {key: [] for key in AXES}
    excluded = []
    for slug in mods:
        entry = items.get(slug) or {}
        title = entry.get("title") or slug
        classes = classify(slug, entry)
        if not classes:
            excluded.append(title)
        for key in classes:
            votes[key] += 1 / len(classes)
            names[key].append(title)
    total = len(mods) - len(excluded)
    axes = [{"label": key, "percent": round(100 * votes[key] / max(total, 1), 1), "mods": names[key]}
            for key in AXES]
    ranked = sorted((key for key in AXES if votes[key]), key=votes.get, reverse=True)
    # A kitchen sink pack should have a varied catalog, not just one multi-tagged Mod.
    balanced = (total >= 3 and len(ranked) >= 3 and max(votes.values()) <= total * 0.4
                and votes[ranked[0]] - votes[ranked[1]] <= total * 0.1)
    suggested = ["水槽"] if balanced else [name for name in ranked if votes[name] >= total * 0.25]
    missing = _missing_deps(mods, items)
    if state.get("shaders") and shaderpacks.find_iris(items) not in mods and "iris" not in missing:
        missing.append("iris")
    return {
        "validation": analyze(items,mods),
        "axes": axes, "classified": total, "excluded": excluded, "mod_count": len(mods),
        "suggested": suggested, "pack_tags": state.get("pack_tags", []),
        "revision": assistant_plans.version(state),
        "stats": {
            "recommended_mb": memory.recommend_memory(len(mods), memory.machine_info() if local else {"total_mb": 0})["suggested_mb"],
            "missing_deps": len(missing), "missing": missing,
            "conflict_pairs": len(_symmetric_conflicts([k for k in mods if k != "fabric-api"], items)),
        },
    }


Tag = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=20)]


class TagUpdate(BaseModel):
    revision: str = Field(pattern=r"^[0-9a-f]{64}$")
    pack_tags: list[Tag] = Field(max_length=5)


def install(app, db, current, allmods, draft):
    @app.get("/api/pack/radar")
    def radar(user=Depends(current)):
        with db.connect() as con:
            return profile(draft(con, user), allmods(con), local=app.state.mode != "cloud")

    @app.put("/api/pack/tags")
    def set_tags(body: TagUpdate, user=Depends(current)):
        with db.connect() as con:
            con.execute("BEGIN IMMEDIATE")
            state = draft(con, user)
            if body.revision != assistant_plans.version(state):
                raise HTTPException(409, "草稿已经变化，请重新选择标签。")
            tags = []
            words = sensitive_words(con)
            for raw in body.pack_tags:
                tag = raw.lstrip("#").strip()
                if not tag or not tag.isprintable():
                    raise HTTPException(422, "请填写有效的整合包标签")
                tag = mask_words(tag, words)
                if tag not in tags:
                    tags.append(tag)
            state["pack_tags"] = tags
            save_draft(con, user["id"], state)
            return {"pack_tags": tags, "revision": assistant_plans.version(state)}
