"""Check shell lifetimes and deep links against a disposable local database."""

from tests.support.browser import run_browser

if __name__ == "__main__":
    run_browser("clients/web-shell.cjs")
