from __future__ import annotations

import os

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import DEMO_PASSWORD, create_app
from app.models import Base

TEST_SECRET = "test-secret-that-is-long-enough-0123456789"
# CI also runs the suite against PostgreSQL by setting TEST_DATABASE_URL.
DATABASE_URL = os.getenv("TEST_DATABASE_URL", "sqlite://")


def make_settings(**overrides) -> Settings:
    values = dict(
        environment="test",
        database_url=DATABASE_URL,
        jwt_secret=TEST_SECRET,
        seed_demo_data=True,
        allow_registration=True,
        password_hash_iterations=1_000,
    )
    values.update(overrides)
    return Settings(**values)


def fresh_client(**overrides) -> TestClient:
    """A TestClient on an empty database (tables are dropped first, for PostgreSQL runs)."""
    app = create_app(make_settings(**overrides))
    Base.metadata.drop_all(app.state.engine)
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
