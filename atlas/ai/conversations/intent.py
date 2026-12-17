"""Guard model-proposed pack edits with the current player's words only."""

import re
import unicodedata
from dataclasses import dataclass

from fastapi import HTTPException

# These are vetoes on proposed edits. They never infer a project or start a
# search on their own. Keep the action and its negation in the same clause.
_BREAK = re.compile(r"[,，;；。\n]|(?<!不)但是?|不过|而是|然后|却|\b(?:but|then)\b", re.I)
_COORDINATE = re.compile(r"(?<!不)并且?|同时|以及|\band\b", re.I)
_PAST = re.compile(r"(?:已经|之前|刚刚|刚才|曾经|已|上次)(?:安装|添加|加入|移除|锁定|解锁|撤销)")
_READ_ONLY = re.compile(
    r"不要|(?<![分特识区类])别|暂不|不想|不用|不必|无需|不需要|禁止|取消(?!锁定)|拒绝|"
    r"不(?:打算|准备|希望|允许|考虑|移除|删|加|添加|去掉|安装|装|解锁|锁|撤销|操作|修改|改包)|"
    r"能否|可否|可不可以|可以(?:帮|给|加|删|移|锁|装|解|撤)|能不能|是否|怎么|怎样|如何|"
    r"什么|哪些|有没有|会不会|值得|建议(?:我)?(?:安装|加入|移除)|"
    r"(?:能|可|允许|适合|无法)(?:安装|添加|加入|移除|锁定|解锁)|"
    r"(?:安装|加入|删除|移除|撤销|锁定|解锁)(?:教程|方法|步骤|状态|功能|后|之后)|"
    r"如果|假如|假设|想知道|只(?:是)?(?:想)?(?:了解|问|看看|查看|推荐|查询)|[吗么？?]|"
    r"\b(?:do not|don['’]t|never|not|without|how|why|can|could|should|would|if)\b",
    re.I,
)
_PATTERNS = {
    "add": r"加入|添加|增加|加上|加到|加进|放到|放进|装上|安装|装到|"
           r"(?:^|帮我|给我|请|直接|批量)加(?=[\sA-Za-z0-9一二两三四五六七八九十几]|个)|"
           r"\b(?:add|install|include)\b",
    "remove": r"移除|删除|去掉|删掉|移出|卸载|拿掉|删了|\b(?:remove|delete|uninstall)\b",
    "lock": r"(?<!取消)(?<!解除)锁定|锁住|固定版本|\b(?:lock|pin)\b",
    "unlock": r"解锁|取消锁定|解除锁定|\b(?:unlock|unpin)\b",
    "undo": r"撤销|撤回|回退|还原上一步|\b(?:undo|revert)\b",
}
_VERBS = {op: re.compile(pattern, re.I) for op, pattern in _PATTERNS.items()}
_DESTINATION = re.compile(r"^(?:到|进)?(?:我的|当前)?(?:整合包)?草稿(?:中|里)?[。！!]*$")
_BATCH = re.compile(
    r"批量|一批|一组|一套|多个|若干|几个|一些|一堆|整套|"
    r"(?<!第)(?:[2-9]|\d{2,4}|[二两三四五六七八九十]+)\s*(?:个|款|种|项|mods?\b|模组)|"
    r"\b(?:several|some|multiple|batch)\b", re.I,
)
_SHADER = re.compile(r"光影(?!加载器|支持)|(?<![a-z])shader(?:s|packs?)?(?![a-z])", re.I)
_MOD = re.compile(r"模组|(?<![a-z])mods?(?![a-z])", re.I)


def _normalize(value):
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def _clauses(text):
    """Split coordinated commands, retaining a shared veto on the whole group."""
    if re.search(r"[，,]\s*(?:可以|行|对|好|能行|会有问题|有影响|合适)吗[？?。！!]?\s*$", text):
        return
    for group in _BREAK.split(text):
        parts = _COORDINATE.split(group)
        # A negated verb can govern multiple coordinated actions. An excluded
        # search attribute ("不要世界地图") does not negate a later edit verb.
        veto = _READ_ONLY.search(parts[0]) and any(v.search(parts[0]) for v in _VERBS.values())
        # A trailing verb with no object shares the preceding target and type.
        # Keep the two clauses separate when the new verb names its own target.
        previous = parts[0]
        for part in parts[1:]:
            part = part.strip()
            bare = any(
                (verb := pattern.match(part))
                and (not (tail := part[verb.end():].strip()) or _DESTINATION.fullmatch(tail))
                for pattern in _VERBS.values()
            )
            if bare and not _READ_ONLY.search(previous):
                previous += " " + part
            else:
                yield previous, bool(veto or _READ_ONLY.search(previous))
                previous = part
        yield previous, bool(veto or _READ_ONLY.search(previous))


def wrong_kind(text: str, shader: bool) -> bool:
    """Type words in a different command must not authorize this command."""
    if shader:
        return bool(_MOD.search(text) and not _SHADER.search(text))
    return bool(_SHADER.search(text) and not _MOD.search(text))


def wants_batch_add(text: str) -> bool:
    """A mistaken batch-preview call on a lookup can be downgraded to a recommendation."""
    return any(
        not denied and _BATCH.search(part)
        and not re.search(r"第\s*[\d一二两三四五六七八九十]+\s*[款项个]", part)
        and not wrong_kind(part, False)
        and _VERBS["add"].search(_PAST.sub("", part))
        for part, denied in _clauses(text)
    )


@dataclass(frozen=True)
class Command:
    text: str
    denied: bool
    targets: frozenset[tuple[bool, str]]
    ordinals: frozenset[str]


class EditIntent:
    """Bind model operations to evidence in the current turn, never to model-provided aliases."""

    def __init__(self, text, catalog, shown, projects, sources, indices, selection):
        text = _normalize(text.replace("\n", "。").replace("\0", " "))
        aliases = {}

        def register(slug, title="", shader=False):
            for name in (slug, title, re.sub(r"\s*\([^()]+\)$", "", title or "")):
                alias = _normalize(name or "")
                if alias:
                    aliases.setdefault(alias, set()).add((shader, slug))

        for slug, item in catalog.items():
            register(slug, item.get("title"))
        for slug in projects or ():
            register(slug)
        for item in [*shown, *sources]:
            register(item["slug"], item.get("title"), item.get("kind") == "shader")

        selected = None
        if selection:
            selected = (selection.get("kind") == "shader", selection["slug"])
            register(selection["slug"], selection.get("title"), selected[0])

        # Mask whole names before scanning for verbs, connectors and resource types.
        # Longest first keeps a short slug from stealing a longer project's title.
        self.aliases = aliases
        mentions = []
        present = [alias for alias in aliases if alias in text]
        if present:
            pattern = "|".join(re.escape(alias) for alias in sorted(present, key=len, reverse=True))

            def mark(match):
                mentions.append(aliases[match[0]])
                return f" \0{len(mentions)-1}\0 "

            text = re.sub(r"(?<![a-z0-9_-])(?:" + pattern + r")(?![a-z0-9_-])", mark, text)
        self.commands = []
        for part, denied in _clauses(text):
            targets = frozenset(t for index in re.findall(r"\0(\d+)\0", part) for t in mentions[int(index)])
            ordinals = frozenset(key for key, label in indices.items() if _normalize(label) in part)
            if not targets and not ordinals and selected and re.search(r"它|这个|这款|该(?:项|模组|光影)|选中|\b(?:it|this)\b", part):
                targets = frozenset({selected})
            self.commands.append(Command(part, denied, targets, ordinals))

    def wrong_card_kind(self, ordinal, shader):
        parts = [cmd for cmd in self.commands if not ordinal or ordinal in cmd.ordinals]
        return bool(parts) and all(wrong_kind(cmd.text, shader) for cmd in parts)

    def require(self, op, value, *, shader=False, ordinal=None):
        action = {"choose": "add", "search_add": "add"}.get(op, op.removesuffix("_shader"))
        target = (shader, value)
        named = {target}
        if op in ("search_add", "add_shader", "remove_shader"):
            named = {key for key in self.aliases.get(_normalize(value), ()) if key[0] == shader} or named
        mentioned = any(named & cmd.targets for cmd in self.commands)
        for cmd in self.commands:
            if cmd.denied or not _VERBS[action].search(_PAST.sub("", cmd.text)):
                continue
            if action == "undo":
                return op, value
            if wrong_kind(cmd.text, shader):
                continue
            if (ordinal or cmd.ordinals) and ordinal not in cmd.ordinals:
                continue
            if mentioned or cmd.targets:
                matches = named & cmd.targets
                if len(matches) != 1:
                    continue
                if op == "search_add":
                    # A named project must go through exact resolution. Never let
                    # free-form search/ranking silently choose a replacement.
                    return "add", next(iter(matches))[1]
            elif op in ("add_shader", "remove_shader") and _normalize(value) not in cmd.text:
                continue
            return op, value
        kind = "光影包" if shader else "草稿"
        raise HTTPException(422, f"请明确说明要执行的{kind}操作和对应资源，草稿未修改。")
