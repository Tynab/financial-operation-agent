from __future__ import annotations

import os

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.config import Settings
from app.main import DEMO_PASSWORD, create_app
from app.models import Base

TEST_SECRET = "test-secret-that-is-long-enough-0123456789"
# CI also runs the suite against PostgreSQL by setting TEST_DATABASE_URL.
DATABASE_URL = os.getenv("TEST_DATABASE_URL", "sqlite://")
if not DATABASE_URL.startswith("sqlite") and "test" not in DATABASE_URL.rsplit("/", 1)[-1]:
    raise RuntimeError("TEST_DATABASE_URL must point at a database whose name contains 'test': tests drop every table")


def make_settings(**overrides) -> Settings:
    values = dict(
        environment="test",
        database_url=DATABASE_URL,
        jwt_secret=TEST_SECRET,
        seed_demo_data=True,
        allow_registration=True,
        password_hash_iterations=1_000,
        auto_migrate=True,
    )
    values.update(overrides)
    return Settings(**values)


def wipe(engine) -> None:
    Base.metadata.drop_all(engine)
    with engine.begin() as conn:
        conn.execute(text("DROP TABLE IF EXISTS alembic_version"))


def fresh_client(**overrides) -> TestClient:
    """A TestClient on an empty database, migrated to the latest schema when it starts."""
    app = create_app(make_settings(**overrides))
    wipe(app.state.engine)
    return TestClient(app)


@pytest.fixture
def client():
    with fresh_client() as c:
        yield c


def login(client: TestClient, email: str, password: str = DEMO_PASSWORD) -> dict[str, str]:
    r = client.post("/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture
def as_admin(client):
    return login(client, "admin@finops.local")


@pytest.fixture
def as_ops(client):
    return login(client, "ops@finops.local")


@pytest.fixture
def as_analyst(client):
    return login(client, "analyst@finops.local")


@pytest.fixture
def as_approver(client):
    return login(client, "approver@finops.local")


@pytest.fixture
def as_compliance(client):
    return login(client, "compliance@finops.local")


def new_case(client: TestClient, headers: dict, **overrides) -> dict:
    body = {
        "case_type": "payment_dispute",
        "customer_name": "Pham Van Binh",
        "customer_ref": "CIF-555123",
        "transaction_id": "TXN-1234567",
        "amount": 1_000_000,
        "currency": "VND",
        "description": "Khách hàng báo giao dịch bị trừ tiền hai lần.",
    }
    body.update(overrides)
    r = client.post("/cases", json=body, headers=headers)
    assert r.status_code == 201, r.text
    return r.json()


def current_version(client: TestClient, case_id: int, headers: dict) -> int:
    return client.get(f"/cases/{case_id}", headers=headers).json()["version"]


def decide(client: TestClient, case_id: int, decision: str, headers: dict, note: str = "", version: int | None = None):
    if version is None:
        version = current_version(client, case_id, headers)
    return client.post(
        f"/cases/{case_id}/decision", json={"decision": decision, "note": note, "version": version}, headers=headers
    )
