"""Password hashing, random tokens, signed cookie values, and password policy."""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

SESSION_COOKIE_NAME = "partstow_session"
OIDC_STATE_COOKIE_NAME = "partstow_oidc_state"

_hasher = PasswordHasher()


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str | None, password: str) -> bool:
    if not password_hash:
        return False
    try:
        return _hasher.verify(password_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def password_needs_rehash(password_hash: str) -> bool:
    return _hasher.check_needs_rehash(password_hash)


def validate_password_policy(password: str, *, username: str | None = None) -> None:
    if not password or len(password) < 12:
        raise ValueError("Password must be at least 12 characters long")
    if len(password) > 256:
        raise ValueError("Password must be at most 256 characters long")
    if username and password.casefold() == username.casefold():
        raise ValueError("Password must not equal the username")


def generate_token(nbytes: int = 32) -> str:
    return secrets.token_urlsafe(nbytes)


def sha256_hex(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def sign_value(secret: str, purpose: str, value: str) -> str:
    message = f"{purpose}\0{value}".encode()
    digest = hmac.new(secret.encode("utf-8"), message, hashlib.sha256).digest()
    return _b64url(digest)


def sign_cookie_value(secret: str, purpose: str, value: str) -> str:
    return f"{value}.{sign_value(secret, purpose, value)}"


def unsign_cookie_value(secret: str, purpose: str, signed_value: str | None) -> str | None:
    if not signed_value or "." not in signed_value:
        return None
    value, signature = signed_value.rsplit(".", 1)
    expected = sign_value(secret, purpose, value)
    if not hmac.compare_digest(signature, expected):
        return None
    return value
