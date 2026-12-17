"""Exercise local projects, branch isolation, merges and releases using the public routes."""
import json
import os
import tempfile

from fastapi.testclient import TestClient

ROOT = "/api/pack/projects"
BASE = {"sodium"}


def check(response, status=200):
    assert response.status_code == status, (response.request.url, response.status_code, response.text[:350])
    return response.json()


def read(client):
    return check(client.get(ROOT))


def change(client, action, status=200, **args):
    if action != "fork" and "revision" not in args:
        args["revision"] = read(client)["revision"]
    return check(client.post(ROOT + "/" + action, json=args), status)


def draft(client):
    return check(client.get("/api/pack"))


def edit(client, op, value=""):
    return check(client.post("/api/pack/action", json={"op": op, "value": value}))


def version_path(post):
    return f"/api/posts/{post['id']}/packs/{post['pack']['id']}"


def create_release(client, commit, title, status=201):
    payload = {"title": title, "content": "测试指定版本", "pack_commit_id": commit}
    return check(client.post("/api/posts", json=payload), status)


def legacy_preset(db, alice, bob):
    # Simulate an older preset: ordinary Mods have no pins, and a local shader has
    # a private disk path. Resolve missing pins, preserving the supplied Iris pin.
    preset = check(alice.post("/api/pack/presets", json={"name": "旧光影方案"}))["id"]
    old = {"mods": ["fabric-api", "sodium", "iris"], "shaders": ["sky-1"], "locks": ["sodium"],
           "pins": {"iris": {"id": "iris1", "title": "Iris", "version": "1", "required": ["sodium"]}},
           "shader_pins": {"sky-1": {"title": "Sky", "version": "1", "local_path": "C:/private/sky.zip"}}}
    with db.connect() as c:
        c.execute("UPDATE pack_presets SET data=? WHERE id=?", (json.dumps(old), preset))
    project = change(alice, "create", name="旧光影", preset_id=preset)
    assert set(draft(alice)["pins"]) == BASE | {"iris"} and "private/sky" not in str(draft(alice))
    release = create_release(alice, project["branch"]["head"], "光影测试")
    assert check(bob.get(version_path(release)))["shaders"][0]["title"] == "Sky"
    change(alice, "rename", version_name="光影正式版")
    payload = {"title": "光影测试", "content": "改名发布", "pack_commit_id": project["branch"]["head"]}
    updated = check(alice.put(f"/api/posts/{release['id']}", json=payload))
    assert updated["pack"]["revision"] == 2 and updated["pack"]["version_name"] == "光影正式版"
    assert check(bob.get(version_path(release)))["version_name"] == ""
    assert change(alice, "rename", version_name="  ")["commits"][0]["version_name"] == ""
    assert check(bob.get(version_path(updated)))["version_name"] == "光影正式版"
    change(bob, "fork", name="保留光影", post_id=release["id"], version_id=release["pack"]["id"])
    copy = draft(bob)
    assert copy["locks"] == ["sodium"] and copy["shaders"] == ["sky-1"] and "private/sky" not in str(copy)

    # Both sides work separately. The combined set contains a declared conflict.
    main = project["branch"]["id"]
    feature = change(alice, "branch", name="地图", commit_id=project["branch"]["head"])["branch"]["id"]
    edit(alice, "add", "journeymap")
    change(alice, "commit", message="地图")
    change(alice, "switch", project_id=project["project"]["id"], branch_id=main)
    edit(alice, "add", "xaeros-minimap")
    before = change(alice, "commit", message="小地图")
    assert change(alice, "merge", branch_id=feature)["errors"]
    change(alice, "merge", 422, branch_id=feature, apply=True)
    assert read(alice) == before


def branches(alice):
    # Start from an existing saved preset while the separate draft has newer edits.
    preset = check(alice.post("/api/pack/presets", json={"name": "旧方案"}))["id"]
    edit(alice, "add", "fallingtree")
    standalone = draft(alice)
    project = change(alice, "create", name="私人项目", preset_id=preset, version_name=" Alpha ")
    assert project["commits"][0]["version_name"] == "Alpha"
    change(alice, "rename", 422, version_name="x"*25)
    change(alice, "rename", 422, version_name="a\nb")
    renamed = change(alice, "rename", version_name="初版")
    assert renamed["revision"] != project["revision"] and not renamed["dirty"]
    change(alice, "rename", 409, revision=project["revision"], version_name="过期")
    assert read(alice)["commits"][0]["version_name"] == "初版"
    pid, main = project["project"]["id"], project["branch"]["id"]
    first = project["branch"]["head"]
    assert not project["dirty"] and project["commits"][0]["parents"] == []
    assert set(draft(alice)["mods"]) == BASE
    change(alice, "create", 422, name="私人项目")
    change(alice, "commit", 422, message="没有变化")

    # Creating a branch from a committed point must park uncommitted edits.
    edit(alice, "add", "jei")
    change(alice, "commit", 409, revision=project["revision"], message="过期提交")
    branch = change(alice, "branch", name="实验分支", commit_id=first)
    feature = branch["branch"]["id"]
    assert not branch["dirty"] and branch["branch"]["head"] == first
    assert set(draft(alice)["mods"]) == BASE
    assert next(b for b in branch["branches"] if b["id"] == main)["dirty"]
    change(alice, "branch", 422, name="实验分支", commit_id=first)
    edit(alice, "add", "appleskin")
    radar = check(alice.get("/api/pack/radar"))
    check(alice.put("/api/pack/tags", json={"revision": radar["revision"], "pack_tags": ["生存"]}))
    check(alice.post("/api/pack/threads", json={"op": "rename", "active": "main", "title": "私人对话"}))
    change(alice, "switch", project_id=0)
    recovered = draft(alice)
    assert recovered["mods"] == standalone["mods"] and recovered["history"] == standalone["history"]
    assert recovered["thread_title"] == "私人对话"
    assert set(edit(alice, "undo")["mods"]) == BASE
    resumed = change(alice, "switch", project_id=pid)
    assert resumed["branch"]["id"] == feature and resumed["dirty"]
    assert draft(alice)["pack_tags"] == ["生存"] and set(draft(alice)["mods"]) == BASE | {"appleskin"}
    change(alice, "switch", project_id=pid, branch_id=main)
    assert set(draft(alice)["mods"]) == BASE | {"jei"}
    change(alice, "merge", 409, branch_id=feature)
    target = change(alice, "commit", message="仅供内部查看", version_name="Beta")
    assert target["commits"][0]["version_name"] == "Beta"
    change(alice, "switch", project_id=pid, branch_id=feature)
    source = change(alice, "commit", message="加入饱食度")
    change(alice, "switch", project_id=pid, branch_id=main)
    return pid, main, preset, first, feature, target, source


def merge_and_restore(alice, pid, main, first, feature, target, source):
    # Only the source moved. An old preview may not confirm a newer source head.
    change(alice, "merge", 409, branch_id=feature, revision=target["revision"], apply=True)
    preview = change(alice, "merge", branch_id=feature)
    assert not preview["conflicts"] and not preview["errors"] and preview["base"] == first
    assert {item["key"] for item in preview["changes"]} == {"appleskin", "生存"}
    assert "appleskin" not in draft(alice)["mods"]
    result = change(alice, "merge", branch_id=feature, apply=True)
    merged = result["branch"]["head"]
    assert not result["dirty"] and result["commits"][0]["parents"] == [
        target["branch"]["head"], source["branch"]["head"]]
    assert set(draft(alice)["mods"]) == BASE | {"jei", "appleskin"}
    change(alice, "merge", 422, branch_id=feature, apply=True)
    changes = change(alice, "diff", before=first, after=merged)["changes"]
    assert {item["key"] for item in changes} == {"jei", "appleskin", "生存"}

    # Removing on one side and locking on the other requires an explicit choice.
    other = change(alice, "branch", name="移除苹果", commit_id=merged)["branch"]["id"]
    edit(alice, "remove", "appleskin")
    removal = change(alice, "commit", message="移除苹果")
    change(alice, "switch", project_id=pid, branch_id=main)
    edit(alice, "lock", "appleskin")
    locked = change(alice, "commit", message="锁定苹果")
    conflict, = change(alice, "merge", branch_id=other)["conflicts"]
    assert conflict["key"] == "mod:appleskin"
    change(alice, "merge", 422, branch_id=other, apply=True)
    change(alice, "merge", 422, branch_id=other, apply=True, choices={conflict["key"]: "theirs"})
    assert read(alice) == locked
    kept = change(alice, "merge", branch_id=other, apply=True, choices={conflict["key"]: "ours"})
    assert kept["commits"][0]["parents"] == [locked["branch"]["head"], removal["branch"]["head"]]
    assert draft(alice)["locks"] == ["appleskin"]

    # Restore changes only the worktree. Undo or commit it without rewriting history.
    last = kept["branch"]["head"]
    restored = change(alice, "restore", commit_id=first)
    assert restored["dirty"] and restored["branch"]["head"] == last and set(draft(alice)["mods"]) == BASE
    assert edit(alice, "undo")["locks"] == ["appleskin"] and not read(alice)["dirty"]
    change(alice, "restore", commit_id=first)
    final = change(alice, "commit", message="还原基础包")
    assert final["commits"][0]["parents"] == [last] and not final["dirty"]
    assert final["commits"][1:] == kept["commits"]
    return merged, last


def releases(alice, bob, pid, main, preset, first, merged, last):
    # Publish a specific old commit while both the branch head and pending edits differ.
    edit(alice, "add", "fallingtree")
    before = draft(alice)
    v1 = create_release(alice, first, "基础版")
    assert v1["pack"]["version_name"] == "初版"
    assert check(bob.get(version_path(v1)))["version_name"] == "初版"
    assert {m["slug"] for m in check(bob.get(version_path(v1)))["mods"]} == BASE
    post_url = f"/api/posts/{v1['id']}"
    payload = {"title": "生存版", "content": "两个实用模组", "pack_commit_id": merged}
    v2 = check(alice.put(post_url, json=payload))
    assert v2["pack"]["revision"] == 2
    assert check(alice.put(post_url, json=payload))["pack"]["id"] == v2["pack"]["id"]
    details = check(bob.get(version_path(v2)))
    assert {m["slug"] for m in details["mods"]} == BASE | {"jei", "appleskin"}
    assert details["pack_tags"] == ["生存"] and not details["locks"]
    later = create_release(alice, last, "锁定版")
    assert draft(alice) == before
    assert check(bob.get(version_path(later)))["locks"] == ["appleskin"]
    tree = check(bob.get(version_path(later) + "/tree"))
    chain = {node["id"]: node["parent_vid"] for node in tree["nodes"]}
    assert chain[later["pack"]["id"]] == v2["pack"]["id"] and chain[v2["pack"]["id"]] == v1["pack"]["id"]
    for internal in ("私人项目", "私人对话", "实验分支", "仅供内部查看", "pack_commit_id"):
        assert internal not in str([v1, v2, details, tree])
    assert next(c for c in read(alice)["commits"] if c["id"] == merged)["releases"][0]["pid"] == v2["id"]

    # Public releases do not grant access to the private branch graph, IDs or presets.
    mine = change(bob, "create", name="独立试验", from_draft=False)
    assert not draft(bob)["mods"] and len(mine["projects"]) == 1
    own_head = mine["branch"]["head"]
    change(bob, "switch", 404, project_id=pid)
    change(bob, "switch", 404, project_id=mine["project"]["id"], branch_id=main)
    change(bob, "create", 404, name="其他方案", preset_id=preset)
    change(bob, "branch", 404, name="其他版本", commit_id=first)
    change(bob, "restore", 404, commit_id=first)
    change(bob, "diff", 404, before=own_head, after=first)
    change(bob, "merge", 404, branch_id=main, apply=True)
    create_release(bob, merged, "越权发布", 404)
    create_release(bob, own_head, "空版本", 422)
    check(bob.put(post_url, json=payload), 403)
    change(bob, "fork", 404, name="错误来源", post_id=v1["id"], version_id=later["pack"]["id"])
    assert read(bob) == mine

    # Fork a readable snapshot without inheriting its author's private history.
    edit(bob, "add", "appleskin")
    fork_args = {"post_id": v2["id"], "version_id": v2["pack"]["id"]}
    fork = change(bob, "fork", name="自用版", **fork_args)
    cloned = read(bob)
    assert cloned["project"]["id"] == fork["id"] and len(cloned["commits"]) == 1
    assert not cloned["commits"][0]["parents"] and not cloned["commits"][0]["releases"]
    assert draft(bob)["pack_tags"] == ["生存"] and draft(bob)["origin"]["version_id"] == v2["pack"]["id"]
    edit(bob, "add", "fallingtree")
    new = change(bob, "commit", message="增加砍树")
    child = create_release(bob, new["branch"]["head"], "改进版")
    child_tree = check(bob.get(version_path(child) + "/tree"))
    assert next(n for n in child_tree["nodes"] if n["id"] == child["pack"]["id"])["parent_vid"] == v2["pack"]["id"]
    assert check(bob.get(version_path(v2))) == details
    check(alice.put(post_url, json={**payload, "visibility": "private"}))
    change(bob, "fork", 404, name="隐私版", **fork_args)
    detached = check(bob.get(version_path(child) + "/tree"))
    assert detached["root_id"] == child["pack"]["id"] and len(detached["nodes"]) == 1
    check(alice.delete(post_url))
    assert "fallingtree" in draft(bob)["mods"]
    change(bob, "switch", project_id=mine["project"]["id"])
    assert read(bob)["dirty"] and "appleskin" in draft(bob)["mods"]


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as temp:
        os.environ["ATLAS_DATA"] = os.environ["ATLAS_MVP_ROOT"] = temp
        from scripts.seed import app, seed

        seed()
        alice, bob = TestClient(app), TestClient(app)
        check(alice.get(ROOT), 401)
        check(alice.post("/api/auth/login", json={"username": "alice", "password": "Alice123!"}))
        check(bob.post("/api/auth/login", json={"username": "bob", "password": "Bob12345!"}))
        pid, main, preset, first, feature, target, source = branches(alice)
        merged, last = merge_and_restore(alice, pid, main, first, feature, target, source)
        releases(alice, bob, pid, main, preset, first, merged, last)
        legacy_preset(app.state.db, alice, bob)
        print("PASS project branches, stashes, merge choices, restore/undo, releases, forks and account isolation.")
