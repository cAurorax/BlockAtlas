"""Exercise real routes and dependency resolution against deterministic Modrinth responses."""
import json
import os
import tempfile

from fastapi.testclient import TestClient


def version(key, *requirements, version_type="release"):
    return {
        "id": key, "version_number": key, "version_type": version_type,
        "dependencies": [{"project_id": slug, "version_id": vid, "dependency_type": "required"}
                         for slug, vid in requirements],
        "files": [{"filename": key + ".jar", "url": "https://cdn.modrinth.com/" + key + ".jar",
                   "size": 1, "hashes": {"sha1": "1" * 40, "sha512": "2" * 128}}],
    }


versions = {
    "iris": [{**version("s5eFLITc", ("sodium", "ryOMVRuG")), "version_number": "1.7.6+1.20.1"},
             {**version("Bi9nvICq", ("sodium", None)), "version_number": "1.7.5+1.20.1"}],
    "sodium": [{**version("OihdIimA"), "version_number": "mc1.20.1-0.5.13-fabric"},
               {**version("stale"), "version_number": "mc1.20.1-0.4.9-fabric"}],
    "base": [version("b2"), version("b1")],
    "addon": [version("a2", ("base", "b2"))],
    "recipes": [version("r2", ("config", None)), version("r1")],
    "config": [version("beta", version_type="beta")],
}


def remote(path):
    slug = path.split("/")[1]
    if "/version?" in path:
        return versions[slug]
    return {"slug": slug, "id": slug, "title": slug, "project_type": "mod",
            "client_side": "required", "categories": ["optimization"]}


def post(client, route, status=200, **data):
    response = client.post("/api/" + route, json=data)
    assert response.status_code == status, response.text
    return response.json()


with tempfile.TemporaryDirectory() as directory:
    os.environ["ATLAS_DATA"] = os.environ["ATLAS_MVP_ROOT"] = directory
    from scripts.seed import app, seed

    seed()
    app.state.catalog_service.provider._remote = remote
    manifests = {
        "s5eFLITc": {"id":"iris","version":"1.7.6","depends":{"sodium":["0.5.x"]}},
        "Bi9nvICq": {"id":"iris","version":"1.7.5","depends":{"sodium":["0.5.10","0.5.11"]}},
        "OihdIimA": {"id":"sodium","version":"0.5.13","breaks":{"iris":"<1.7.6"}},
        "stale": {"id":"sodium","version":"0.4.9"},
    }
    from atlas.resources import providers
    providers.probe = lambda entry,cache: manifests.get(entry.get("id"))
    alice, bob = TestClient(app), TestClient(app)
    post(alice, "auth/login", username="alice", password="Alice123!")
    post(bob, "auth/login", username="bob", password="Bob12345!")
    quick = "library/quick-add"
    action = "pack/action"
    old_base = "https://modrinth.com/mod/base/version/b1"

    def cached():
        return {row["slug"]: row["id"] for row in alice.get("/api/library").json()}

    # Both a pre-existing compatible Sodium and a stale pin must support adding Iris.
    stale = "https://modrinth.com/mod/sodium/version/stale"
    post(alice, quick, slug=stale)
    assert cached()["sodium"] == "stale"
    post(alice, action, op="lock", value="sodium")
    assert "锁定" in post(alice, quick, 422, slug="iris")["detail"]
    assert cached()["sodium"] == "stale" and "iris" not in cached()
    post(alice, action, op="unlock", value="sodium")
    preview = post(alice,quick,slug="iris",preview_changes=True)
    assert "token" in preview and cached()["sodium"]=="stale"
    apply = "pack/dependencies/apply"
    post(bob,apply,409,token=preview["token"])
    post(alice, action, op="lock", value="sodium")
    post(alice,apply,409,token=preview["token"])
    post(alice, action, op="unlock", value="sodium")
    preview = post(alice,quick,slug="iris",preview_changes=True)
    iris = post(alice,apply,token=preview["token"])["pins"]["iris"]
    post(alice,apply,409,token=preview["token"])
    assert iris["categories"] == ["optimization"]
    assert iris["required_versions"]["sodium"] == "ryOMVRuG" and cached()["sodium"] == "OihdIimA"
    assert post(alice, action, op="undo")["pins"]["sodium"]["id"] == "stale"
    assert post(alice, quick, slug="iris")["pins"]["sodium"]["id"] == "OihdIimA"
    assert "iris" in post(bob, quick, slug="iris")["mods"]
    assert post(alice, "library/import", link="recipes")["id"] == "r1"
    post(alice, "library/import", 422, link="https://modrinth.com/mod/recipes/version/r2")
    assert cached()["recipes"] == "r1" and "config" not in cached()

    for i, name in enumerate(("../bad.jar", r"..\bad.jar", "[Fabric] bad.exe")):
        slug = f"invalid-{i}"
        versions[slug] = [version(slug)]
        versions[slug][0]["files"][0]["filename"] = name
        post(alice, quick, 422, slug=slug)
    versions["base"][1]["files"][0]["filename"] = "[Fabric] Base (1.20.1).jar"
    first = post(alice, quick, slug=old_base)
    assert first["pins"]["base"]["id"] == "b1"
    assert first["pins"]["base"]["file"]["path"] == "mods/[Fabric] Base (1.20.1).jar"
    preset = post(alice, "pack/presets", name="旧版")
    published = post(alice, "posts", 201, content="发布旧版", attach_pack=True)
    post(bob, action, op="add", value="base")
    post(bob, action, op="lock", value="base")
    assert "锁定" in post(bob, quick, 422, slug="addon")["detail"]
    assert cached()["base"] == "b1" and "addon" not in cached()

    second = post(alice, quick, slug="addon")
    assert second["pins"]["base"]["id"] == cached()["base"] == "b2"
    assert bob.get("/api/pack").json()["pins"]["base"]["id"] == "b1"
    assert "addon" in post(alice, quick, 422, slug=old_base)["detail"]
    assert cached()["base"] == "b2"
    assert post(alice, action, op="undo")["pins"]["base"]["id"] == "b1"
    assert post(alice, action, op="add", value="addon")["pins"]["base"]["id"] == "b2"
    assert post(alice, "pack/presets/{}/load".format(preset["id"]))["pins"]["base"]["id"] == "b1"
    with app.state.db.connect() as c:
        pins = c.execute("SELECT pins FROM pack_versions WHERE pid=?", (published["id"],)).fetchone()[0]
        assert json.loads(pins)["base"]["id"] == "b1"

    # Restore a real legacy pair. Modrinth only specifies the Sodium project on Iris 1.7.5.
    from atlas.packs.service import load_draft, save_draft

    old_iris = "https://modrinth.com/mod/iris/version/Bi9nvICq"
    assert "0.5.11" in post(bob, quick, 422, slug=old_iris)["detail"]
    with app.state.db.connect() as c:
        state = load_draft(c, 3)
        stale_iris = {"slug": "iris", "title": "Iris", "version": "1.7.5+1.20.1",
                      "id": "Bi9nvICq", "required": ["sodium"], "source": old_iris, "fabric": manifests["Bi9nvICq"]}
        state.update(mods=["iris", "sodium"], locks=["iris"], pins={"iris": stale_iris})
        save_draft(c, 3, state)
    assert bob.get("/api/conflicts").json()["validation"]["status"] == "blocked"
    assert "锁定" in post(bob, quick, 422, slug="iris")["detail"]
    assert "0.5.13" in post(bob, "pack/export", 422)["detail"]
    post(bob, action, op="unlock", value="iris")
    assert bob.get("/api/pack/radar").json()["stats"]["conflict_pairs"] == 1
    assert post(bob, quick, slug="iris")["pins"]["iris"]["id"] == "s5eFLITc"
    assert bob.get("/api/conflicts").json()["validation"]["status"] == "ok"
    assert bob.get("/api/pack/radar").json()["stats"]["conflict_pairs"] == 0
    assert post(bob, action, op="undo")["pins"]["iris"]["id"] == "Bi9nvICq"
    print("PASS Iris, stable fallback, cache refresh, locks, reverse constraints, undo, presets and published versions.")
