"""Small, read-only search index over the player guide shipped with the app."""

import re
import unicodedata
from collections import Counter
from functools import lru_cache
from math import log
from pathlib import Path

GUIDE_PATH = Path(__file__).with_name("guide.md")


def normalize(text):
    text = unicodedata.normalize("NFKC", text).casefold()
    text = re.sub(r"方块工坊|blockatlas|网站|本站", "工坊", text)
    text = re.sub(r"我的世界|如何|怎么|哪里|怎样|在哪|请问|这个|里面|我的|的|进行|一下", "", text)
    return re.sub(r"[^a-z0-9一-鿿]", "", text)


def terms(text):
    # Chinese bigrams retain actions such as 回滚. Keep Latin identifiers intact.
    return set(re.findall(r"[a-z0-9]+", text)) | set(re.findall(r"(?=([一-鿿]{2}))", text))


@lru_cache(maxsize=1)
def index():
    records = []
    counts = Counter()
    titles = set()
    for section in GUIDE_PATH.read_text(encoding="utf-8").split("\n## ")[1:]:
        category, *entries = section.split("\n### ")
        for entry in entries:
            title, keywords, body = entry.strip().split("\n", 2)
            if (
                not title
                or title in titles
                or not re.fullmatch(r"<!--\s*\S.*-->", keywords)
                or not body.startswith("1. ")
            ):
                raise ValueError(f"指南条目格式错误或标题重复：{title}")
            titles.add(title)
            aliases = [normalize(w) for w in keywords.removeprefix("<!--").removesuffix("-->").split()]
            heading = terms(normalize(title))
            tags = set().union(*(terms(a) for a in aliases))
            content = terms(normalize(body))
            counts.update(heading | tags | content)
            records.append((category.strip(), title, body, aliases, heading, tags, content))
    if not records:
        raise ValueError("指南缺少可检索条目")
    weights = {word: 1 + log(len(records) / freq) for word, freq in counts.items()}
    return records, weights


def lookup(query):
    records, weights = index()
    text = normalize(query)
    words = terms(text)
    ranked = []
    for category, title, body, aliases, heading, tags, content in records:
        matches = words & (heading | tags | content)
        if not matches:
            continue
        # Exact UI labels and synonyms outrank passing mentions in another procedure.
        score = sum(
            weights[t] * (3 if t in heading else 2 if t in tags else 0.6)
            for t in sorted(matches)
            if t != "工坊"
        )
        score += max((min(len(a), 8) * 3 for a in aliases if len(a) >= 2 and a in text), default=0)
        if score >= 5:
            ranked.append((score, {"section": category, "title": title, "content": body}))
    ranked.sort(key=lambda row: -row[0])
    return [row for score, row in ranked[:3] if score >= ranked[0][0] * 0.42]
