"""Loopback HTTP server shared by browser and split-mode regression tests."""

import threading
import time
from contextlib import contextmanager

import uvicorn


@contextmanager
def serve(app):
    config = uvicorn.Config(
        app,
        host="127.0.0.1",
        port=0,
        log_level="error",
        loop="asyncio:SelectorEventLoop",
        timeout_graceful_shutdown=3,
    )
    with config.bind_socket() as sock:
        server = uvicorn.Server(config)
        thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        try:
            deadline = time.monotonic() + 10
            while not server.started:
                if not thread.is_alive() or time.monotonic() >= deadline:
                    raise RuntimeError("Test service failed to start")
                time.sleep(0.02)
            yield "http://127.0.0.1:" + str(sock.getsockname()[1])
        finally:
            server.should_exit = True
            thread.join(timeout=5)
            if thread.is_alive():
                server.force_exit = True
                thread.join(timeout=2)
            if thread.is_alive():
                raise RuntimeError("Test server failed to stop")


def ok(response):
    assert response.is_success, (response.request.url.path, response.status_code, response.text[:150])
    return response.json()
