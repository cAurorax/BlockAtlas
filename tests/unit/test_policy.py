"""The SQL feed and individual post endpoints must agree for every visibility."""

from datetime import date

import pytest
from fastapi import HTTPException

from backend.auth.security import now
from backend.core.policy import get_post, mask_words, sensitive_words
from backend.database.connection import Database
from backend.posts.feed import FeedQuery, feed_bounds


@pytest.fixture
def community(tmp_path):
    db = Database(tmp_path / "community.db")
    db.initialize()
    with db.connect() as con:
        stamp = now()
        for uid, name in enumerate(("author", "friend", "stranger", "admin"), 1):
            con.execute(
                "INSERT INTO users(id,username,nickname,password,created_at,last_active) VALUES(?,?,?,?,?,?)",
                (uid, name, name, "", stamp, stamp),
            )
        con.execute(
            "INSERT INTO friends(requester, receiver, status, created_at) VALUES(2,1,'accepted',?)", (stamp,)
        )
        con.execute(
            "INSERT INTO friends(requester, receiver, status, created_at) VALUES(1,3,'pending',?)", (stamp,)
        )
        for visibility in ("public", "friends", "private"):
            for hidden in (0, 1):
                con.execute(
                    "INSERT INTO posts(user_id,content,visibility,hidden,created_at,updated_at) VALUES(1,'x',?,?,?,?)",
                    (visibility, hidden, stamp, stamp),
                )
        yield con


@pytest.mark.parametrize(
    ("uid", "allowed"),
    [
        (1, {1, 2, 3, 4, 5, 6}),  # author
        (2, {1, 3}),  # accepted in the reverse direction
        (3, {1}),  # a pending request grants no access
        (4, {1, 2, 3, 4, 5, 6}),  # admin
    ],
)
def test_feed_matches_details(community, uid, allowed):
    viewer = {"id": uid, "role": "admin" if uid == 4 else "user"}
    feed = FeedQuery(community, viewer, "all", "1=1", [], "p.id DESC", False)
    assert set(feed.ids()) == allowed
    for pid in range(1, 7):
        if pid in allowed:
            assert get_post(community, pid, viewer)["id"] == pid
        else:
            with pytest.raises(HTTPException) as error:
                get_post(community, pid, viewer)
            assert error.value.status_code == 404


def test_admin_can_review_but_cannot_edit_as_author(community):
    with pytest.raises(HTTPException) as error:
        get_post(community, 6, {"id": 4, "role": "admin"}, owner=True)
    assert error.value.status_code == 403


def test_longest_match_and_repeated_words(community):
    community.executemany("INSERT INTO sensitive_words VALUES(?)", [("甲乙",), ("甲乙丙",)])
    assert mask_words("甲乙丙和甲乙", sensitive_words(community)) == "***和**"


def test_feed_dates_include_the_entire_last_day():
    leap_day = date(2024, 2, 29)
    assert feed_bounds(leap_day, leap_day) == (
        "2024-02-28T16:00:00+00:00",
        "2024-02-29T16:00:00+00:00",
    )
    assert feed_bounds(None, date(2025, 12, 31)) == (None, "2025-12-31T16:00:00+00:00")
    assert feed_bounds(date.min, date.max) == feed_bounds(None, None) == (None, None)
    assert feed_bounds(date.max, None)[0] == "9999-12-30T16:00:00+00:00"
    assert feed_bounds(None, date.min)[1] == "0001-01-01T16:00:00+00:00"
