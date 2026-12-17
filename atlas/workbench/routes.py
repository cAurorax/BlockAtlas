"""Register the workbench and its chat and confirmation endpoints."""

from collections.abc import Callable

from fastapi import Depends, FastAPI

from atlas.ai import settings as ai_settings
from atlas.ai.conversations import storage as ai_conversations
from atlas.ai.tools import plans as assistant_plans
from atlas.packs import service as pack_service
from atlas.packs.drafts import draft
from backend.database.connection import Database

from . import threads as workbench_threads
from .actions import apply_action
from .models import Action


def register_workbench_routes(app: FastAPI, db: Database, current: Callable) -> None:
    user_dependency = Depends(current)

    @app.get("/api/pack")
    def pack(u=user_dependency):
        with db.connect() as c:
            c.execute("BEGIN")
            conversation, _ = ai_conversations.load(c, u["id"])
            snapshot = pack_service.with_diff(draft(c, u))
        return snapshot | conversation | {
            "online": ai_settings.player_config(db, "text", u["id"]).enabled
        }

    @app.post("/api/pack/action")
    def action(b: Action, u=user_dependency):
        return apply_action(app, db, b, u)

    workbench_threads.install(app, db, current, action, Action)
    assistant_plans.install(app, db, current, draft)
