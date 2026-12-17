"""Shaderpack selections and Iris resolution. Directory sync lives in launch.mods_sync."""
from __future__ import annotations

from copy import deepcopy

from fastapi import Depends, HTTPException
from pydantic import BaseModel, Field

from .catalog import allmods
from .rules import prepare_selection
from .service import begin_edit, history_with, packed_draft, save_draft


def find_iris(catalog: dict) -> str | None:
    for slug, item in catalog.items():
        if slug.lower() == "iris" or "YL57xq9U" in (item.get("project_id"), item.get("id")):
            return slug
    return None


class ShaderSelection(BaseModel):
    preview_changes: bool = False
    slugs: list[str] = Field(default_factory=list, max_length=40)
    project_id: str | None = Field(default=None, max_length=64)
    expected_slugs: list[str] | None = Field(default=None, max_length=40)


def _complete_iris_dependencies(state: dict, catalog: dict) -> list[str]:
    """Add Iris and its required mods without changing existing pins or locks."""
    mods = list(state.get("mods") or [])
    effective = {**catalog, **(state.get("pins") or {})}
    iris = find_iris(effective)
    if not iris:
        return []
    if iris not in mods:
        mods.append(iris)
    prepare_selection(mods, effective)
    additions = [s for s in mods if s not in state.get("mods", ())]
    if set(additions).intersection(state.get("locks",())):
        raise HTTPException(409, "所需组件已锁定但不在草稿中")
    state["mods"] = mods
    pins = dict(state.get("pins") or {})
    for slug in additions:
        pins[slug] = catalog.get(slug) or pins[slug]
    state["pins"] = pins
    return additions


def edit_selection(state, edits, library):
    """Stage a chat turn without persisting partial edits or touching installed files."""
    from atlas.resources.shaders import match_shader, resolve_shader_name

    selected = list(state.get("shaders") or [])
    pins = dict(state.get("shader_pins") or {})
    changes = []
    for op, term in edits:
        current = {key: pins.get(key, {}) for key in selected}
        key = match_shader(term, current)
        if op == "remove_shader":
            if not key:
                raise HTTPException(422, "草稿中没有精确匹配的光影包，请指定完整名称或项目 ID")
            removed = pins.pop(key, {})
            selected.remove(key)
            changes.append("移除光影包 " + (removed.get("title") or key))
        elif not key:
            if len(selected) >= 40:
                raise HTTPException(422, "草稿最多支持 40 个光影包")
            key = match_shader(term, library)
            if key:
                item = library[key]
                if (item.get("game_versions") and "1.20.1" not in item["game_versions"]) or (
                    item.get("loaders") and "iris" not in item["loaders"]
                ):
                    raise HTTPException(422, "本地光影版本不适配 Minecraft 1.20.1 和 Iris")
            else:
                key, item = resolve_shader_name(term)
            if key not in selected:
                selected.append(key)
                pins[key] = item
                changes.append("加入光影包 " + (item.get("title") or key))
    state.update(shaders=selected, shader_pins=pins)
    return changes


def prepare_iris(s, mod_catalog, service, c):
    """Use the same release resolver for shader picks and direct Iris additions."""
    from atlas.resources.providers import resolve_selection

    mod_catalog.update(s.get("pins") or {})
    selected = {k: mod_catalog[k] for k in s["mods"] if k in mod_catalog}
    iris = find_iris(selected)
    newly = []
    if s.get("shaders"):
        if not iris or iris not in s.get("locks", []):
            if not service:
                raise HTTPException(422, "无法解析 Iris 前置，请稍后重试。")
            target, newly = resolve_selection(service.provider, "iris", mod_catalog, s)
            iris = target["slug"]
            mod_catalog.update({entry["slug"]: entry for entry in newly})
            s["pins"] = {**s.get("pins", {}), **{entry["slug"]: entry for entry in newly}}
        _complete_iris_dependencies(s, mod_catalog)
    return iris, newly, ""


def install(app, db, current, draft, shader_catalog):
    @app.get("/api/pack/shaders")
    def get_selection(u=Depends(current)):
        with db.connect() as c:
            s = draft(c, u)
            catalog = allmods(c)
            iris = find_iris(catalog)
            return {"shaders": list(s.get("shaders") or []),
                    "iris": {"available": iris is not None, "mod_slug": iris,
                             "installed": iris in (s.get("mods") or []) if iris else False}}

    @app.post("/api/pack/shaders")
    def set_selection(body: ShaderSelection, u=Depends(current)):
        resolved = None
        if body.project_id:
            from atlas.resources.shaders import resolve_shader
            resolved = resolve_shader(body.project_id)
        with db.connect() as c:
            original = draft(c, u)
            current_slugs = original.get("shaders") or []
            if body.expected_slugs is not None and body.expected_slugs != current_slugs:
                raise HTTPException(409, "光影清单已更新，请刷新后重试")
            # Project-only requests append after resolving, against the latest draft.
            # An explicit slugs list still selects the exact base set, even if empty.
            append_only = resolved is not None and "slugs" not in body.model_fields_set
            slugs = list(dict.fromkeys(current_slugs if append_only else body.slugs))
            if resolved and resolved[0] not in slugs:
                if len(slugs) >= 40:
                    raise HTTPException(422, "草稿最多支持 40 个光影包")
                slugs.append(resolved[0])
            catalog = {**shader_catalog(c, u["id"]), **(original.get("shader_pins") or {})}
            if resolved:
                catalog[resolved[0]] = resolved[1]
            missing = [slug for slug in slugs if slug not in catalog]
            if missing:
                raise HTTPException(422, f"光影库中找不到：{', '.join(missing[:3])}")
            s = deepcopy(original)
            s["shaders"] = slugs
            pins = dict(s.get("shader_pins") or {})
            pins.update({slug: catalog[slug] for slug in slugs})
            s["shader_pins"] = {slug: pins[slug] for slug in slugs}
            mod_catalog = allmods(c)
            previous = {**mod_catalog, **original.get("pins", {})}
            iris, newly, iris_error = prepare_iris(s, mod_catalog, getattr(app.state, "catalog_service", None), c)
            replaced = {item["slug"]: previous[item["slug"]] for item in newly
                        if item["slug"] in original["mods"] and previous[item["slug"]].get("id") != item["id"]}
            if replaced or s.get("mods") != original.get("mods") or s.get("shaders") != original.get("shaders"):
                changes = []
                for action, keys in (("加入", [k for k in slugs if k not in current_slugs]),
                                     ("移除", [k for k in current_slugs if k not in slugs])):
                    if keys:
                        titles = [catalog.get(k, {}).get("title") or catalog.get(k, {}).get("name") or k for k in keys]
                        changes.append(action + "光影包 " + "、".join(titles))
                if changes:
                    s["last"] = "；".join(changes)
                snapshot = packed_draft(original)
                if replaced:
                    snapshot["pins"] = {**snapshot.get("pins", {}), **replaced}
                s["history"] = history_with(s, snapshot)
            if replaced and body.preview_changes:
                labels = [f"{entry['title']} · {replaced[entry['slug']]['version']} → {entry['version']}"
                          for entry in newly if entry['slug'] in replaced]
                offer = app.state.dependency_previews.offer(u["id"],original,s,newly,labels)
                return {**offer, "added":"光影前置", "auto_deps":[k for k in s["mods"] if k not in original["mods"]]}
            begin_edit(c, u["id"], original)
            if newly:
                app.state.catalog_service.save_entries(c, newly)
            save_draft(c, u["id"], s)
            return {"shaders": slugs, "mods": s.get("mods") or [],
                    "iris": {"available": iris is not None, "mod_slug": iris,
                             "installed": iris in (s.get("mods") or []) if iris else False,
                             "error": iris_error}}
