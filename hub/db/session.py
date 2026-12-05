"""Database engine and session factory (the only place engines are created)."""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from hub.config import Settings, get_settings

logger = logging.getLogger(__name__)

_engine: Engine | None = None
_SessionLocal: sessionmaker[Session] | None = None


def make_engine(database_url: str) -> Engine:
    """Create an engine. SQLite gets a shared connection and foreign-key enforcement."""
    if "sqlite" not in database_url:
        return create_engine(database_url, pool_pre_ping=True)

    engine = create_engine(
        database_url,
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def _enable_foreign_keys(dbapi_conn: Any, _: Any) -> None:
        cursor = dbapi_conn.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    return engine


def _get_engine(settings: Settings | None = None) -> Engine:
    global _engine
    if _engine is None:
        _engine = make_engine((settings or get_settings()).database_url)
    return _engine


def get_session_factory(settings: Settings | None = None) -> sessionmaker[Session]:
    global _SessionLocal
    if _SessionLocal is None:
        _SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=_get_engine(settings))
    return _SessionLocal


def get_db(settings: Settings | None = None) -> Session:
    """Return a new Session. Caller is responsible for closing."""
    return get_session_factory(settings)()


def reset_engine() -> None:
    """Reset engine and session factory (used in tests)."""
    global _engine, _SessionLocal
    _engine = None
    _SessionLocal = None


def upgrade_schema(engine: Engine) -> None:
    """Apply small, repeatable upgrades that create_all cannot do on an existing database.

    MySQL stores the risk column as an ENUM, so the new 'high' value must be added to it.
    Running this on every start is safe: it changes nothing once the column is up to date.
    """
    if engine.dialect.name != "mysql":
        return
    try:
        with engine.begin() as conn:
            conn.execute(
                text("ALTER TABLE commands MODIFY risk ENUM('safe','medium','high') NOT NULL")
            )
    except Exception:
        logger.exception("Could not upgrade the commands.risk column")
