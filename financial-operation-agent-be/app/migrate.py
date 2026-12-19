"""Database migrations.

``python -m app.migrate`` brings the database at ``DATABASE_URL`` to the latest
schema. Databases created before migrations existed (by ``create_all``) are
detected and stamped with the revision they match before upgrading.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, inspect

from .db import build_engine

logger = logging.getLogger("finops.migrate")
MIGRATIONS_DIR = Path(__file__).parent / "migrations"


def _config(connection) -> Config:
    cfg = Config()
    cfg.set_main_option("script_location", str(MIGRATIONS_DIR))
    cfg.attributes["connection"] = connection
    return cfg


def detect_unversioned_revision(engine: Engine) -> str | None:
    """Revision matching a database that has tables but no alembic_version."""
    tables = set(inspect(engine).get_table_names())
    if "alembic_version" in tables or "cases" not in tables:
        return None
    case_columns = {c["name"] for c in inspect(engine).get_columns("cases")}
    user_columns = {c["name"] for c in inspect(engine).get_columns("users")}
    if "token_version" in user_columns:
        return "0003"
    if "version" in case_columns:
        return "0002"
    return "0001"


def upgrade(engine: Engine, revision: str = "head") -> None:
    legacy = detect_unversioned_revision(engine)
    with engine.begin() as connection:
        cfg = _config(connection)
        if legacy:
            logger.info("Existing schema without migration history; stamping revision %s", legacy)
            command.stamp(cfg, legacy)
        command.upgrade(cfg, revision)


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    url = os.getenv("DATABASE_URL")
    if not url:
        raise SystemExit("Set DATABASE_URL")
    engine = build_engine(url)
    try:
        upgrade(engine)
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
