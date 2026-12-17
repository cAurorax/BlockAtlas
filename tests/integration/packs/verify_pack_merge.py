"""Offline regression suite for branch comparison, conflict choices and dependency checks."""
from copy import deepcopy
from itertools import product

from atlas.packs.merge import diff, merge, validate


def pack(mods=None, *, locks=(), shaders=(), tags=()):
    pins = {k: {"id": v, "title": k.upper(), "version": v} for k, v in (mods or {}).items()}
    shader_pins = {f"abc-{v}": {"project_id": "abc", "title": "BSL", "id": v, "version": v}
                   for v in shaders}
    return dict(mods=list(pins), pins=pins, locks=list(locks), pack_tags=list(tags),
                shaders=list(shader_pins), shader_pins=shader_pins)


def test_three_way():
    # Every combination of absent, unchanged, added, updated and removed.
    for versions in product((None, "1", "2", "3"), repeat=3):
        old, left, right = versions
        triple = [pack({"test": v}) if v else pack() for v in versions]
        plan = merge(*triple)
        assert not plan["errors"]
        if len(set(versions)) == 3:
            assert [c["key"] for c in plan["conflicts"]] == ["mod:test"]
            assert merge(*triple, {"mod:test": "bad"})["conflicts"]
            for i, choice in enumerate(("ours", "theirs"), 1):
                resolved = merge(*triple, {"mod:test": choice})
                assert not resolved["errors"] and not resolved["conflicts"]
                assert resolved["snapshot"] == triple[i]
        else:
            assert not plan["conflicts"]
            assert plan["snapshot"] == triple[2 if left == old else 1]

    base = pack({"iris": "1", "old": "1"}, shaders=["v1"], tags=["冒险", "魔法"])
    ours = pack({"iris": "1", "map": "1"}, shaders=["v2"], tags=["冒险", "科技"])
    theirs = pack({"iris": "1", "old": "1", "jei": "1"}, locks=["jei"], shaders=["v3"], tags=["建造", "魔法"])
    originals = deepcopy([base, ours, theirs])
    preview = merge(base, ours, theirs)
    assert [item["key"] for item in preview["conflicts"]] == ["shader:abc"]
    assert preview["snapshot"]["shaders"] == ["abc-v2"]
    result = merge(base, ours, theirs, {"shader:abc": "theirs"})
    assert not result["errors"] and not result["conflicts"]
    expected = pack({"iris": "1", "map": "1", "jei": "1"}, locks=["jei"], shaders=["v3"], tags=["科技", "建造"])
    assert result["snapshot"] == expected
    result["snapshot"]["pins"]["jei"]["version"] = "mutated"
    assert originals == [base, ours, theirs]
    locked = pack({"jei": "1"}, locks=["jei"])
    unlocked = pack({"jei": "1"})
    conflict, = merge(pack(), unlocked, locked)["conflicts"]
    assert "锁定状态" in conflict["title"]
    assert merge(unlocked, unlocked, locked)["snapshot"] == locked
    for incoming in (pack(), pack({"jei": "2"}), pack({"jei": "1"})):
        assert merge(locked, locked, incoming)["conflicts"]
        assert merge(locked, locked, incoming, {"mod:jei": "theirs"})["errors"]
        assert merge(locked, locked, incoming, {"mod:jei": "ours"}) == dict(
            snapshot=locked, errors=[], conflicts=[])
    ours, theirs = pack(tags=["A", "B", "C"]), pack(tags=["D", "E", "F"])
    assert merge(pack(), ours, theirs)["conflicts"][0]["key"] == "tags"
    assert merge(pack(), ours, theirs, {"tags": "theirs"})["snapshot"] == theirs


def test_diff():
    old = pack({"iris": "1", "map": "1"}, shaders=["v1"], tags=["冒险", "科技"])
    reordered = pack({"map": "1", "iris": "1"}, shaders=["v1"], tags=["科技", "冒险"])
    reordered["pins"]["map"]["title"] = "A new display name"
    reordered["pins"]["ignored"] = {"version": "42"}
    assert diff(old, reordered) == []
    after = pack({"iris": "1", "jei": "1"}, locks=["iris"], shaders=["v2"], tags=["科技"])
    rows = {(d["kind"], d["key"]): (d["before"], d["after"]) for d in diff(old, after)}
    assert rows == {("mod", "map"): ("1", ""), ("mod", "jei"): ("", "1"),
                    ("tag", "冒险"): ("冒险", ""), ("lock", "iris"): ("", "已锁定"),
                    ("shader", "abc"): ("v1", "v2")}
    after = deepcopy(old)
    after["pins"]["iris"]["id"] = "new-id"
    changed, = diff(old, after)
    assert changed["before"] != changed["after"]
    after["pins"]["iris"].update(id="1", file={"hashes": {"sha512": "deadbeef"}})
    changed, = diff(old, after)
    assert changed["before"] != changed["after"]


def test_validation():
    assert not validate(pack())
    assert validate(pack(shaders=["1"]))
    assert validate({"mods": ["iris"]})
    state = pack({"addon": "1", "lib": "v2"})
    state["pins"]["addon"].update(required=["lib"], required_versions={"lib": "v2"})
    assert not validate(state)
    base = pack({"lib": "v2"})
    assert merge(base, state, pack())["errors"]
    assert merge(base, state, pack({"lib": "v3"}))["errors"]
    state["mods"].remove("lib")
    assert validate(state)  # A stale pin is not an installed dependency.
    a, b = pack({"one": "1"}), pack({"two": "2"})
    a["pins"]["one"]["conflicts"] = ["two"]
    b["pins"]["two"]["conflicts"] = ["one"]
    assert len(merge(pack(), a, b)["errors"]) == 1
    a, b = pack({"map": "1"}), pack({"minimap": "2"})
    a["pins"]["map"]["file"] = {"path": "mods/Map.jar"}
    b["pins"]["minimap"]["file"] = {"path": "mods/map.jar"}
    assert "同名文件" in merge(pack(), a, b)["errors"][0]
    state = pack({"iris": "s5eFLITc", "sodium": "OihdIimA"}, shaders=["v1"])
    state["pins"]["iris"].update(required=["sodium"], required_versions={"sodium": "ryOMVRuG"})
    state["pins"]["sodium"]["version"] = "mc1.20.1-0.5.13-fabric"
    state["pins"]["iris"]["fabric"] = {"id":"iris","version":"1.7.6","depends":{"sodium":["0.5.x"]}}
    state["pins"]["sodium"]["fabric"] = {"id":"sodium","version":"0.5.13+mc1.20.1"}
    assert not validate(state)
    state["pins"]["sodium"]["fabric"]["version"] = "0.4.9"
    assert validate(state)


if __name__ == "__main__":
    test_three_way()
    test_diff()
    test_validation()
    print("PASS three-way merge, choices, lock protection, shader upgrades, tags and dependency validation.")
