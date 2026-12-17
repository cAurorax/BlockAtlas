"""Review, cancel, apply and undo a generic version plan in the workbench."""

from tests.support.browser import run_browser


def fixture(app):
    from atlas.packs.service import save_draft

    def addon(version, requires):
        return {
            "slug": "demo-addon",
            "title": "Add-on",
            "id": "a" + version,
            "version": version,
            "required": ["demo-lib"],
            "fabric": {"id": "example", "version": version, "depends": {"base": requires}},
        }

    library = {
        "slug": "demo-lib",
        "title": "Base",
        "id": "b2",
        "version": "2",
        "fabric": {"id": "base", "version": "2"},
    }
    current = {"demo-addon": addon("1", "<2"), "demo-lib": library}
    app.state.catalog_service.provider.candidates = lambda key: (
        [addon("2", ">=2")] if key == "demo-addon" else []
    )
    with app.state.db.connect() as c:
        uid = c.execute("SELECT id FROM users WHERE username='alice'").fetchone()[0]
        save_draft(c, uid, {"mods": list(current), "locks": ["demo-lib"], "pins": current, "history": []})


if __name__ == "__main__":
    run_browser("packs/dependency-plan.cjs", prepare=fixture)
