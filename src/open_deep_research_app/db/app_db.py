import sqlite3
from pathlib import Path

from open_deep_research_app.storage.paths import get_app_db_path


def get_connection(db_path: Path | None = None) -> sqlite3.Connection:
    path = db_path or get_app_db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_app_db() -> None:
    from open_deep_research_app.db.migrations import run_migrations

    run_migrations()


def get_schema_version() -> str | None:
    with get_connection() as conn:
        row = conn.execute(
            "SELECT value FROM app_metadata WHERE key = 'schema_version'"
        ).fetchone()
        return row["value"] if row else None
