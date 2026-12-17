"""Check model forms and unsupported image handling without real API keys."""
from tests.support.browser import run_browser

if __name__ == "__main__":
    run_browser("ai/model-pages.cjs")
