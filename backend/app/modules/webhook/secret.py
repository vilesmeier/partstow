"""Encryption helpers for webhook signing secrets at rest."""

from __future__ import annotations

import base64
import hashlib
import secrets

from cryptography.fernet import Fernet, InvalidToken

from app.core.errors import DomainValidationError


def _fernet(secret_key: str) -> Fernet:
    digest = hashlib.sha256((secret_key + ":partstow-webhook-secret-v1").encode("utf-8")).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def generate_secret() -> str:
    return "whsec_" + secrets.token_urlsafe(32)


def encrypt_secret(secret_key: str, secret: str) -> str:
    return _fernet(secret_key).encrypt(secret.encode("utf-8")).decode("ascii")


def decrypt_secret(secret_key: str, encrypted: str) -> str:
    try:
        return _fernet(secret_key).decrypt(encrypted.encode("ascii")).decode("utf-8")
    except (InvalidToken, ValueError) as exc:
        raise DomainValidationError(
            "Webhook signing secret cannot be decrypted with the current application key",
            code="webhook_secret_unavailable",
        ) from exc
