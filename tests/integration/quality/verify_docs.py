"""Check local links, screenshots and heading fragments without network access."""

from __future__ import annotations

import re
from functools import cache
from pathlib import Path
from urllib.parse import unquote, urlsplit

from tests.support.paths import ROOT

LINK = re.compile(r"""\]\(([^)\s]+)\)|(?:href|src)=["']([^"']+)["']""")
ID = re.compile(r"""<[^>]*\b(?:id|name)=["']([^"']+)["']""")
HEADING = re.compile(r"^#{1,6}\s+(.+)")


@cache
def lines(path: Path) -> list[tuple[int, str]]:
    """Skip fenced examples, preserving the line numbers in error messages."""
    result = []
    fenced = False
    for number, line in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1):
        if line.lstrip().startswith(("```", "~~~")):
            fenced = not fenced
        elif not fenced:
            result.append((number, line))
    return result


@cache
def anchors(path: Path) -> set[str]:
    ids = set()
    for _, line in lines(path):
        ids.update(ID.findall(line))
        heading = HEADING.match(line)
        if heading:
            title = re.sub(r"\[([^]]+)\]\([^)]+\)", r"\1", heading[1])
            slug = re.sub(r"[^\w \-]", "", title.lower().strip()).replace(" ", "-")
            key = slug
            suffix = 0
            while key in ids:
                suffix += 1
                key = f"{slug}-{suffix}"
            ids.add(key)
    return ids


def main() -> int:
    documents = [ROOT / "README.md"]
    for folder in ("docs", "frontend", "desktop", "miniprogram", "game-assistant"):
        documents.extend(sorted((ROOT / folder).rglob("*.md")))
    checked = 0
    errors = []
    for doc in documents:
        for number, line in lines(doc):
            for match in LINK.finditer(line):
                link = match[1] or match[2]
                url = urlsplit(link)
                if url.scheme or url.netloc:
                    continue
                checked += 1
                target = (doc.parent / unquote(url.path)).resolve() if url.path else doc
                fragment = unquote(url.fragment)
                if not target.is_relative_to(ROOT) or not target.exists():
                    reason = "找不到项目内的文件"
                elif fragment and target.suffix == ".md" and fragment not in anchors(target):
                    reason = "找不到章节"
                else:
                    continue
                errors.append(f"{doc.relative_to(ROOT)}:{number} {reason} {link}")
    for error in errors:
        print(error)
    print(f"{len(documents)} 份文档，{checked} 个本地链接，{len(errors)} 处错误")
    return int(bool(errors))


if __name__ == "__main__":
    raise SystemExit(main())
