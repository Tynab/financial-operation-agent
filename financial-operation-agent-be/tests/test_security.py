import hashlib
import threading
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
    token = issue_token(7, "a@b.c", "admin", 3, SECRET, 1)
    assert decode_token(token, SECRET) == (7, 3)
    assert decode_token(token, "another-secret-" * 3) is None
    assert decode_token("not-a-token", SECRET) is None


def test_expired_token_is_rejected():
    past = datetime.now(UTC) - timedelta(hours=1)
    token = jwt.encode({"sub": "1", "exp": past}, SECRET, algorithm="HS256")
    assert decode_token(token, SECRET) is None


def test_token_without_exp_is_rejected():
    token = jwt.encode({"sub": "1"}, SECRET, algorithm="HS256")
    assert decode_token(token, SECRET) is None


def test_limiter_blocks_pair_and_success_releases():
    limiter = LoginRateLimiter(max_attempts=2, window_seconds=60)
    assert limiter.acquire("ip", "a") == 0
    assert limiter.acquire("ip", "a") == 0
    assert limiter.acquire("ip", "a") > 0
    assert limiter.acquire("ip", "other") == 0
    limiter.succeeded("ip", "a")
    assert limiter.acquire("ip", "a") == 0


def test_limiter_is_atomic_under_parallel_attempts():
    limiter = LoginRateLimiter(max_attempts=5, window_seconds=60)
    results: list[int] = []
    barrier = threading.Barrier(40)

    def attempt():
        barrier.wait()
        results.append(limiter.acquire("1.2.3.4", "victim@example.com"))

    threads = [threading.Thread(target=attempt) for _ in range(40)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert results.count(0) == 5


def test_limiter_caps_password_spraying_from_one_ip():
    limiter = LoginRateLimiter(max_attempts=2, window_seconds=60, per_ip_factor=3)
    allowed = sum(limiter.acquire("9.9.9.9", f"user{i}@example.com") == 0 for i in range(20))
    assert allowed == 6
    assert limiter.acquire("8.8.8.8", "user0@example.com") == 0


def test_limiter_caps_one_email_across_many_ips():
    limiter = LoginRateLimiter(max_attempts=2, window_seconds=60, per_email_factor=3)
    allowed = sum(limiter.acquire(f"10.0.0.{i}", "target@example.com") == 0 for i in range(20))
    assert allowed == 6


def test_limiter_memory_is_bounded():
    limiter = LoginRateLimiter(max_attempts=5, window_seconds=60, per_ip_factor=10_000, max_keys=100)
    for i in range(1_000):
        limiter.acquire("1.1.1.1", f"user{i}@example.com")
    assert len(limiter._buckets) <= 103
