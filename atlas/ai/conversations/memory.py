"""Bounded model history and per-thread hints. No database or model access."""

import re

HISTORY_TURNS = 10
HISTORY_CHARS = 10_000

# The values retained across the history window come exclusively from these
# vocabularies. Never summarize by copying an excerpt from a player or a tool.
_TASKS = {
    "recommend": "Mod 推荐",
    "recommend_shaders": "光影推荐",
    "inspect_dependencies": "依赖检查",
    "inspect_pack": "草稿检查",
    "inspect_jvm": "启动参数",
    "suggest_jvm": "启动参数",
    "suggest_game_commands": "游戏指令",
    "suggest_post": "动态润色",
    "search_vanilla_wiki": "原版玩法",
    "search_workshop_guide": "工坊操作",
    "search_web": "Mod 查询",
}
_TOPICS = {
    "太空": r"太空|宇宙|黑洞",
    "冒险": r"冒险|地牢|探险",
    "科技": r"科技|自动化|机械",
    "建筑": r"建筑|装饰",
    "生存": r"生存",
    "魔法": r"魔法",
    "联机": r"联机|多人游戏",
}
_PREFERENCES = {
    "性能": {
        "轻量": r"低配|轻量|性能优先|带不动|(?:电脑|配置|显卡)(?:比较|很|有点)?差|不(?:要)?太?吃配置",
        "画质": r"画质优先|高画质",
    },
    "风格": {"原版": r"原版风|贴近原版", "写实": r"写实|逼真", "卡通": r"卡通"},
    "热度": {"小众": r"冷门|小众", "热门": r"热门|流行"},
}
_VISUAL = {
    "黑洞": r"黑洞|吸积盘|black hole|accretion disk",
    "星空": r"星空|银河|星云|星系|galaxy|starry|nebula",
    "天体": r"太空|行星|宇宙|planet|outer space",
    "极光": r"极光|aurora",
    "日落": r"日落|黄昏|夕阳|sunset|dusk",
    "水面反射": r"水面反[射光]|倒影|water reflection",
    "体积光": r"体积光|丁达尔|god rays|volumetric light",
    "云雾": r"云雾|雾气|体积云|fog|volumetric cloud",
    "光晕": r"辉光|光晕|bloom",
    "阴影": r"阴影|shadow",
    "写实": r"写实|逼真|realistic",
    "卡通": r"卡通|描边|cartoon|cel.shad",
    "机械": r"机械|齿轮|传送带|gear|conveyor",
    "载具": r"载具|列车|飞机|vehicle|train|aircraft",
    "魔法": r"魔法|法阵|magic",
    "建筑": r"城堡|建筑|castle|building",
    "地形": r"山脉|峡谷|地形|mountain|canyon",
    "植被": r"树叶|植被|森林|foliage|forest",
}


def history(state, *, turns=HISTORY_TURNS, answer_limit=1800):
    """Keep recent question/answer pairs in chronological order, never traces."""
    if turns <= 0:
        return []
    remaining = HISTORY_CHARS
    result = []
    for turn in reversed(state["messages"][-min(turns, HISTORY_TURNS) :]):
        question, answer = turn[:2]
        size = min(answer_limit, remaining - len(question))
        if size < 1:
            break
        if len(answer) > size:
            answer = answer[: size - 1] + "…"
        result.append([question, answer, *turn[2:3]])
        remaining -= len(question) + len(answer)
    return result[::-1]


def summary(state):
    """Return only thread-level hints. Image features never enter general chat."""
    data = state.get("_memory", {})
    return {key: data[key] for key in ("recent_topics", "past_preferences") if data.get(key)}


def update_preferences(preferences: dict, question: str):
    """Apply only known preference labels, with later refinements taking priority."""
    for clause in re.split(r"[，。！？,!?；;\n]", question):
        if re.search(r"区别|对比|是什么|什么意思|怎么用|哪个好", clause):
            continue
        for key, options in _PREFERENCES.items():
            hits = [
                (match.start(), label)
                for label, pattern in options.items()
                for match in re.finditer(pattern, clause)
            ]
            for start, label in sorted(hits):
                if re.search(r"不|别|拒绝|排除|无需", clause[max(0, start - 5) : start]):
                    if preferences.get(key) == label:
                        preferences.pop(key)
                else:
                    preferences[key] = label


def remember(state):
    """Reduce a completed turn to topics and past preferences, never instructions."""
    turn = state["messages"][-1]
    data = state.setdefault("_memory", {})
    topics = data.setdefault("recent_topics", [])
    preferences = data.setdefault("past_preferences", {})
    tools = turn[3] if len(turn) > 3 else []
    additions = [_TASKS[step["tool"]] for step in tools if step.get("tool") in _TASKS]
    # A quoted selection may be someone else's words. Neither a log nor a
    # generated reply can be used to infer persistent player preferences.
    if len(turn) < 5 or not turn[4].get("reference"):
        question = turn[0]
        additions.extend(label for label, pattern in _TOPICS.items() if re.search(pattern, question))
        update_preferences(preferences, question)
    for label in additions:
        if label in topics:
            topics.remove(label)
        topics.append(label)
    del topics[:-6]


def visual_context(state, op, terms, observation):
    """Use the original once, then only normalized tags on the same resource queue."""
    visual = state.setdefault("_memory", {}).setdefault("visual", {})
    continuing = op == "next_batch"
    kind = terms[0] if continuing else ("shader" if op == "recommend_shaders" else "mod")
    if observation or not continuing:
        visual.pop(kind, None)
        if observation:
            labels = [label for label, pattern in _VISUAL.items() if re.search(pattern, observation, re.I)]
            if labels:
                visual[kind] = labels[:6]
        return observation
    if labels := visual.get(kind):
        return "上次画面特征（推测）：" + "、".join(labels)
    return None
