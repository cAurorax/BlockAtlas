"""Explicit, optional community hooks. The core owns transactions and permissions."""

from collections.abc import Callable
from dataclasses import dataclass
from sqlite3 import Connection
from typing import Protocol

from .models import PostInput


class ReadAttachments(Protocol):
    def __call__(self, con: Connection, ids: tuple[int, ...], *, viewer_id: int) -> dict[int, dict]: ...


@dataclass(frozen=True)
class CommunityFeatures:
    """Installed once per app. Hooks must use the supplied connection without committing."""

    cookie_name: str = "session"
    media_query_overrides_cookie: bool = False
    session_fields: Callable[[Connection, int], dict] | None = None
    save_attachment: Callable[[Connection, int, PostInput], None] | None = None
    read_attachments: ReadAttachments | None = None
    # A trusted expression supplied at assembly, never from request parameters.
    pack_predicate: str = "0"
    pending_comment_reports: Callable[[Connection, int, tuple[int, ...]], set[int]] | None = None
