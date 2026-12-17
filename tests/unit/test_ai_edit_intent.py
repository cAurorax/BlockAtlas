"""Use synthetic model actions so an unsafe suggestion cannot pass on model luck."""

import pytest
from fastapi import HTTPException

from atlas.ai.conversations.edits import parse_edits
from atlas.ai.conversations.intent import wants_batch_add

CATALOG = {"jei": {"title": "Just Enough Items"}, "sodium": {"title": "Sodium"}}
SHOWN = [
    {"slug": "jei", "title": "Just Enough Items"},
    {"slug": "shader-key", "title": "Forest", "kind": "shader"},
]


def propose(text, *ops, shown=SHOWN):
    return parse_edits({"ops": list(ops)}, text, CATALOG, shown, projects=set())[0]


@pytest.mark.parametrize(("text", "op", "value"), [
    ("请查看选区", "add", "jei"),
    ("不要添加 JEI，只想了解它", "add", "jei"),
    ("能不能装上 JEI", "add", "jei"),
    ("我暂不安装 JEI", "add", "jei"),
    ("如何添加配方查询", "add", "jei"),
    ("加入 JEI，可以吗？", "add", "jei"),
    ("我已经安装了 JEI", "add", "jei"),
    ("加入 JEI", "add", "sodium"),
    ("移除 Sodium", "remove", "jei"),
    ("不要加入第一个，只想了解一下", "choose", "1"),
    ("不要加入第二款光影", "add_shader", "Forest"),
    ("推荐几个能安装的 Mod", "search_add", "map"),
    ("只推荐第一个", "choose", "1"),
    ("如果移除 JEI 会导致什么问题", "remove", "jei"),
    ("给我介绍锁定功能", "lock", "jei"),
    ("解除锁定 JEI", "lock", "jei"),
    ("别解锁 JEI", "unlock", "jei"),
    ("可以撤销吗", "undo", ""),
    ("Don't remove JEI", "remove", "jei"),
    ("保留 JEI，移除 Sodium", "remove", "jei"),
    ("加入 JEI，别加入 Sodium", "add", "sodium"),
])
def test_veto_read_only_or_misdirected_edits(text, op, value):
    with pytest.raises(HTTPException) as caught:
        propose(text, (op, value))
    assert caught.value.status_code == 422


def test_all_changes_require_an_action_including_extra_model_operations():
    with pytest.raises(HTTPException):
        propose("添加 JEI", ("add", "jei"), ("remove", "sodium"))
    commands = (("add", "jei"), ("lock", "sodium"))
    assert propose("添加配方查询，锁定 Sodium", *commands) == list(commands)
    assert propose("解锁 JEI", ("unlock", "jei")) == [("unlock", "jei")]
    assert propose("移除已安装的 JEI", ("remove", "jei")) == [("remove", "jei")]
    assert propose("撤销上一轮", ("undo", "")) == [("undo", "")]
    assert propose("不要加入 JEI，加入 Sodium", ("add", "sodium")) == [("add", "sodium")]


def test_global_ordinal_has_priority_over_guessed_name_or_index():
    assert propose("加入第二款光影", ("choose", "1")) == [("choose", "shader-key")]
    assert propose("把第一项 Mod 加入草稿", ("add", "sodium")) == [("choose", "jei")]
    assert propose("加入第一项和第二项", ("choose", "1"), ("choose", "2")) == [
        ("choose", "jei"), ("choose", "shader-key")
    ]


@pytest.mark.parametrize("text", ["加入第二个 Mod", "加入第一款光影", "加入第三个", "把它加进去"])
def test_ask_for_clarification_instead_of_choosing_wrong_card(text):
    assert propose(text, ("choose", "1"))[0][0] == "reply"


@pytest.mark.parametrize("text", [
    "先查看我的整合包，再添加 3 个太空 Mod",
    "给我加入10个冒险mod到草稿",
    "帮我加几个优化模组",
    "加入一批建筑模组",
    "Add 3 mods to the draft",
])
def test_explicit_batch_request(text):
    assert wants_batch_add(text)


@pytest.mark.parametrize("text", [
    "看看有没有类似的mod",
    "推荐几个光影包",
    "推荐几个可安装的模组",
    "只想了解这几个Mod，先别加入",
    "给我加入几个光影包",
    "加入第二个",
    "只加入这几个里面的第 2 项",
    "批量添加几个冒险模组会不会冲突",
    "能否帮我加三个 Mod？",
])
def test_recommend_only_if_batch_not_explicit(text):
    assert not wants_batch_add(text)

@pytest.mark.parametrize(("question", "op", "value"), [
    ("只加入 JEI", "search_add", "sodium"),
    ("只加入 Just Enough Items", "add", "sodium"),
    ("加入 Just Enough Items", "search_add", "performance"),
    ("加入 Sodium 并锁定 JEI", "lock", "sodium"),
    ("加入 Sodium 并锁定 JEI", "add", "jei"),
    ("移除 JEI 同时解锁 Sodium", "unlock", "jei"),
    ("加入这个光影包", "add", "jei"),
    ("把这个光影包加入草稿", "search_add", "lighting"),
    ("移除这个光影包", "remove", "sodium"),
    ("加入模组 Forest", "add_shader", "Forest"),
    ("加入 JEI 但不要加 Sodium", "add", "sodium"),
    ("添加 JEI 但别安装 Sodium", "search_add", "sodium"),
    ("不要添加 JEI 并锁定 Sodium", "lock", "sodium"),
    ("添加第一款，别添加第二款", "choose", "2"),
])
def test_actions_are_bound_to_their_own_resource_and_polarity(question, op, value):
    with pytest.raises(HTTPException) as denied:
        propose(question, (op, value))
    assert denied.value.status_code == 422


def test_contrast_and_coordinated_actions():
    for text in ("加入 JEI 但不要加 Sodium", "添加 JEI 但是别安装 Sodium", "不要加 Sodium 而是添加 JEI"):
        assert propose(text, ("add", "jei")) == [("add", "jei")]
    ops = (("add", "sodium"), ("lock", "jei"))
    assert propose("加入 Sodium 并锁定 JEI", *ops) == list(ops)
    assert propose("加入 JEI 但别加光影包", ("add", "jei")) == [("add", "jei")]
    assert propose("帮我找一个轻量的地图并加入草稿", ("search_add", "minimap")) == [("search_add", "minimap")]


def test_catalog_binding_uses_whole_names_and_longest_match():
    catalog = {
        "oak": {"title": "Oak"},
        "oak-extra": {"title": "Oak Extra (OE)"},
        "lantern": {"title": "Lantern Shaders"},
    }

    def parse(text, op, value):
        return parse_edits({"ops": [(op, value)]}, text, catalog, [])[0]

    with pytest.raises(HTTPException):
        parse("加入 Oak Extra", "add", "oak")
    with pytest.raises(HTTPException):
        parse("加入 oak-extra", "search_add", "oak")
    assert parse("加入 OAK EXTRA", "search_add", "oak-extra") == [("add", "oak-extra")]
    assert parse("加入 Lantern Shaders", "add", "lantern") == [("add", "lantern")]
    assert parse("加入 Oak", "search_add", "oak") == [("add", "oak")]


def test_shared_and_independent_objects_in_coordinated_edits():
    with pytest.raises(HTTPException):
        propose("找一个光影包并加入草稿", ("search_add", "map"))
    with pytest.raises(HTTPException):
        propose("找一个光影包 并 加入 草稿", ("search_add", "map"))
    with pytest.raises(HTTPException):
        propose("加入 JEI 并锁定", ("lock", "sodium"))
    ops = (("add", "jei"), ("lock", "jei"))
    assert propose("帮我加JEI并锁定", *ops) == list(ops)
    assert wants_batch_add("找三个轻量的模组并加入草稿")
