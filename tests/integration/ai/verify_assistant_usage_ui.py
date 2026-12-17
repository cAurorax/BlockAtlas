"""Seed only the isolated browser test account with 30 days of deterministic usage."""
import sqlite3
from datetime import timedelta
from unittest.mock import patch

from tests.support.browser import run_browser


def fixture(app):
    from atlas.admin.operations import _day, _owner, _player
    with app.state.db.connect() as db:
        user = db.execute("SELECT * FROM users WHERE username='bob'").fetchone()
    monitor = app.state.operations
    today = _day()
    with sqlite3.connect(monitor.path) as db:
        db.execute("UPDATE schema_versions SET applied_at=datetime('now','-30 days') WHERE component='operations' AND version=2")
    for i in range(30):
        with patch("atlas.admin.operations._day", return_value=today-timedelta(days=i)):
            for source in ("game", "app"):
                token = _player.set((_owner(user),source))
                try:
                    for j in range((i*7+3)%11+1):
                        monitor.record_ai(model="deepseek-v4.1-flash", purpose="图片识别" if source=="game" and j==1 else "对话",
                                          success=True, elapsed_ms=350, input_tokens=1200+i*20,
                                          output_tokens=190+j*11, cached_tokens=128)
                finally:
                    _player.reset(token)


if __name__=="__main__":
    run_browser("ai/assistant-usage.cjs",prepare=fixture)
