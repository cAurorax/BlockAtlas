"""Post attachment hooks and legacy marker compatibility."""

import json

from atlas.packs import projects as pack_projects
from atlas.packs.drafts import allmods, draft, fail
from atlas.resources import shaders

from . import postpacks


def link_save(c, p, b):
    # Current editors omit the retired annotations. Only a legacy client
    # that explicitly sends them should replace annotations on old posts.
    if {"mod_markers", "mod_slug", "effect_second"} & b.model_fields_set:
        save_legacy_markers(c, p, b)
    if b.pack_commit_id is not None:
        uid = c.execute("SELECT user_id FROM posts WHERE id=?", (p,)).fetchone()[0]
        pack_projects.publish(c, uid, p, b.pack_commit_id)
    elif b.attach_pack:
        uid = c.execute("SELECT user_id FROM posts WHERE id=?", (p,)).fetchone()[0]
        postpacks.publish(
            c,
            p,
            draft(c, {"id": uid}),
            allmods(c),
            shaders.catalog(c, uid),
        )


def save_legacy_markers(c, p, b):
    raw_markers = list(getattr(b, "mod_markers", None) or [])
    c.execute("DELETE FROM post_markers WHERE pid=?", (p,))
    if raw_markers:
        dedup = []
        seen = set()
        for idx, m in enumerate(raw_markers):
            if not c.execute(
                "SELECT 1 FROM resources WHERE slug=?", (m.mod_slug,)
            ).fetchone():
                fail("关联的资源不存在")
            key = (int(m.second), m.mod_slug)
            if key in seen:
                continue
            seen.add(key)
            box_val = getattr(m, "box", None)
            box_json = json.dumps(box_val) if box_val else ""
            dedup.append(
                (
                    int(m.second),
                    idx,
                    m.mod_slug,
                    (m.label or "").strip()[:40],
                    box_json,
                )
            )
        dedup.sort(key=lambda x: (x[0], x[1]))
        c.executemany(
            "INSERT INTO post_markers(pid,sec,slug,label,box) VALUES(?,?,?,?,?)",
            [
                (p, sec, slug, label, box_json)
                for sec, _, slug, label, box_json in dedup
            ],
        )
        c.execute(
            "INSERT OR REPLACE INTO links VALUES(?,?,?)",
            (p, dedup[0][2], dedup[0][0]),
        )
    elif b.mod_slug:
        if not c.execute(
            "SELECT 1 FROM resources WHERE slug=?", (b.mod_slug,)
        ).fetchone():
            fail("关联的资源不存在")
        c.execute(
            "INSERT OR REPLACE INTO links VALUES(?,?,?)",
            (p, b.mod_slug, b.effect_second),
        )
        c.execute(
            "INSERT INTO post_markers(pid,sec,slug,label,box) VALUES(?,?,?,'','')",
            (p, b.effect_second, b.mod_slug),
        )
    else:
        c.execute("INSERT OR REPLACE INTO links VALUES(?,?,?)", (p, "", 0))


def link_read_batch(c, ids, viewer_id=None):
    if not ids:
        return {}
    marks = ",".join("?" for _ in ids)
    grouped = {pid: [] for pid in ids}
    for pid, sec, slug, label, box in c.execute(
            f"SELECT pid,sec,slug,label,box FROM post_markers WHERE pid IN ({marks}) ORDER BY pid,sec,id", ids):
        grouped[pid].append((sec, slug, label, box))
    pending = set()
    for pid, slug, sec, report_id in c.execute(f"""
            SELECT p.id, l.slug, l.sec, r.id FROM posts p
            LEFT JOIN links l ON l.pid=p.id
            LEFT JOIN reports r ON r.pid=p.id AND r.comment_id IS NULL AND r.uid=? AND r.done=0
            WHERE p.id IN ({marks})""", (viewer_id, *ids)):
        if report_id is not None:
            pending.add(pid)
        if slug and not grouped[pid]:
            grouped[pid].append((int(sec or 0), slug, "", ""))
    slugs = {row[1] for markers in grouped.values() for row in markers}
    catalog = {}
    if slugs:
        # Legacy marker payloads can contain many slugs. Pass them in one JSON parameter.
        catalog = {k: json.loads(v) for k, v in c.execute(
            "SELECT slug,data FROM resources WHERE slug IN (SELECT value FROM json_each(?))",
            (json.dumps(list(slugs)),))}
    packs = postpacks.summaries(c, ids)
    return {pid: {**marker_payload(rows, catalog, packs.get(pid)), "my_report_pending": pid in pending}
            for pid, rows in grouped.items()}


def marker_payload(rows, cat, pack):
    markers = []
    for sec, slug, label, raw_box in rows:
        res = cat.get(slug) or {}
        title = res.get("title") or slug
        parsed_box = None
        if raw_box:
            try:
                cand = json.loads(raw_box)
                if isinstance(cand, list) and len(cand) == 4:
                    parsed_box = [float(v) for v in cand]
            except (ValueError, TypeError):
                parsed_box = None
        markers.append(
            {
                "second": int(sec),
                "mod_slug": slug,
                "label": label or title,
                "title": title,
                "description": res.get("description", ""),
                "icon": res.get("icon", ""),
                "version": res.get("version", ""),
                "required": res.get("required", []),
                "box": parsed_box,
            }
        )
    primary_slug = markers[0]["mod_slug"] if markers else ""
    primary_sec = markers[0]["second"] if markers else 0
    return {
        "mod_slug": primary_slug,
        "effect_second": primary_sec,
        "mod_markers": markers,
        "pack": pack,
    }
