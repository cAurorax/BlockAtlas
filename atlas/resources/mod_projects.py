"""Public Modrinth project pages. Project cards are independent of installable releases."""
from urllib.parse import urlsplit

import mistune
import nh3
from fastapi import HTTPException

# Project bodies mix Markdown with HTML. Sanitize the rendered document, including
# raw HTML, and limit embedded media to common static image hosts.
_TAGS = set("p br hr h1 h2 h3 h4 h5 h6 strong em b i s del u ul ol li blockquote pre code "
            "details summary a img table thead tbody tr th td kbd sub sup div span".split())
_IMAGE_HOSTS = {"cdn.modrinth.com", "raw.githubusercontent.com", "i.imgur.com",
                "img.shields.io", "github.com", "media.forgecdn.net"}


def _attribute(tag, key, value):
    if key not in {"href", "src"}:
        return value
    try:
        url = urlsplit(value)
        if (url.scheme != "https" or not url.hostname or url.username is not None
                or "\\" in value or url.port not in (None, 443)):
            return None
        if tag == "img" and url.hostname not in _IMAGE_HOSTS:
            return None
    except ValueError:
        return None
    return value


def description_html(body):
    if not body or not body.strip():
        return ""
    markdown = mistune.create_markdown(escape=False, plugins=["table", "strikethrough"])
    return nh3.clean(
        markdown(body[:100_000]), tags=_TAGS, url_schemes={"https"},
        attributes={"a": {"href", "title"}, "img": {"alt", "src", "title"}},
        attribute_filter=_attribute, link_rel="noopener noreferrer",
        set_tag_attribute_values={
            "a": {"target": "_blank"},
            "img": {"loading": "lazy", "referrerpolicy": "no-referrer"},
        },
    )


def project_card(project, slug):
    """Only persist small display fields. No release id, download URL or dependency pins."""
    if project.get("slug") != slug:
        raise HTTPException(422, "项目标识已变，请重新搜索该 Mod")
    return {
        "slug": slug,
        "title": project.get("title") or slug,
        "description": project.get("description") or "",
        "icon": project.get("icon_url") or project.get("icon") or "",
        "downloads": int(project.get("downloads") or 0),
        "source": "https://modrinth.com/mod/" + slug,
        "project_only": True,
    }


def project_page(provider, slug):
    project = provider.project_info(slug)
    card = project_card(project, slug)
    gallery = sorted(project.get("gallery") or [], key=lambda image: not image.get("featured"))
    return {
        **card,
        "body_html": description_html(project.get("body")),
        "gallery": [
            {"src": image["url"], "label": image.get("title") or "项目图库",
             "note": image.get("description") or "",
             "full": image.get("raw_url") if (image.get("raw_url") or "").startswith(
                 "https://cdn.modrinth.com/") else None}
            for image in gallery[:20] if (image.get("url") or "").startswith("https://cdn.modrinth.com/")
        ],
    }
