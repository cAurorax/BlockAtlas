"""Exercise the player and administrator together on a disposable local service."""
import sys

from fastapi import HTTPException

from tests.support.browser import run_browser


def offline(app):
    def unavailable(*args, **kwargs):
        raise HTTPException(503, "离线测试不使用外部服务")

    app.state.catalog_service.provider._remote = unavailable

    # No DNS or outgoing connections, including model providers. On Windows,
    # asyncio uses a loopback connection for its internal socket pair.
    def guard(event, args):
        if event == "socket.connect" and args[1][0] in {"127.0.0.1", "::1"}:
            return
        if event in {"socket.connect", "socket.getaddrinfo"}:
            raise AssertionError("Unexpected outbound request in studio test")

    sys.addaudithook(guard)


if __name__ == "__main__":
    run_browser("ai/studio.cjs", prepare=offline)
