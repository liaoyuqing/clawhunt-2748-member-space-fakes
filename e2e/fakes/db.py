"""Engine and session wiring shared by the API and the Alembic environment."""

from __future__ import annotations

from contextlib import contextmanager
from typing import Iterator

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

_engine: Engine | None = None
_session_factory: sessionmaker[Session] | None = None


def init_engine(url: str, schema: str = "") -> None:
    """Create the process-wide engine once; schema is applied via search_path."""
    global _engine, _session_factory
    if _engine is not None:
        return
    connect_args: dict[str, str] = {}
    if schema:
        connect_args["options"] = "-csearch_path=" + schema + ",public"
    _engine = create_engine(url, pool_pre_ping=True, connect_args=connect_args)
    _session_factory = sessionmaker(
        bind=_engine, expire_on_commit=False, autoflush=False
    )


def get_engine() -> Engine:
    if _engine is None:
        raise RuntimeError("database engine is not initialised")
    return _engine


def get_session_factory() -> sessionmaker[Session]:
    if _session_factory is None:
        raise RuntimeError("database engine is not initialised")
    return _session_factory


def get_db() -> Iterator[Session]:
    """FastAPI dependency: one transaction per request, committed on success."""
    session = get_session_factory()()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


@contextmanager
def session_scope() -> Iterator[Session]:
    """Session for middleware / startup code outside the request dependency graph."""
    session = get_session_factory()()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def dispose() -> None:
    global _engine, _session_factory
    if _engine is not None:
        _engine.dispose()
    _engine = None
    _session_factory = None
