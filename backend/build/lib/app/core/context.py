"""Request-scoped metadata shared by logging, audit, and application services."""

from __future__ import annotations

import uuid
from contextvars import ContextVar, Token
from dataclasses import dataclass

_request_id_var: ContextVar[str | None] = ContextVar("partstow_request_id", default=None)


def new_request_id() -> str:
    return uuid.uuid4().hex


def set_request_id(value: str) -> Token[str | None]:
    return _request_id_var.set(value)


def reset_request_id(token: Token[str | None]) -> None:
    _request_id_var.reset(token)


def get_request_id() -> str | None:
    return _request_id_var.get()


@dataclass(frozen=True)
class ServiceContext:
    actor_id: str | None
    request_id: str | None
    ip_address: str | None

    @classmethod
    def for_actor(cls, actor_id: str | None, *, ip_address: str | None = None) -> "ServiceContext":
        return cls(
            actor_id=actor_id,
            request_id=get_request_id(),
            ip_address=ip_address,
        )
