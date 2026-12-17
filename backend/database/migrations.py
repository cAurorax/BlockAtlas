"""Small ordered SQL migrations shared by the cloud and desktop databases."""

import sqlite3
from contextlib import contextmanager
from time import monotonic, sleep


def enable_wal(connection: sqlite3.Connection) -> None:
    """Enable WAL before migrations, tolerating another process doing the same.

    A journal mode change upgrades a reader lock. SQLite can report BUSY
    immediately during this upgrade even with a nonzero connection timeout.
    Only retry that setup operation, never a running application transaction.
    """
    if connection.in_transaction:
        raise RuntimeError("Set journal mode before starting a transaction")
    deadline = monotonic() + 3
    delay = 0.01
    while True:
        try:
            connection.execute("PRAGMA journal_mode=WAL").fetchone()
            return
        except sqlite3.OperationalError as exc:
            code = getattr(exc, "sqlite_errorcode", 0) & 0xFF
            if code not in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED) or monotonic() >= deadline:
                raise
            sleep(delay)
            delay = min(0.2, delay * 2)


@contextmanager
def migration(connection, component, version):
    """Serialize startup across processes. Never use executescript inside this block."""
    if connection.in_transaction:
        raise RuntimeError("Migrations must run before request transactions")
    connection.execute("BEGIN IMMEDIATE")
    try:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS schema_versions(
                component TEXT NOT NULL, version INTEGER NOT NULL,
                applied_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY(component, version))
        """)
        latest = connection.execute(
            "SELECT COALESCE(MAX(version),0) FROM schema_versions WHERE component=?", (component,)
        ).fetchone()[0]
        if latest < version - 1:
            raise RuntimeError(f"Missing {component} migration before {version}")
        yield latest < version
        if latest < version:
            connection.execute(
                "INSERT INTO schema_versions(component,version) VALUES (?,?)", (component, version)
            )
        connection.commit()
    except BaseException:
        connection.rollback()
        raise


def schema(connection, component, version, sql):
    """Apply a script atomically without sqlite3.executescript's implicit commit."""
    with migration(connection, component, version) as apply:
        if not apply:
            return
        statement = ""
        for char in sql:
            statement += char
            if char == ";" and sqlite3.complete_statement(statement):
                connection.execute(statement)
                statement = ""
        if statement.strip():
            raise ValueError("Unterminated schema statement")
