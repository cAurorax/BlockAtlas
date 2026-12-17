"""Exercise post image browsing on an isolated local service in headless Edge."""

from tests.support.browser import run_browser

if __name__ == "__main__":
    run_browser("community/photos.cjs")
