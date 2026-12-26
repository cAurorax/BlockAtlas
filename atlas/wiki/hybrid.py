"""Local Java Edition lookup. No chat requests, credentials or network access."""

import hashlib
import re
import sqlite3
import unicodedata
from contextlib import ExitStack, closing
from dataclasses import dataclass

from .paths import JAVA, LEXICAL, RECIPES


def digest(file):
    with file.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def readonly(file):
    return sqlite3.connect(file.as_uri() + "?mode=ro", uri=True)


def grams(text):
    """Space-separated Chinese bigrams for FTS5. Keep key names like F3 intact."""
    for word in re.findall(r"[\u3400-\u9fff]+|[a-zA-Z0-9]+", text.lower()):
        if word.isascii() or len(word) == 1:
            yield word
        else:
            yield from (word[i : i + 2] for i in range(len(word) - 1))


# Expand player vocabulary into terms used by the wiki. The raw question still
# goes to the vector index. No benchmark questions, article IDs or answers here.
ALIASES = (
    (r"背包|物品栏|物品格|道具栏|物品菜单", "物品栏"),
    (r"快速栏|快捷栏|物品条", "快捷栏"),
    (r"合成台|工作桌|制作台", "工作台"),
    (r"熔炼炉|石炉|炉子", "熔炉"),
    (r"箱子|储物箱", "箱子"),
    (r"木头|树干|原木|撸树|砍树|敲树|打树", "原木 树干"),
    (r"圆石|鹅卵石|圆石头", "圆石"),
    (r"树板|木板|木头板", "木板"),
    (r"木棒|棍子", "木棍"),
    (r"造东西|合成[格栏区界]|合成方格|制作栏|合成表|[四九49]格", "合成方格 合成"),
    (r"合成配方|合成表|配方书", "配方书"),
    (r"饿|饱食|饥饿", "饥饿 食物"),
    (r"吃的|吃饭|进食|食物|怎么吃|吃东西", "食物 食用"),
    (r"位置|坐标|迷路|方向|找家|回家|我在哪|自己在哪", "坐标 导航"),
    (r"天黑|天快黑|晚上|夜里|夜晚|过夜|第一晚|黑天", "夜晚"),
    (r"避难|庇护|住所|过夜|盖房|躲怪|躲起来", "庇护所"),
    (r"挖|开采|采石|采矿|砍树|撸树|破坏|敲|刨|采木|采集", "挖掘 破坏"),
    (r"不掉|没掉|没捡|掉落|挖不到|没出|挖不出|捡不到|不出东西", "掉落 挖掘"),
    (r"空手|手挖|徒手", "徒手"),
    (r"农田|田地|耕地", "耕地"),
    (
        r"耕种|种植|栽种|播种|怎么种|种地|种田|种(?:小麦|胡萝卜|土豆|马铃薯|甘蔗|西瓜|南瓜)",
        "种植",
    ),
    (r"扔掉|扔出|丢掉|丢出|扔东西", "丢弃物品"),
    (r"转移|搬东西|放进箱|存东西|移动物品", "物品栏 容器"),
    (r"土豆", "马铃薯"),
    (r"钓鱼|钓到|钓竿", "钓鱼"),
    (r"睡不了|睡不着|不能睡|睡觉", "睡觉"),
    (r"传送门|地狱门", "传送门"),
    (r"地狱|下界", "下界"),
    (r"跑步|快跑|冲刺", "疾跑"),
    (r"蹲下|蹲着|下蹲", "潜行"),
    (r"死了|复活|重生", "重生"),
    (r"存档|地图备份", "备份"),
)


# Each intent expands the lexical query and rewards evidence of an operation
# in the actual text. Signals apply across objects, pages and their revisions.
@dataclass(frozen=True)
class Intent:
    trigger: str
    terms: str
    evidence: tuple


INTENTS = {
    "入门": Intent(
        r"开局|刚进|刚开始|刚出生|第一天|生存前期|起步|刚玩|新手|先干|刚开档",
        "生存前期 新手 开局 观察四周 首先 收集",
        (
            r"首先|优先|第一步|观察四周",
            r"收集|采集|寻找|找到|准备|获取",
            r"基础资源|原木|木板|树木",
        ),
    ),
    "操作": Intent(
        r"怎么开|打开|开启|按什么|按哪个|按键|快捷键|怎么看|查看|显示|切换|怎么跑|怎么蹲",
        "按下 默认 按键 打开",
        (
            r"默认|按键|按下|长按|按住",
            r"(?<![a-zA-Z])[A-Z](?:\d{1,2})?(?![a-zA-Z])|左键|右键|空格|Shift|Ctrl|Tab|Esc",
            r"打开|呼出|切换|显示",
        ),
    ),
    "定位": Intent(
        r"坐标|迷路|定位|当前位置|方向|怎么看位置",
        "坐标 调试屏幕 位置",
        (r"调试屏幕|调试界面", r"坐标|XYZ", r"按下|默认|键|呼出"),
    ),
    "采集": Intent(
        r"挖掘|徒手|没掉|砍树|撸树|有裂纹|打不掉|敲不开|采集|点了一下",
        "挖掘 破坏 掉落 工具",
        (r"挖掘|破坏", r"掉落|拾取|采集", r"否则|必须|需要|才会|按住|长按"),
    ),
    "交互": Intent(
        r"点了|点击|点一下|单击|怎么按|左键|右键|没有反应|长按|按住|撸树|敲树|砍树",
        "按住 长按 左键 对准",
        (r"按住|长按", r"鼠标|对准|键|攻击|使用", r"直至|完成|直到|裂纹|持续"),
    ),
    "界面": Intent(
        r"合成方格|合成栏|合成区|[四九49]格|[23][x×*][23]",
        "合成方格 物品栏 工作台 放置 使用",
        (r"2[×x]2", r"3[×x]3", r"放置|打开", r"使用|右键"),
    ),
    "庇护": Intent(
        r"临时住|过夜|避难|躲怪|天快黑|天黑|黑天|没.*房|庇护所|第一晚",
        "临时庇护所 简易 建造 第一晚 生存前期",
        (
            r"庇护所|避难所",
            r"临时|简易|第一晚|第一天",
            r"围成|密闭|封住|堵住|封闭|挖出|挖一个|上床睡觉",
        ),
    ),
    "进食": Intent(
        r"怎么吃|吃的|食用|饥饿|进食|吃东西|吃饭|喝水|怎么喝",
        "食物 食用 手持 选中 使用 按住",
        (r"按住|长按", r"手持|选中|拿着", r"食用|饮用|进食"),
    ),
    "种植": Intent(
        r"种植|播种|种地|耕种|怎么种|种田|栽种|种出",
        "种植 使用 耕地 种子 生长",
        (r"种植|播种", r"耕地|泥土|草方块|沙子", r"对.+使用|放在|种在|种植在"),
    ),
    "收纳": Intent(
        r"转移|搬东西|放进箱|存东西|移动物品",
        "物品管理 移动物品 点击 快速移动",
        (r"点击|单击|左键", r"移动|转移", r"Shift|鼠标"),
    ),
    "睡眠": Intent(
        r"睡到|睡觉|跳过夜|睡不着|睡不了|天亮",
        "睡觉 夜晚 使用床 度过夜晚",
        (r"睡觉|睡眠", r"夜晚|早晨|白天", r"上床|互动|使用床|跳过|度过夜晚"),
    ),
    "配方": Intent(
        r"配方|怎么做|制作|怎么合成|如何合成|怎么造|怎么摆|材料|合成方法|怎么炼|如何做|怎样做|怎么制|怎么烧|怎么搓|怎么弄出|烧成|烧制|炼成|合成出|做成|怎样合成|(?:做|造|合成).{1,10}(?:需要|几份|几块|多少|怎么摆)|用.{1,8}做[^什]|^合成(?!栏|格|区|台|表|方格)",
        "合成 制作 材料",
        (r"合成|制作", r"需要|放入|排列|摆放"),
    ),
}

FAMILIES = {
    "床": "bed",
    "木板": "planks",
    "木门": "wooden_door",
    "地毯": "carpet",
    "木台阶": "wooden_slab",
    "木楼梯": "wooden_stairs",
    "木栅栏": "wooden_fence",
    "告示牌": "wooden_sign",
    "木按钮": "wooden_button",
    "旗帜": "banner",
}


def query_terms(q):
    aliases = set()
    for pattern, expansion in ALIASES:
        if re.search(pattern, q):
            aliases.update(expansion.split())
    expanded = q + " " + " ".join(sorted(aliases))
    intents = [k for k, v in INTENTS.items() if re.search(v.trigger, expanded)]
    # In "新手怎么打开背包", the concrete action matters more than the introduction.
    if len(intents) > 1 and "入门" in intents and not re.search(r"开局|第一天|起步|先干", q):
        intents.remove("入门")
    terms = set(aliases)
    for k in intents:
        terms.update(INTENTS[k].terms.split())
    return aliases, intents, terms


def matcher(words):
    return re.compile(
        "|".join(re.escape(w) for w in sorted(words, key=lambda x: (-len(x), x)))
    )


class Hybrid:
    def __init__(self, encoder=None, *, databases=(JAVA, LEXICAL, RECIPES), lexical_only=False):
        java, lexical, recipes = databases
        if lexical_only:
            connect = readonly
        else:
            from .vectors import Encoder, connect
        self.stack = ExitStack()
        try:
            self.wiki = self.stack.enter_context(closing(connect(java)))
            self.idx = self.stack.enter_context(closing(readonly(lexical)))
            self.craft = self.stack.enter_context(closing(readonly(recipes)))
            if self.idx.execute("SELECT sha256 FROM meta").fetchone() != (digest(java),):
                raise ValueError("关键词索引与筛选库不匹配。")
            self.encoder = None if lexical_only else (encoder or Encoder())
            names = {
                r[0]
                for r in self.craft.execute(
                    "SELECT DISTINCT name FROM recipes WHERE display IS NOT NULL"
                )
            }
            self.products = matcher(names | FAMILIES.keys())
            self.names = names
            titles = {
                t.removeprefix("Tutorial:")
                for (t,) in self.wiki.execute("SELECT title FROM pages")
            }
            self.objects = matcher(
                {n for n in titles | names if len(n) >= 2} | FAMILIES.keys()
            )
            self.single_titles = {n.lower() for n in (titles | names) if len(n) == 1}
        except BaseException:
            self.stack.close()
            raise

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.stack.close()

    def recipe(self, q, aliases):
        if re.search(
            r"能做什么|能合成什么|如何使用|哪些用途|怎么使用|怎么用$|为什么|怎么做不到|做不了",
            q,
        ):
            return None
        for alias, name in (
            ("工作桌", "工作台"),
            ("合成台", "工作台"),
            ("木棒", "木棍"),
            ("棍子", "木棍"),
            ("炉子", "熔炉"),
            ("储物箱", "箱子"),
        ):
            q = q.replace(alias, name)
        matches = list(self.products.finditer(q))
        candidates = []
        for match in matches:
            before, after = q[: match.start()], q[match.end() :]
            if re.search(r"(?:没有|缺少|不用|用|拿|需要|消耗)$", before):
                continue
            priority = (
                2
                if re.search(
                    r"(?:做|制|合成|造|烧|炼|搓|烧成|炼成|做成)(?:一[张个组块根支])?$",
                    before,
                )
                else 0
            )
            priority += int(bool(re.match(r"(?:怎么|如何|的配方|需要|用什么)", after)))
            candidates.append((priority, len(match[0]), match[0]))
        if candidates:
            target = max(candidates)[2]
        elif not matches:
            target = next(
                (a for a in sorted(aliases) if a in self.names or a in FAMILIES), None
            )
        else:
            return None
        if not target:
            return None
        options = self.craft.execute(
            """SELECT id,name,display,kind FROM recipes
            WHERE display IS NOT NULL AND (name=? OR family=?) ORDER BY id""",
            (target, FAMILIES.get(target)),
        ).fetchall()
        if not options:
            return None

        def key(row):
            rid, name, display, kind = row
            inputs = display.splitlines()[1]
            material = max(
                (
                    len(w)
                    for w in re.findall(r"[一-鿿]+", inputs.replace("或", " "))
                    if w in q and w != "材料"
                ),
                default=0,
            )
            return (
                int(name == target),
                material,
                int(not rid.startswith("dye_")),
                int(
                    any(
                        display.startswith(w) and w in q
                        for w in ["高炉", "熔炉", "切石机", "烟熏炉", "营火"]
                    )
                ),
                int(kind == "smelting"),
                int(kind == "crafting_shaped"),
                int(rid.startswith(("white_", "oak_"))),
                -len(rid),
            )

        _, name, display, kind = max(options, key=key)
        if kind == "crafting_shaped":
            display += "\n有序合成，严格按图中行序摆放，不可上下颠倒。"
        return {
            "source": "recipe",
            "title": name,
            "content": display,
        }

    def lookup(self, query):
        q = unicodedata.normalize("NFKC", query).strip()
        if not q or len(q) > 400:
            raise ValueError("请输入 1 至 400 字。")
        aliases, intents, terms = query_terms(q)
        anchors = set(self.objects.findall(q)) | aliases
        if not anchors and q.lower() in self.single_titles:
            anchors.add(q)
        terms.update(anchors)
        if "配方" in intents and (recipe := self.recipe(q, aliases)):
            return [recipe]
        tokens = sorted({t for x in [q, *terms] for t in grams(x) if len(t) > 1})
        if not tokens:
            tokens = sorted({t for t in grams(q) if t in self.single_titles})
        fts = " OR ".join('"' + word + '"' for word in tokens)
        lex = {}
        if fts:
            for rank, (cid,) in enumerate(
                self.idx.execute(
                    "SELECT rowid FROM terms WHERE terms MATCH ? ORDER BY bm25(terms,3,2,1),rowid LIMIT 220",
                    (fts,),
                ),
                1,
            ):
                lex[cid] = rank
        dense = {}
        if self.encoder is not None:
            from .vectors import search
            dense = {cid: i for i, (cid,) in enumerate(search(self.wiki, self.encoder, q), 1)}
        ids = sorted(lex.keys() | dense.keys())
        sql = ("SELECT c.id,p.title,c.content FROM chunks c JOIN pages p ON p.id=c.page_id "
               "WHERE c.id IN (" + ",".join("?" for _ in ids) + ")")
        hits = []
        for cid, title, body in self.wiki.execute(sql, ids):
            # Inline Chinese labels can have no word boundary before BE.
            if re.search(r"仅(?:BE|PE)|[【\[]BE[】\]]", body, re.IGNORECASE):
                continue
            vr = dense.get(cid)
            kr = lex.get(cid)
            # Scaled reciprocal-rank fusion. Only reward actions documented in
            # this passage; there is no fixed answer or pinned page.
            score = sum(35 / (30 + r) for r in (kr, vr) if r)
            heading = " ".join(re.findall("【([^】]+)】", body))
            name = title.removeprefix("Tutorial:")
            all_text = name + " " + body
            score += sum(
                0.32 if t in name else 0.24 if t in heading else 0.16
                for t in terms
                if t in all_text
            )
            score += sum(
                0.85 if t == name else 0.48 if t in name else 0.31
                for t in anchors
                if t in all_text
            )
            if anchors and not any(t in all_text for t in anchors):
                score -= 0.65
            for intent in intents:
                cues = INTENTS[intent].evidence
                count = sum(bool(re.search(p, body, re.DOTALL)) for p in cues)
                score += 0.30 * count + 1.05 * (count == len(cues))
            if intents and re.search(r"新手|生存前期|教学提示", name):
                score += 0.47
            if "操作" in intents:
                # A key on the same page may control a completely different action.
                keys = re.finditer(
                    r"按(?:下|住)?(?:键盘上?的?)? ?(?:[A-Z]\d{0,2}(?![a-zA-Z])|Shift|Ctrl|Tab|Esc)"
                    r".{0,14}(?:打开|显示|切换)", body, re.DOTALL)
                if any(term in body[max(0, key.start()-20):key.end()+20]
                       for key in keys for term in anchors):
                    score += 0.8
            hits.append((-score, cid, title, body))
        return [{"source": "wiki", "title": title[:120], "content": body[:900]}
                for _, _, title, body in sorted(hits)[:3]]
