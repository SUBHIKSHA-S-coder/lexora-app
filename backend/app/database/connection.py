"""
app/database/connection.py
Engine, sessions and transactions. Works unchanged on SQLite and PostgreSQL:
only DATABASE_URL changes. SQLite-specific PRAGMAs are applied only to SQLite.
"""
import logging
from contextlib import contextmanager

from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker

from app.config import settings

log = logging.getLogger(__name__)


def _make_engine(url: str):
    kwargs: dict = {"echo": settings.db_echo, "pool_pre_ping": True, "future": True}
    if url.startswith("sqlite"):
        settings.data_dir.mkdir(parents=True, exist_ok=True)
        kwargs["connect_args"] = {"check_same_thread": False, "timeout": 30}
    else:
        kwargs.update(pool_size=10, max_overflow=20)
    eng = create_engine(url, **kwargs)
    if url.startswith("sqlite"):
        @event.listens_for(eng, "connect")
        def _sqlite_pragmas(dbapi_conn, _record):
            cur = dbapi_conn.cursor()
            cur.execute("PRAGMA foreign_keys=ON")         # enforce relationships
            cur.execute("PRAGMA journal_mode=WAL")        # readers don't block the workflow writer
            cur.execute("PRAGMA synchronous=NORMAL")      # durable with WAL, much faster than FULL
            cur.execute("PRAGMA busy_timeout=30000")
            cur.close()
    return eng


engine = _make_engine(settings.db_url)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False, class_=Session)


def get_db():
    """FastAPI dependency: one session per request; rolled back if the request fails."""
    db = SessionLocal()
    try:
        yield db
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


@contextmanager
def session_scope():
    """For background work and scripts: commit on success, roll back on any error."""
    db = SessionLocal()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def init_db():
    """Bring the schema to the latest migration (Alembic). Never uses create_all in the app."""
    from app.database.migrate import upgrade_to_head
    upgrade_to_head()
