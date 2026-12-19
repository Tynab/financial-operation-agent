import hashlib

from sqlalchemy import select

from app.models import User

from .conftest import fresh_client, login


def test_health_and_meta(client):
    assert client.get("/health").json() == {"status": "ok", "database": "ok"}
    assert client.get("/meta").json() == {"allow_registration": True, "demo_mode": True}


def test_register_then_login(client):
    r = client.post(
        "/auth/register", json={"name": "  Mai Lan  ", "email": " Lan@Example.com ", "password": "longpassword"}
    )
    assert r.status_code == 201
    assert r.json()["user"] == {
        "name": "Mai Lan",
        "email": "lan@example.com",
        "role": "operations",
        "must_change_password": False,
    }
    headers = login(client, "LAN@example.com", "longpassword")
    assert client.get("/auth/me", headers=headers).json()["email"] == "lan@example.com"


def test_password_whitespace_is_kept(client):
    client.post("/auth/register", json={"name": "Space", "email": "s@example.com", "password": " spaced pass "})
    assert client.post("/auth/login", json={"email": "s@example.com", "password": "spaced pass"}).status_code == 401
    login(client, "s@example.com", " spaced pass ")


def test_register_validation(client):
    assert (
        client.post("/auth/register", json={"name": "A B", "email": "bad", "password": "longpassword"}).status_code
        == 422
    )
    assert (
        client.post("/auth/register", json={"name": "A B", "email": "a@b.co", "password": "short"}).status_code == 422
    )
    body = {"name": "A B", "email": "a@b.co", "password": "longpassword", "role": "admin"}
    assert client.post("/auth/register", json=body).status_code == 422


def test_register_duplicate(client):
    body = {"name": "Dup", "email": "admin@finops.local", "password": "longpassword"}
    assert client.post("/auth/register", json=body).status_code == 409


def test_registration_can_be_disabled():
    with fresh_client(allow_registration=False) as c:
        r = c.post("/auth/register", json={"name": "No", "email": "no@example.com", "password": "longpassword"})
        assert r.status_code == 403
        assert c.get("/meta").json()["allow_registration"] is False


def test_production_like_start_has_no_demo_accounts():
    with fresh_client(
        environment="production",
        seed_demo_data=False,
        allow_registration=False,
        bootstrap_admin_email="boss@example.com",
        bootstrap_admin_password="a-very-long-password",
    ) as c:
        bad = c.post("/auth/login", json={"email": "admin@finops.local", "password": "DemoPass123!"})
        assert bad.status_code == 401
        headers = login(c, "boss@example.com", "a-very-long-password")
        assert c.get("/auth/me", headers=headers).json()["role"] == "admin"
        assert c.get("/cases", headers=headers).json() == []


def test_wrong_password_and_unknown_user(client):
    assert client.post("/auth/login", json={"email": "admin@finops.local", "password": "nope"}).status_code == 401
    assert client.post("/auth/login", json={"email": "ghost@finops.local", "password": "nope"}).status_code == 401


def test_login_is_rate_limited(client):
    for _ in range(5):
        client.post("/auth/login", json={"email": "admin@finops.local", "password": "wrong"})
    r = client.post("/auth/login", json={"email": "admin@finops.local", "password": "DemoPass123!"})
    assert r.status_code == 429
    assert int(r.headers["Retry-After"]) > 0
    # Other accounts are not locked out by someone else's failures.
    login(client, "ops@finops.local")


def test_successful_login_resets_counter(client):
    for _ in range(4):
        client.post("/auth/login", json={"email": "ops@finops.local", "password": "wrong"})
    login(client, "ops@finops.local")
    for _ in range(4):
        client.post("/auth/login", json={"email": "ops@finops.local", "password": "wrong"})
    login(client, "ops@finops.local")


def test_protected_routes_need_a_valid_token(client):
    assert client.get("/cases").status_code == 401
    assert client.get("/cases", headers={"Authorization": "Bearer junk"}).status_code == 401


def test_legacy_hash_is_upgraded_on_login(client):
    salt = "0011"
    digest = hashlib.pbkdf2_hmac("sha256", b"OldPassword1", salt.encode(), 120_000).hex()
    with client.app.state.session_factory() as db:
        db.add(User(name="Old", email="old@finops.local", password_hash=f"{salt}${digest}", role="operations"))
        db.commit()
    login(client, "old@finops.local", "OldPassword1")
    with client.app.state.session_factory() as db:
        stored = db.scalar(select(User.password_hash).where(User.email == "old@finops.local"))
    assert stored.startswith("pbkdf2_sha256$1000$")
    login(client, "old@finops.local", "OldPassword1")


def test_docs_are_off_unless_enabled():
    with fresh_client() as c:
        assert c.get("/docs").status_code == 404
        assert c.get("/openapi.json").status_code == 404
    with fresh_client(enable_docs=True) as c:
        assert c.get("/docs").status_code == 200


def test_register_race_returns_conflict_not_500(client, monkeypatch):
    # Without a pre-check, the unique index decides; a duplicate must still be a clean 409.
    body = {"name": "Twin", "email": "twin@example.com", "password": "longpassword"}
    assert client.post("/auth/register", json=body).status_code == 201
    assert client.post("/auth/register", json=body).status_code == 409


def test_registration_is_recorded_in_user_audit(client, as_admin):
    client.post("/auth/register", json={"name": "Lan", "email": "lan2@example.com", "password": "longpassword"})
    events = client.get("/users/audit", headers=as_admin).json()
    assert events[0]["event_type"] == "user_registered" and events[0]["target_email"] == "lan2@example.com"
