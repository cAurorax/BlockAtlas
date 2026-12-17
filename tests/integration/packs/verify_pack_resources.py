"""Offline regression tests for catalog transactions and strict staging."""

import json
import sqlite3
import unittest

from fastapi import HTTPException

from atlas.packs import catalog as pack_catalog
from atlas.packs import rules as pack_rules
from atlas.packs import service as pack_service
from atlas.resources.providers import CatalogService


class PackResources(unittest.TestCase):
    def test_freeze_only_committed_versions(self):
        c = sqlite3.connect(":memory:")
        self.addCleanup(c.close)
        c.executescript("""
            CREATE TABLE resources(slug TEXT PRIMARY KEY, data TEXT NOT NULL);
            CREATE TABLE pack_presets(id INTEGER PRIMARY KEY, data TEXT NOT NULL);
        """)
        pack_service.initialize(c)
        service = CatalogService(None)
        old = {"slug": "lib", "id": "old"}
        middle = dict(old, id="middle")
        new = dict(old, id="new")
        service.save_entries(c, [old])
        for uid, pins in [(1, {}), (2, {"lib": new})]:
            state = {"mods": ["lib"], "pins": pins}
            pack_service.save_draft(c, uid, state)
            c.execute("INSERT INTO pack_presets VALUES(?,?)", (uid, json.dumps(state)))
        c.commit()

        def check(first):
            presets = c.execute("SELECT id,data FROM pack_presets ORDER BY id").fetchall()
            for (uid, data), expected in zip(presets, [first, {"lib": new}], strict=True):
                self.assertEqual(json.loads(data)["pins"], expected)
                self.assertEqual(pack_service.load_draft(c, uid)["pins"], expected)

        writes = c.total_changes
        service.save_entries(c, [middle, old])
        self.assertEqual(c.total_changes, writes)
        check({})
        service.save_entries(c, [dict(old, title="edited"), middle, new])
        check({"lib": old})
        self.assertEqual(service.list_cached(c), {"lib": new})
        c.rollback()
        check({})
        self.assertEqual(pack_catalog.allmods(c), {"lib": old})

    def test_strict_selection(self):
        root = {"title": "Root", "required": ["lib", "fabric-api"], "required_versions": {"lib": "v1"}}
        cat = {"root": root, "lib": {"id": "v1", "required": ["root"]}}
        mods = ["fabric-api", "root"]
        self.assertEqual(pack_rules.prepare_selection(mods, cat), ["lib"])
        self.assertEqual(mods, ["root", "lib"])
        cat["lib"]["id"] = "v2"
        with self.assertRaises(HTTPException) as failure:
            pack_rules.prepare_selection(["root"], cat)
        self.assertEqual(failure.exception.status_code, 422)
        cat["lib"].update(id="v1", conflicts=["root"])
        with self.assertRaises(HTTPException) as failure:
            pack_rules.prepare_selection(["root"], cat)
        self.assertEqual(failure.exception.status_code, 422)


if __name__ == "__main__":
    unittest.main()
