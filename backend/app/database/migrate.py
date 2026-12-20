"""
app/database/migrate.py
Run Alembic programmatically (used on start-up when AUTO_MIGRATE=true, by the CLI and by tests).

    alembic upgrade head          # from backend/, same thing by hand
    alembic revision --autogenerate -m "add column x"   # after changing models.py
"""
import logging
from pathlib import Path

from alembic import command
from alembic.config import Config

from app.config import BACKEND_DIR, settings

log = logging.getLogger(__name__)


def alembic_config() -> Config:
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
    cfg.set_main_option("sqlalchemy.url", settings.db_url.replace("%", "%%"))
    cfg.attributes["configure_logger"] = False
    return cfg


def upgrade_to_head():
    if settings.is_sqlite:
        Path(settings.data_dir).mkdir(parents=True, exist_ok=True)
    command.upgrade(alembic_config(), "head")
    log.info("Database schema is up to date (%s)", settings.db_url.split("@")[-1])


def current_revision() -> str | None:
    from alembic.runtime.migration import MigrationContext
    from app.database.connection import engine
    with engine.connect() as conn:
        return MigrationContext.configure(conn).get_current_revision()
