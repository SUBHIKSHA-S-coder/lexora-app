"""Alembic environment: uses the app's settings and models metadata."""
from logging.config import fileConfig

from alembic import context
from sqlalchemy import engine_from_config, pool

from app.config import settings
from app.database import models  # noqa: F401  - registers every table on Base.metadata
from app.database.base import Base

config = context.config
if config.config_file_name and config.attributes.get("configure_logger", True):
    fileConfig(config.config_file_name)
if not config.get_main_option("sqlalchemy.url"):
    config.set_main_option("sqlalchemy.url", settings.db_url.replace("%", "%%"))

target_metadata = Base.metadata


def _opts(url: str) -> dict:
    # SQLite can't ALTER most things in place; batch mode copies the table safely.
    return {"render_as_batch": url.startswith("sqlite"), "compare_type": True}


def run_migrations_offline():
    url = config.get_main_option("sqlalchemy.url")
    context.configure(url=url, target_metadata=target_metadata, literal_binds=True, **_opts(url))
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online():
    connectable = config.attributes.get("connection") or engine_from_config(
        config.get_section(config.config_ini_section, {}), prefix="sqlalchemy.", poolclass=pool.NullPool)
    url = str(config.get_main_option("sqlalchemy.url"))

    def run(conn):
        context.configure(connection=conn, target_metadata=target_metadata, **_opts(url))
        with context.begin_transaction():
            context.run_migrations()

    if hasattr(connectable, "connect"):
        with connectable.connect() as conn:
            if url.startswith("sqlite"):
                # batch mode re-creates tables (copy, drop, rename). With foreign keys on, SQLite would delete the
                # rows that point at a dropped table (ON DELETE CASCADE). Must be set outside a transaction.
                conn.exec_driver_sql("PRAGMA foreign_keys=OFF")
                conn.commit()
            run(conn)
    else:
        run(connectable)


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
