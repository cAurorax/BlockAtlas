"""Windows service bootstrap. Configure once, before importing atlas.server."""

import os
from pathlib import Path

HOST = "127.0.0.1"
PORT = 18283


def configure(env):
    storage = Path(env["LOCALAPPDATA"]) / "BlockAtlas" / "StudioRelease" / "data"
    env["ATLAS_DATA"] = str(storage)
    mode = "local" if env.get("ATLAS_CLOUD_URL", "").strip() else "standalone"
    env["ATLAS_MODE"] = mode
    return mode


def bootstrap():
    mode = configure(os.environ)
    from atlas.server import app

    if mode == "standalone":
        from atlas.core.demo_data import seed_demo

        seed_demo(app)

    @app.get("/release/ready", include_in_schema=False)
    def ready():
        return {"product": "BlockAtlasDesktop-v1"}

    return app


def main():
    import uvicorn

    uvicorn.run(
        bootstrap(),
        host=HOST,
        port=PORT,
        loop="asyncio",
        http="h11",
        ws="none",
        lifespan="on",
        log_config=None,
        access_log=False,
    )


if __name__ == "__main__":
    import multiprocessing

    multiprocessing.freeze_support()
    main()
