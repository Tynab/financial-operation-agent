import hashlib
from datetime import UTC, datetime, timedelta

import jwt

from app.security import LoginRateLimiter, decode_token, hash_password, issue_token, verify_password

SECRET = "s" * 40


def test_hash_round_trip():
    stored = hash_password("correct horse", 1_000)
    assert stored.startswith("pbkdf2_sha256$1000$")
    assert verify_password("correct horse", stored)
    assert not verify_password("wrong", stored)


def test_legacy_format_still_verifies():
    salt = "abcd"
    digest = hashlib.pbkdf2_hmac("sha256", b"DemoPass123!", salt.encode(), 120_000).hex()
    assert verify_password("DemoPass123!", f"{salt}${digest}")


def test_malformed_hash_is_rejected_not_crashing():
    assert not verify_password("x", "garbage")
    assert not verify_password("x", "pbkdf2_sha256$notanumber$a$b")


def test_token_round_trip_and_tampering():
    token = issue_token(7, "a@b.c", "admin", SECRET, 1)
    assert decode_token(token, SECRET) == 7
    assert decode_token(token, "another-secret-" * 3) is None
    assert decode_token("not-a-token", SECRET) is None


def test_expired_token_is_rejected():
    past = datetime.now(UTC) - timedelta(hours=1)
    token = jwt.encode({"sub": "1", "exp": past}, SECRET, algorithm="HS256")
    assert decode_token(token, SECRET) is None


def test_token_without_exp_is_rejected():
    token = jwt.encode({"sub": "1"}, SECRET, algorithm="HS256")
    assert decode_token(token, SECRET) is None


def test_rate_limiter_blocks_and_resets():
    limiter = LoginRateLimiter(max_attempts=2, window_seconds=60)
    assert limiter.retry_after("ip", "a") == 0
    limiter.record_failure("ip", "a")
    limiter.record_failure("ip", "a")
    assert limiter.retry_after("ip", "a") > 0
    assert limiter.retry_after("ip", "other") == 0
    limiter.reset("ip", "a")
    assert limiter.retry_after("ip", "a") == 0
