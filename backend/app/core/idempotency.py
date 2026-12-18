"""Reusable transactional idempotency for application services."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from typing import Any, TypeVar

from pydantic import BaseModel
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.context import ServiceContext
from app.core.errors import ConflictError, DomainValidationError
from app.models import IdempotencyKey

T = TypeVar("T", bound=BaseModel)


def execute_idempotent(
    session: Session,
    ctx: ServiceContext,
    *,
    scope_prefix: str,
    operation_name: str,
    key: str | None,
    request_data: dict[str, Any],
    response_type: type[T],
    produce: Callable[[], T],
) -> T:
    if key is not None:
        key = key.strip()
        if not key:
            raise DomainValidationError(
                "Idempotency-Key must not be empty", code="invalid_idempotency_key"
            )
        if len(key) > 200:
            raise DomainValidationError(
                "Idempotency-Key must be at most 200 characters",
                code="invalid_idempotency_key",
            )
    if key is None:
        return produce()

    scope = f"{scope_prefix}:{ctx.actor_id or 'system'}"
    request_hash = hashlib.sha256(
        json.dumps(
            {"operation": operation_name, "request": request_data},
            sort_keys=True,
            separators=(",", ":"),
            default=str,
        ).encode("utf-8")
    ).hexdigest()
    row = session.get(IdempotencyKey, (scope, key))
    if row is not None:
        if row.request_hash != request_hash:
            raise ConflictError(
                "idempotency_conflict",
                "Idempotency-Key was already used with a different request",
            )
        if not row.result_ref:
            raise ConflictError(
                "idempotency_in_progress",
                "The previous request with this Idempotency-Key is still being completed",
            )
        return response_type.model_validate_json(row.result_ref)

    new_row = IdempotencyKey(
        scope=scope,
        key=key,
        request_hash=request_hash,
        result_ref="",
        status_code=200,
    )
    try:
        with session.begin_nested():
            session.add(new_row)
            session.flush()
    except IntegrityError:
        if new_row in session:
            session.expunge(new_row)
        row = session.get(IdempotencyKey, (scope, key))
        if row is None:
            raise
        if row.request_hash != request_hash:
            raise ConflictError(
                "idempotency_conflict",
                "Idempotency-Key was already used with a different request",
            ) from None
        if not row.result_ref:
            raise ConflictError(
                "idempotency_in_progress",
                "The previous request with this Idempotency-Key is still being completed",
            ) from None
        return response_type.model_validate_json(row.result_ref)

    result = produce()
    new_row.result_ref = result.model_dump_json()
    session.flush()
    return result
