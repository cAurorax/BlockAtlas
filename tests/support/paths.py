"""Stable paths shared by the Python verification suites."""

from pathlib import Path

TESTS = Path(__file__).resolve().parents[1]
ROOT = TESTS.parent
BROWSER = TESTS / "browser"
