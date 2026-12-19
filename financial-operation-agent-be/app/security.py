from __future__ import annotations

import hashlib
import secrets
import threading
import time
from collections import deque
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


def issue_token(user_id: int, email: str, role: str, token_version: int, secret: str, ttl_hours: int) -> str:
    now = datetime.now(UTC)
    payload = {
        "sub": str(user_id),
        "email": email,
        "role": role,
        "tv": token_version,
        "iat": now,
        "exp": now + timedelta(hours=ttl_hours),
    }
    return jwt.encode(payload, secret, algorithm=ALGORITHM)


def decode_token(token: str, secret: str) -> tuple[int, int] | None:
    """Return (user id, token version), or None for an invalid or expired token."""
    try:
        payload = jwt.decode(token, secret, algorithms=[ALGORITHM], options={"require": ["exp", "sub"]})
        return int(payload["sub"]), int(payload.get("tv", 0))
    except (jwt.PyJWTError, KeyError, ValueError, TypeError):
        return None


class LoginRateLimiter:
    """Limits sign-in attempts in a sliding window, before any password hashing happens.

    Three counters are kept: per (client IP, email), per email across all IPs and per IP
    across all emails, so neither parallel requests nor password spraying get around it.
    An attempt is reserved atomically *before* the password check and released again
    when the sign-in succeeds.

    In-memory, so it protects a single API process. Run one worker, or move the
    counters to Redis, before scaling out.
    """

    def __init__(
        self,
        max_attempts: int,
        window_seconds: int,
        per_email_factor: int = 4,
        per_ip_factor: int = 10,
        max_keys: int = 50_000,
    ) -> None:
        self.window_seconds = window_seconds
        self.limits = {
            "pair": max_attempts,
            "email": max_attempts * per_email_factor,
            "ip": max_attempts * per_ip_factor,
        }
        self.max_keys = max_keys
        self._buckets: dict[tuple[str, ...], deque[float]] = {}
        self._lock = threading.Lock()

    @staticmethod
    def _keys(ip: str, email: str) -> dict[str, tuple[str, ...]]:
        return {"pair": ("pair", ip, email), "email": ("email", email), "ip": ("ip", ip)}

    def _bucket(self, key: tuple[str, ...], now: float) -> deque[float]:
        bucket = self._buckets.get(key)
        if bucket is None:
            bucket = self._buckets[key] = deque()
        while bucket and now - bucket[0] > self.window_seconds:
            bucket.popleft()
        return bucket

    def _evict(self, now: float) -> None:
        if len(self._buckets) <= self.max_keys:
            return
        for key in [k for k, b in self._buckets.items() if not b or now - b[-1] > self.window_seconds]:
            del self._buckets[key]
        while len(self._buckets) > self.max_keys:
            # Dicts keep insertion order: drop the oldest keys first.
            del self._buckets[next(iter(self._buckets))]

    def acquire(self, ip: str, email: str) -> int:
        """Reserve one attempt. Returns 0 when allowed, otherwise seconds to wait."""
        now = time.monotonic()
        with self._lock:
            self._evict(now)
            buckets = {kind: self._bucket(key, now) for kind, key in self._keys(ip, email).items()}
            wait = 0
            for kind, bucket in buckets.items():
                if len(bucket) >= self.limits[kind]:
                    wait = max(wait, int(self.window_seconds - (now - bucket[0])) + 1)
            if wait:
                return wait
            for bucket in buckets.values():
                bucket.append(now)
            return 0

    def succeeded(self, ip: str, email: str) -> None:
        """Forget this pair's failures and give back the attempt reserved for this sign-in."""
        with self._lock:
            keys = self._keys(ip, email)
            self._buckets.pop(keys["pair"], None)
            for kind in ("email", "ip"):
                bucket = self._buckets.get(keys[kind])
                if bucket:
                    bucket.pop()
