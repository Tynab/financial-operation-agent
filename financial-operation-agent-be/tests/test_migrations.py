import hashlib
from datetime import UTC, datetime

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from fastapi.testclient import TestClient
from sqlalchemy import inspect, text

from app.db import build_engine
from app.main import create_app
from app.migrate import detect_unversioned_revision, upgrade
from app.models import Base

from .conftest import DATABASE_URL, login, make_settings, wipe


@pytest.fixture
def db_url(tmp_path):
    # In-memory SQLite is private to one engine, so migration tests use a file instead.
    return f"sqlite:///{tmp_path / 'migrate.db'}" if DATABASE_URL.startswith("sqlite") else DATABASE_URL


def _engine(url):
    engine = build_engine(url)
    wipe(engine)
    return engine


def test_migrations_match_the_models(db_url):
    engine = _engine(db_url)
    upgrade(engine)
    with engine.connect() as conn:
        diffs = compare_metadata(MigrationContext.configure(conn, opts={"compare_type": True}), Base.metadata)
    assert diffs == []
    engine.dispose()


def _legacy_database(engine):
    """A database created by the very first version of the app (no migration history)."""
    upgrade(engine, "0001")
    salt = "0011"
    digest = hashlib.pbkdf2_hmac("sha256", b"OldPassword1", salt.encode(), 120_000).hex()
    now = datetime.now(UTC)
    with engine.begin() as conn:
        conn.execute(text("DROP TABLE alembic_version"))
        conn.execute(
            text(
                "INSERT INTO users (name, email, password_hash, role, created_at) "
                "VALUES ('Old Admin', 'admin@finops.local', :h, 'admin', :now)"
            ),
            {"h": f"{salt}${digest}", "now": now.isoformat()},
        )
        conn.execute(
            text(
                "INSERT INTO cases (reference, case_type, status, customer_name, customer_ref, amount, currency, "
                "description, risk_score, created_at, updated_at) VALUES ('DIS-2026-123456', 'payment_dispute', "
                "'review_required', 'Old Customer', 'CIF-1', 2850000.0, 'VND', 'Old case from v1', 72, :now, :now)"
            ),
            {"now": now.isoformat()},
        )


def test_database_from_first_version_is_upgraded_in_place(db_url):
    engine = _engine(db_url)
    _legacy_database(engine)
    assert detect_unversioned_revision(engine) == "0001"
    settings = make_settings(database_url=db_url, seed_demo_data=False)
    with TestClient(create_app(settings)) as c:
        headers = login(c, "admin@finops.local", "OldPassword1")
        cases = c.get("/cases", headers=headers).json()
        assert [(x["reference"], x["amount"], x["created_by"], x["version"]) for x in cases] == [
            ("DIS-2026-123456", 2850000.0, "legacy", 1)
        ]
    columns = {col["name"] for col in inspect(engine).get_columns("users")}
    assert {"is_active", "token_version", "must_change_password"} <= columns
    engine.dispose()


def test_database_from_create_all_era_is_stamped_not_recreated(db_url):
    engine = _engine(db_url)
    upgrade(engine, "0002")
    with engine.begin() as conn:
        conn.execute(text("DROP TABLE alembic_version"))
    assert detect_unversioned_revision(engine) == "0002"
    upgrade(engine)
    with engine.connect() as conn:
        assert conn.execute(text("SELECT version_num FROM alembic_version")).scalar() == "0003"
    assert detect_unversioned_revision(engine) is None
    engine.dispose()
