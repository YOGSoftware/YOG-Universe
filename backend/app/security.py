"""Password and session-token primitives; no application state or secrets in code."""

from __future__ import annotations

import hashlib
import secrets
import time

from argon2 import PasswordHasher, Type
from argon2.exceptions import Argon2Error

# OWASP Argon2id baseline: 19 MiB, two iterations, one parallel lane.
_password_hasher = PasswordHasher(
    time_cost=2, memory_cost=19456, parallelism=1, hash_len=32, salt_len=16,
    type=Type.ID,
)
_dummy_hash = _password_hasher.hash(secrets.token_urlsafe(32))


def utc_now() -> int:
    return int(time.time())


def hash_password(password: str) -> str:
    if not 15 <= len(password) <= 128:
        raise ValueError("Passwords must contain 15 to 128 characters")
    return _password_hasher.hash(password)


def verify_password(password: str, encoded: str | None) -> bool:
    """Do equal-cost work for unknown users; never accept the dummy password."""
    if not isinstance(password, str) or not 1 <= len(password) <= 128:
        return False
    try:
        matched = _password_hasher.verify(encoded or _dummy_hash, password)
    except (Argon2Error, ValueError):
        return False
    return bool(encoded and matched)


def password_needs_rehash(encoded: str) -> bool:
    try:
        return _password_hasher.check_needs_rehash(encoded)
    except (Argon2Error, ValueError):
        return True


def new_token() -> str:
    """256 random bits; the plaintext is returned once to the authenticated client."""
    return "hw_" + secrets.token_urlsafe(32)


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()
