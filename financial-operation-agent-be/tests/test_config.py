import pytest

from app.config import ConfigError, Settings

STRONG = "x" * 40


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for name in [
        "ENVIRONMENT",
        "JWT_SECRET",
        "SEED_DEMO_DATA",
        "ALLOW_REGISTRATION",
        "CORS_ORIGINS",
        "BOOTSTRAP_ADMIN_EMAIL",
        "BOOTSTRAP_ADMIN_PASSWORD",
        "LOGIN_MAX_ATTEMPTS",
        "DATABASE_URL",
    ]:
        monkeypatch.delenv(name, raising=False)


def test_production_is_the_default_and_needs_a_secret():
    with pytest.raises(ConfigError, match="JWT_SECRET is required"):
        Settings.from_env()


def test_production_rejects_short_secret(monkeypatch):
    monkeypatch.setenv("JWT_SECRET", "short")
    with pytest.raises(ConfigError, match="at least"):
        Settings.from_env()


def test_test_environment_is_not_treated_as_development(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "test")
    with pytest.raises(ConfigError, match="JWT_SECRET is required"):
        Settings.from_env()


def test_production_defaults_are_closed(monkeypatch):
    monkeypatch.setenv("JWT_SECRET", STRONG)
    s = Settings.from_env()
    assert s.is_production
    assert s.seed_demo_data is False
    assert s.allow_registration is False
    assert s.auto_migrate is False and s.enable_docs is False


def test_production_refuses_demo_seed(monkeypatch):
    monkeypatch.setenv("JWT_SECRET", STRONG)
    monkeypatch.setenv("SEED_DEMO_DATA", "true")
    with pytest.raises(ConfigError, match="development"):
        Settings.from_env()


def test_production_refuses_wildcard_cors(monkeypatch):
    monkeypatch.setenv("JWT_SECRET", STRONG)
    monkeypatch.setenv("CORS_ORIGINS", "*")
    with pytest.raises(ConfigError):
        Settings.from_env()


def test_development_defaults(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "development")
    s = Settings.from_env()
    assert not s.is_production
    assert s.seed_demo_data and s.allow_registration and s.auto_migrate and s.enable_docs
    # No shared secret in the repository: each development process gets its own random one.
    assert len(s.jwt_secret) >= 32
    assert Settings.from_env().jwt_secret != s.jwt_secret


def test_cors_origins_are_parsed(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "development")
    monkeypatch.setenv("CORS_ORIGINS", "http://a.test/, http://b.test")
    assert Settings.from_env().cors_origins == ("http://a.test", "http://b.test")


def test_bootstrap_admin_needs_both_values(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "development")
    monkeypatch.setenv("BOOTSTRAP_ADMIN_EMAIL", "boss@example.com")
    with pytest.raises(ConfigError, match="both"):
        Settings.from_env()
    monkeypatch.setenv("BOOTSTRAP_ADMIN_PASSWORD", "short")
    with pytest.raises(ConfigError, match="12"):
        Settings.from_env()


def test_invalid_integer(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "development")
    monkeypatch.setenv("LOGIN_MAX_ATTEMPTS", "abc")
    with pytest.raises(ConfigError):
        Settings.from_env()
