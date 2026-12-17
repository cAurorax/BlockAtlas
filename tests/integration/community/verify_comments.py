"""Exercise paginated discussions against a temporary community in headless Edge/Chrome."""
from tests.support.browser import run_browser

if __name__ == "__main__":
    run_browser("community/comments.cjs")
