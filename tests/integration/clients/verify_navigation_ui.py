"""Check account navigation, reduced motion and cache upgrades in disposable apps."""
from tests.support.browser import run_browser

if __name__ == "__main__":
    for script in ("clients/quiet.cjs", "clients/account-nav.cjs", "clients/ui-cache.cjs"):
        run_browser(script)
