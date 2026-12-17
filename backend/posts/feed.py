"""Query visible post IDs, rank them, then hydrate only the requested cards."""

import json
from array import array
from collections import OrderedDict
from datetime import UTC, date, datetime, time, timedelta, timezone
from heapq import heappop, heappush
from itertools import islice
from secrets import token_urlsafe
from threading import Lock
from time import monotonic

from fastapi import HTTPException


def feed_bounds(start: date | None, end: date | None) -> tuple[str | None, str | None]:
    """Convert inclusive UTC+8 calendar days to a half-open UTC timestamp range."""

    def midnight(day: date) -> str:
        local = datetime.combine(day, time.min, timezone(timedelta(hours=8)))
        return local.astimezone(UTC).isoformat(timespec="seconds")

    # Avoid stepping outside Python's calendar for an open-ended filter.
    first = midnight(start) if start and start > date.min else None
    stop = midnight(end + timedelta(days=1)) if end and end < date.max else None
    return first, stop


def initialize(con):
    for statement in (
        "CREATE INDEX IF NOT EXISTS feed_author_date ON posts(user_id,created_at)",
        "CREATE INDEX IF NOT EXISTS feed_media ON media(post_id,kind)",
        "CREATE INDEX IF NOT EXISTS feed_comments ON comments(user_id,post_id)",
        "CREATE INDEX IF NOT EXISTS feed_ratings ON ratings(user_id,post_id,score)",
        "CREATE INDEX IF NOT EXISTS feed_received ON friends(receiver,status,requester)",
    ):
        con.execute(statement)


# Both the candidate list and the history use the same visibility policy.
# The reverse lookup is needed when the viewer accepted a friend request.
_CONTACTS = """
WITH contacts AS (
    SELECT receiver AS id FROM friends WHERE requester=? AND status='accepted'
    UNION ALL SELECT requester FROM friends WHERE receiver=? AND status='accepted'
)
"""
_FRIEND = "p.user_id IN (SELECT id FROM contacts)"
_VISIBLE = f"""(p.user_id=? OR (p.hidden=0 AND
    (p.visibility='public' OR (p.visibility='friends' AND {_FRIEND}))))"""


def _profile(con, uid, visibility, viewer):
    """Aggregate signals only for accessible posts with actual interactions."""
    # CROSS JOIN fixes loop order in SQLite. Starting with the small history
    # avoids an index scan over every tag just to satisfy GROUP BY t.name.
    signals = (
        _CONTACTS
        + f""",
        signals AS (
            SELECT post_id,1 weight FROM post_views WHERE user_id=?
            UNION ALL SELECT post_id,2 FROM visible_comments WHERE user_id=? GROUP BY post_id
            UNION ALL SELECT post_id,2*(score-3) FROM ratings WHERE user_id=?
        ),
        history AS (
            SELECT p.id,p.user_id,sum(weight) affinity FROM signals
            JOIN posts p ON p.id=signals.post_id
            WHERE p.user_id<>? AND {visibility} GROUP BY p.id
        )
        SELECT 0,user_id,sum(affinity) FROM history GROUP BY user_id
        UNION ALL
        SELECT 1,t.name,sum(h.affinity) FROM history h CROSS JOIN tags t WHERE t.post_id=h.id GROUP BY t.name
    """
    )
    authors, tags = {}, {}
    for is_tag, key, weight in con.execute(signals, (uid,) * 6 + viewer):
        (tags if is_tag else authors)[key] = weight
    return authors, tags


# Each result moves at most 24 score units either way. Two candidates more
# than 48 chronological positions apart can never overtake each other.
_SHIFT = 3 * 8
_MARGIN = 2 * _SHIFT


def recommend(rows, authors, interests):
    """Emit the exact stable ranking with at most 49 candidates in the heap."""
    queue = []
    for index, (pid, author, viewed, names) in enumerate(rows):
        affinity = authors.get(author, 0) - 3 * viewed
        if names != "[]":
            affinity += sum(interests.get(name, 0) for name in json.loads(names))
        score = index - 3 * max(-8, min(8, affinity))
        heappush(queue, (score, index, pid))
        # No unseen item can precede an entry at this score, including ties.
        while queue and queue[0][0] <= index + 1 - _SHIFT:
            yield heappop(queue)[2]
    while queue:
        yield heappop(queue)[2]


class FeedQuery:
    """A single read transaction covers both visibility and serialization."""

    def __init__(self, con, user, scope, where, params, order, recommended):
        self.con, self.uid = con, user["id"]
        self.visibility, self.viewer = ("1", ()) if user["role"] == "admin" else (_VISIBLE, (self.uid,))
        self.where = f"{self.visibility} AND {where}"
        if scope == "friends":
            self.where += " AND " + _FRIEND
        self.params = (self.uid, self.uid) + self.viewer + tuple(params)
        self.order, self.recommended = order, recommended

    def ids(self, offset=0, size=None):
        if not self.recommended:
            rows = self.con.execute(
                _CONTACTS
                + f"SELECT p.id FROM posts p WHERE {self.where} ORDER BY {self.order} LIMIT ? OFFSET ?",
                self.params + (-1 if size is None else size, offset),
            )
            return (row[0] for row in rows)
        authors, interests = _profile(self.con, self.uid, self.visibility, self.viewer)
        start = max(0, offset - _MARGIN)
        limit = -1 if size is None else offset + size + _MARGIN - start
        rows = self.con.execute(
            _CONTACTS
            + f"""
            SELECT p.id,p.user_id,
                   EXISTS(SELECT 1 FROM post_views WHERE post_id=p.id AND user_id=?),
                   (SELECT json_group_array(name) FROM tags WHERE post_id=p.id)
            FROM posts p WHERE {self.where} ORDER BY {self.order} LIMIT ? OFFSET ?
        """,
            self.params[:2] + (self.uid,) + self.params[2:] + (limit, start),
        )
        ranked = recommend(rows, authors, interests)
        if size is None:
            return ranked
        return islice(ranked, offset - start, offset - start + size)

    def fetch(self, ids):
        if not ids:
            return []
        placeholders = ",".join("?" for _ in ids)
        return self.con.execute(
            _CONTACTS + f"SELECT p.* FROM posts p WHERE {self.where} AND p.id IN ({placeholders})",
            self.params + tuple(ids),
        )

    def page(self, page, size):
        total = self.con.execute(
            _CONTACTS + f"SELECT count(*) FROM posts p WHERE {self.where}", self.params
        ).fetchone()[0]
        start = (page - 1) * size
        if start >= total:
            return [], {"total": total}
        ids = list(self.ids(start, size))
        current = {p["id"]: p for p in self.fetch(ids)}
        return [current[pid] for pid in ids], {"total": total}


def serialize_posts(con, posts, user, links=None):
    """Hydrate one page with a constant query count, preserving its order."""
    if not posts:
        return []
    cards = {
        p["id"]: dict(
            p, tags=[], media=[], views=0, comment_count=0, rating_count=0, rating_avg=0, my_rating=0
        )
        for p in posts
    }
    ids = tuple(cards)
    marks = ",".join("?" for _ in ids)
    authors = {
        row["id"]: row
        for row in con.execute(
            f"SELECT id,nickname,username FROM users WHERE id IN ({marks})",
            tuple(p["user_id"] for p in posts),
        )
    }
    attachments = links(con, ids, viewer_id=user["id"]) if links else {}
    for pid, card in cards.items():
        author = authors[card["user_id"]]
        card.update(nickname=author["nickname"], username=author["username"])
        card.update(attachments.get(pid, {}))
    for pid, name in con.execute(
        f"SELECT post_id,name FROM tags WHERE post_id IN ({marks}) ORDER BY post_id,name", ids
    ):
        cards[pid]["tags"].append(name)
    for pid, media_id, kind, mime, size in con.execute(
        f"SELECT post_id,id,kind,mime,size FROM media WHERE post_id IN ({marks}) ORDER BY post_id,id", ids
    ):
        cards[pid]["media"].append(
            dict(id=media_id, kind=kind, mime=mime, size=size, url=f"/api/media/{media_id}")
        )
    for table, field in (("post_views", "views"), ("visible_comments", "comment_count")):
        for pid, count in con.execute(
            f"SELECT post_id,count(*) FROM {table} WHERE post_id IN ({marks}) GROUP BY post_id", ids
        ):
            cards[pid][field] = count
    for pid, count, avg, mine in con.execute(
        f"""
            SELECT post_id,count(*),avg(score),max(CASE WHEN user_id=? THEN score ELSE 0 END)
            FROM ratings WHERE post_id IN ({marks}) GROUP BY post_id""",
        (user["id"], *ids),
    ):
        cards[pid].update(rating_count=count, rating_avg=round(avg, 1), my_rating=mine)
    return list(cards.values())


class FeedOrders:
    """Freeze only identifiers. Recheck current visibility and filters on each fetch."""

    def __init__(self):
        self.orders = OrderedDict()
        self.lock = Lock()

    def page(self, uid, token, offset, size, rank, fetch):
        # Build the initial order without holding a lock over database work.
        if not token:
            ids = array("q", rank())
        now = monotonic()
        with self.lock:
            while self.orders and next(iter(self.orders.values()))[0] < now:
                self.orders.popitem(last=False)
            if token:
                entry = self.orders.get((uid, token))
                if not entry:
                    raise HTTPException(409, "广场列表已过期，请刷新")
                ids = entry[1]
            else:
                token = token_urlsafe(16)
                if len(self.orders) >= 128:
                    self.orders.popitem(last=False)
                self.orders[uid, token] = (now + 900, ids)

        batch = []
        while offset < len(ids) and len(batch) < size:
            window = ids[offset : offset + size]
            current = {p["id"]: p for p in fetch(window)}
            for key in window:
                offset += 1
                if key in current:
                    batch.append(current[key])
                    if len(batch) == size:
                        break
        return batch, {
            "snapshot": token,
            "next_offset": offset if offset < len(ids) else None,
            "total": len(ids),
        }
