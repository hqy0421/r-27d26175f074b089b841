"""Engine and session plumbing.

SQLite is the zero-setup default; any other SQLAlchemy URL (PostgreSQL in
particular) works without code changes.

The scheduler writes check results from worker threads while requests read, so
SQLite runs in WAL mode with a busy timeout rather than failing on contention.
"""

from __future__ import annotations

from collections.abc import Iterator

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import settings

_is_sqlite = settings.database_url.startswith("sqlite")

engine: Engine = create_engine(
    settings.database_url,
    connect_args={"check_same_thread": False, "timeout": 15} if _is_sqlite else {},
    pool_pre_ping=not _is_sqlite,
    future=True,
)

SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


if _is_sqlite:

    @event.listens_for(engine, "connect")
    def _sqlite_pragmas(dbapi_connection, _record) -> None:  # noqa: ANN001
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA synchronous=NORMAL")
        cursor.execute("PRAGMA busy_timeout=15000")
        cursor.close()


def get_db() -> Iterator[Session]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db() -> None:
    from app import models  # noqa: F401  (registers mappers)
    from app.db.base import Base

    Base.metadata.create_all(bind=engine)
    _ensure_incident_columns()


# Additive columns introduced by claiming/escalation.  create_all does not
# alter an already-existing table, so older local SQLite files are upgraded in
# place.  Each statement is idempotent via the column inspector.
_INCIDENT_ADDED_COLUMNS: dict[str, str] = {
    "created_at": "DATETIME",
    "claimed_by_id": "INTEGER",
    "claimed_by_name": "VARCHAR(120)",
    "claimed_by_email": "VARCHAR(320)",
    "claimed_by_kind": "VARCHAR(16)",
    "claimed_at": "DATETIME",
    "claimed": "BOOLEAN DEFAULT 0",
    "acknowledged_by": "INTEGER",
    "acknowledged_by_name": "VARCHAR(120)",
    "acknowledged_at": "DATETIME",
    "acknowledged": "BOOLEAN DEFAULT 0",
    "escalated_at": "DATETIME",
    "last_escalated_at": "DATETIME",
    "reminded_at": "DATETIME",
    "escalation_count": "INTEGER DEFAULT 0",
    "reminder_count": "INTEGER DEFAULT 0",
    "escalated": "BOOLEAN DEFAULT 0",
    "escalation_sent": "BOOLEAN DEFAULT 0",
    "reminder_sent": "BOOLEAN DEFAULT 0",
}


def _ensure_incident_columns() -> None:
    if not _is_sqlite:
        return
    try:
        from sqlalchemy import inspect, text

        inspector = inspect(engine)
        existing = {col["name"] for col in inspector.get_columns("incidents")}
        with engine.begin() as conn:
            for name, ddl in _INCIDENT_ADDED_COLUMNS.items():
                if name not in existing:
                    conn.execute(
                        text(f"ALTER TABLE incidents ADD COLUMN {name} {ddl}")
                    )
    except Exception:  # noqa: BLE001 - migration must never block startup
        import logging

        logging.getLogger("pulsewatch.db").debug("incident column migration skipped", exc_info=True)
