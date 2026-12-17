"""Chat cards and draft operations. Callers authorize the conversation first."""

from fastapi import HTTPException

from atlas.packs import presets as pack_presets


class ChatShares:
    def __init__(self, state, all_mods, draft_of, merge_shared):
        self.state = state
        self.all_mods = all_mods
        self.draft_of = draft_of
        self.merge_shared = merge_shared

    def pack_diff(self, con, user, payload):
        """Compare a shared pack snapshot with my current draft."""
        from atlas.packs.conflicts import build as build_graph

        draft = self.draft_of(con, user)
        catalog = {**self.all_mods(con), **(draft.get("pins") or {})}
        mine_slugs = list(draft["mods"])
        mine = set(mine_slugs)
        theirs = [m for m in (payload.get("mods") or []) if m.get("slug")]
        theirs_by = {m["slug"]: m for m in theirs}

        def describe(slug, theirs_mod=None):
            src = theirs_mod or catalog.get(slug) or {}
            return {
                "slug": slug,
                "title": src.get("title") or catalog.get(slug, {}).get("title") or slug,
                "version": src.get("version") or "",
                "icon": src.get("icon") or "",
            }

        only_theirs = [
            {**describe(m["slug"], m), "in_library": m["slug"] in catalog}
            for m in theirs
            if m["slug"] not in mine
        ]
        only_mine = [describe(s) for s in mine_slugs if s not in theirs_by]
        version_diff = [
            {
                **describe(s),
                "theirs_version": theirs_by[s].get("version") or "",
                "mine_version": (catalog.get(s) or {}).get("version") or "",
            }
            for s in mine_slugs
            if s in theirs_by
            and theirs_by[s].get("version")
            and (catalog.get(s) or {}).get("version")
            and theirs_by[s]["version"] != catalog[s]["version"]
        ]
        different = {item["slug"] for item in version_diff}
        same = sorted((mine & theirs_by.keys()) - different)

        # Would filling every missing mod create a declared conflict?
        candidate = list(dict.fromkeys(mine_slugs + [m["slug"] for m in only_theirs]))
        risks = build_graph(catalog, candidate)["draft_conflicts"]
        return {
            "label": payload.get("label") or "分享包",
            "mine_count": len(mine_slugs),
            "theirs_count": len(theirs),
            "their_shaders": payload.get("shaders") or [],
            "my_shaders": [
                {"slug": key, "title": (draft.get("shader_pins") or {}).get(key, {}).get("title", key)}
                for key in draft.get("shaders") or []
            ],
            "only_theirs": only_theirs,
            "only_mine": only_mine,
            "version_diff": version_diff,
            "same": same,
            "risks": [
                {"a": e["a"], "b": e["b"], "a_title": e["a_title"], "b_title": e["b_title"]} for e in risks
            ],
        }

    def fill_pick(self, con, user, payload, slugs, label):
        """Merge only the picked mods from a shared pack (defaults to all)."""
        theirs = {m["slug"] for m in (payload.get("mods") or []) if m.get("slug")}
        picked = [s for s in dict.fromkeys(slugs or theirs) if s in theirs]
        if not picked:
            raise HTTPException(422, "没有可补齐的组件")
        return self.merge_shared(con, user, picked, label)

    def import_conflict(self, con, user, payload, fallback_label):
        """Import a conflict report safely, then report the re-checked graph."""
        from atlas.packs.conflicts import build as build_graph

        catalog = self.all_mods(con)
        slugs = list(dict.fromkeys(m["slug"] for m in (payload.get("mods") or []) if m.get("slug")))
        preferred_drop = {
            str(issue.get("drop"))
            for issue in (payload.get("issues") or [])
            if isinstance(issue, dict) and issue.get("drop")
        }
        report = build_graph(catalog, slugs)
        for edge in report["draft_conflicts"]:
            drop = (
                edge["b"]
                if edge["b"] in preferred_drop
                else edge["a"]
                if edge["a"] in preferred_drop
                else edge["b"]
            )
            if drop in slugs:
                slugs.remove(drop)
        merged = self.merge_shared(con, user, slugs, payload.get("label") or fallback_label)
        after = build_graph(catalog, self.draft_of(con, user)["mods"])
        merged["check"] = after["summary"]
        merged["detail"] = payload.get("detail") or ""
        return merged

    def snapshot(self, con, user, *, room=False):
        uid = user["id"]
        draft = self.draft_of(con, user)
        frozen = pack_presets.snapshot_data(draft, self.all_mods(con), self.state.shader_catalog(con, uid))
        preset = pack_presets.matching_preset(con, uid, draft, frozen)
        if preset:
            frozen["preset"] = preset

        def summary(entries):
            return [
                {
                    "slug": key,
                    "title": item.get("title") or item.get("name") or key,
                    "version": item.get("version") or "",
                    "icon": item.get("icon") or item.get("thumbnail_url") or "",
                }
                for key, item in entries.items()
            ]

        # Group members who are not friends must not see a private preset name/note.
        card = {
            "label": preset["name"] if preset and not room else "整合包分享",
            "mods": summary(frozen["pins"]),
            "shaders": summary(frozen["shader_pins"]),
            "pack_tags": frozen["pack_tags"],
            "locks": frozen["locks"],
        }
        if preset and not room:
            card["note"] = preset["note"]
        return card, frozen
