"""Community dashboard counts and manual report decisions."""

from fastapi import Depends

from .reports import install_decisions


def install(app, db, admin):
    @app.get("/api/admin/workspace")
    def workspace(u=Depends(admin)):
        with db.connect() as c:
            return {
                "pending": c.execute("SELECT count(*) FROM reports WHERE done=0").fetchone()[0],
                "plays": c.execute("SELECT count(*) FROM fieldtests").fetchone()[0],
            }

    install_decisions(app, db, admin)
