"""Single-password login with a signed, expiring session cookie."""

import base64
import binascii
import hashlib
import hmac
import secrets
import time
from collections import deque

SESSION_COOKIE = "autotorrent_session"
ALGORITHM = "pbkdf2_sha256"
MIN_ITERATIONS = 100_000
DEFAULT_ITERATIONS = 600_000


def _encode(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).decode().rstrip("=")


def _decode(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def hash_password(password: str, iterations: int = DEFAULT_ITERATIONS) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, iterations)
    return f"{ALGORITHM}${iterations}${_encode(salt)}${_encode(digest)}"


class PasswordVerifier:
    """Parses the stored hash up front, so a bad value stops startup, not login."""

    def __init__(self, encoded: str) -> None:
        try:
            algorithm, iterations, salt, digest = encoded.split("$")
            self._iterations = int(iterations)
            self._salt = _decode(salt)
            self._digest = _decode(digest)
        except (ValueError, binascii.Error) as exc:
            raise ValueError(
                "Password hash must look like pbkdf2_sha256$iterations$salt$digest. "
                "In .env, wrap it in single quotes so the $ signs are kept."
            ) from exc
        if algorithm != ALGORITHM or self._iterations < MIN_ITERATIONS or not self._digest:
            raise ValueError("Unsupported password hash")

    def verify(self, password: str) -> bool:
        actual = hashlib.pbkdf2_hmac("sha256", password.encode(), self._salt, self._iterations)
        return hmac.compare_digest(actual, self._digest)


class SessionSigner:
    def __init__(self, secret: str, ttl_seconds: int) -> None:
        self._secret = secret.encode()
        self.ttl_seconds = ttl_seconds

    def _signature(self, payload: str) -> str:
        return _encode(hmac.new(self._secret, payload.encode(), hashlib.sha256).digest())

    def issue(self) -> str:
        payload = str(int(time.time()))
        return f"{payload}.{self._signature(payload)}"

    def is_valid(self, value: str | None) -> bool:
        if not value:
            return False
        payload, _, signature = value.rpartition(".")
        # Compared as bytes: compare_digest rejects non-ASCII strings.
        if not hmac.compare_digest(self._signature(payload).encode(), signature.encode()):
            return False
        return payload.isdigit() and 0 <= time.time() - int(payload) < self.ttl_seconds


class LoginLimiter:
    """Limits failed logins per client. Entries are dropped once they expire."""

    def __init__(self, limit: int = 10, window_seconds: float = 900) -> None:
        self._limit = limit
        self._window = window_seconds
        self._failures: dict[str, deque[float]] = {}

    def _prune(self) -> None:
        cutoff = time.monotonic() - self._window
        for client, failures in list(self._failures.items()):
            while failures and failures[0] < cutoff:
                failures.popleft()
            if not failures:
                del self._failures[client]

    def allowed(self, client: str) -> bool:
        self._prune()
        return len(self._failures.get(client, ())) < self._limit

    def record_failure(self, client: str) -> None:
        self._failures.setdefault(client, deque()).append(time.monotonic())

    def reset(self, client: str) -> None:
        self._failures.pop(client, None)
