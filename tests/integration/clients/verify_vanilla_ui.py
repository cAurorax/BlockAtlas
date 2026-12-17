"""Exercise the player, WeChat page logic and AI streaming on one disposable server.

The database, session checks, tool parser, ranking, NDJSON transport and pack
operations are real. Only the model and outside catalog calls are stand-ins.
"""
from tests.support.assistant_fixture import fixture
from tests.support.browser import run_browser

if __name__ == "__main__":
    run_browser("clients/vanilla.cjs", prepare=fixture)
