"""Check a delayed resource add, assistant edit, export and undo without external services."""

import json

from tests.support.assistant_fixture import fixture as assistant
from tests.support.browser import run_browser


def fixture(app):
    from atlas.ai import settings

    assistant(app)
    project = {
        "id": "lithium",
        "slug": "lithium",
        "title": "Lithium",
        "project_type": "mod",
        "description": "Server and client optimizations",
        "body": "Lithium fixture",
        "client_side": "required",
        "categories": ["optimization"],
    }
    provider = app.state.catalog_service.provider
    provider.project_info = lambda slug: project
    provider._query_modrinth = lambda *args, **kwargs: ([project], 1)

    def remote(path):
        assert path.startswith("project/lithium"), path
        if "/version?" not in path:
            return project
        return [
            {
                "id": "release1",
                "version_number": "1.0",
                "version_type": "release",
                "dependencies": [],
                "files": [
                    {
                        "filename": "lithium.jar",
                        "url": "https://cdn.modrinth.com/lithium.jar",
                        "size": 1,
                        "hashes": {"sha1": "1" * 40, "sha512": "2" * 128},
                    }
                ],
            }
        ]

    provider._remote = remote

    def message(cfg, payload, **kwargs):
        assert "edit_pack" in {t["function"]["name"] for t in payload["tools"]}
        operations = [{"op": "add", "value": "jei"}, {"op": "lock", "value": "sodium"}]
        call = {"name": "edit_pack", "arguments": json.dumps({"operations": operations})}
        return {"tool_calls": [{"id": "pack-edit", "function": call}]}

    settings.request_message = message
    settings.request_chat = lambda *args, **kwargs: "JEI 与 Sodium"


if __name__ == "__main__":
    run_browser("packs/pack.cjs", prepare=fixture)
