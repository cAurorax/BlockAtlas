"""Capture the player viewport through the brand without sharing a desktop."""

from tests.integration.ai.verify_assistant_ui import fixture
from tests.support.browser import run_browser

if __name__ == "__main__":
    run_browser("ai/page-snapshot.cjs", prepare=fixture)
