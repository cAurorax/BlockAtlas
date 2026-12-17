"""Persistent release metadata. Caller owns the transaction, including draft changes."""

import json
from sqlite3 import Connection

from .foundation import bundled
from .service import preserve_releases


def allmods(c: Connection) -> dict[str, dict]:
    return {k: bundled(json.loads(v)) for k, v in c.execute("SELECT slug,data FROM resources")}


def freeze_references(c, changed):
    """Keep a selected release stable when the shared catalog is updated."""
    if c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='pack_draft_items'").fetchone():
        preserve_releases(c, changed)
    # Presets are immutable snapshots; imported partial snapshots can lack pins.
    if not c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='pack_presets'").fetchone():
        return
    for row_id, data in c.execute("SELECT id,data FROM pack_presets").fetchall():
        state = json.loads(data)
        pin = {
            k: changed[k] for k in state.get("mods", []) if k in changed and k not in state.get("pins", {})
        }
        if pin:
            state.setdefault("pins", {}).update(pin)
            c.execute("UPDATE pack_presets SET data=? WHERE id=?", (json.dumps(state), row_id))


def save_entries(c: Connection, entries: list[dict]) -> None:
    """Freeze the original release only when the final version differs."""
    if not entries:
        return
    if not c.in_transaction:
        c.execute("BEGIN IMMEDIATE")
    # Multiple roots may resolve the same dependency. Intermediate versions
    # never existed in the committed catalog and cannot be user selections.
    final = {item["slug"]: item for item in entries}
    changed = {}
    for slug, item in final.items():
        prior = c.execute("SELECT data FROM resources WHERE slug=?", (slug,)).fetchone()
        if prior:
            old = json.loads(prior[0])
            if old.get("id") != item.get("id"):
                changed[slug] = old
    if changed:
        freeze_references(c, changed)
    c.executemany(
        "INSERT INTO resources(slug,data) VALUES(?,?) "
        "ON CONFLICT(slug) DO UPDATE SET data=excluded.data WHERE data IS NOT excluded.data",
        ((slug, json.dumps(item)) for slug, item in final.items()),
    )
