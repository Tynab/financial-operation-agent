from __future__ import annotations

import hashlib
import secrets
import threading
import time
from collections import defaultdict, deque
from datetime import UTC, datetime, timedelta

import jwt

LEGACY_ITERATIONS = 120_000
ALGORITHM = "HS256"


def hash_password(password: str, iterations: int) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), iterations).hex()
    return f"pbkdf2_sha256${iterations}${salt}${digest}"


def verify_password(password: str, stored: str) -> bool:
    """Check a password against both the current and the original ``salt$digest`` format."""
    try:
        parts = stored.split("$")
        if len(parts) == 4 and parts[0] == "pbkdf2_sha256":
            iterations, salt, digest = int(parts[1]), parts[2], parts[3]
        elif len(parts) == 2:
            iterations, (salt, digest) = LEGACY_ITERATIONS, parts
        else:
            return False
    except ValueError:
        return False
    candidate = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), iterations).hex()
    return secrets.compare_digest(candidate, digest)


def issue_token(user_id: int, email: str, role: str, secret: str, ttl_hours: int) -> str:
    now = datetime.now(UTC)
    payload = {"sub": str(user_id), "email": email, "role": role, "iat": now, "exp": now + timedelta(hours=ttl_hours)}
    return jwt.encode(payload, secret, algorithm=ALGORITHM)


def decode_token(token: str, secret: str) -> int | None:
    try:
        payload = jwt.decode(token, secret, algorithms=[ALGORITHM], options={"require": ["exp", "sub"]})
        return int(payload["sub"])
    except (jwt.PyJWTError, KeyError, ValueError, TypeError):
        return None


class LoginRateLimiter:
    """Counts failed logins per (client IP, email) in a sliding window.

    In-memory, so it protects a single API process. Run one worker, or move
    the counters to Redis, before scaling out horizontally.
    """

    def __init__(self, max_attempts: int, window_seconds: int) -> None:
        self.max_attempts = max_attempts
        self.window_seconds = window_seconds
        self._failures: dict[tuple[str, str], deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def _prune(self, key: tuple[str, str], now: float) -> deque[float]:
        bucket = self._failures[key]
        while bucket and now - bucket[0] > self.window_seconds:
            bucket.popleft()
        if not bucket:
            self._failures.pop(key, None)
        return bucket

    def retry_after(self, ip: str, email: str) -> int:
        """Seconds until the next attempt is allowed, or 0 when not blocked."""
        key, now = (ip, email), time.monotonic()
        with self._lock:
            bucket = self._prune(key, now)
            if len(bucket) < self.max_attempts:
                return 0
            return max(1, int(self.window_seconds - (now - bucket[0])) + 1)

    def record_failure(self, ip: str, email: str) -> None:
        with self._lock:
            self._failures[(ip, email)].append(time.monotonic())

    def reset(self, ip: str, email: str) -> None:
        with self._lock:
            self._failures.pop((ip, email), None)
