"""Audit log application service."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.context import ServiceContext
from app.core.db import Database
from app.core.errors import DomainValidationError
from app.core.pagination import PageParams, resolve_sort
from app.core.schemas import Page, make_page
from app.models import AuditLog


def record_audit(
    session: Session,
    ctx: ServiceContext,
    *,
    action: str,
    target_type: str,
    target_id: str | None = None,
    result: str = "success",
    summary: str | None = None,
    details: dict[str, Any] | None = None,
    actor_id: str | None = None,
) -> None:
    session.add(
        AuditLog(
            actor_id=actor_id if actor_id is not None else ctx.actor_id,
            action=action,
            target_type=target_type,
            target_id=target_id,
            result=result,
            summary=(summary or "")[:500] or None,
            request_id=ctx.request_id,
            ip_address=ctx.ip_address,
            details=details,
        )
    )


class AuditService:
    SORTABLE = {
        "occurred_at": AuditLog.occurred_at,
        "action": AuditLog.action,
    }

    def __init__(self, db: Database) -> None:
        self.db = db

    def list(
        self,
        *,
        page: PageParams,
        action: str | None = None,
        actor_id: str | None = None,
        target_type: str | None = None,
        target_id: str | None = None,
        result: str | None = None,
        date_from: datetime | None = None,
        date_to: datetime | None = None,
        sort: str | None = None,
    ) -> Page[dict[str, Any]]:
        column, descending = resolve_sort(sort, self.SORTABLE, "-occurred_at")
        with self.db.session() as session:
            conditions = []
            if action:
                conditions.append(AuditLog.action == action)
            if actor_id:
                conditions.append(AuditLog.actor_id == actor_id)
            if target_type:
                conditions.append(AuditLog.target_type == target_type)
            if target_id:
                conditions.append(AuditLog.target_id == target_id)
            if result:
                if result not in {"success", "failure"}:
                    raise DomainValidationError("result must be success or failure")
                conditions.append(AuditLog.result == result)
            if date_from:
                conditions.append(AuditLog.occurred_at >= date_from)
            if date_to:
                conditions.append(AuditLog.occurred_at <= date_to)
            total = (
                session.scalar(select(func.count()).select_from(AuditLog).where(*conditions)) or 0
            )
            order = column.desc() if descending else column.asc()
            rows = session.scalars(
                select(AuditLog)
                .where(*conditions)
                .order_by(order, AuditLog.id)
                .offset(page.offset)
                .limit(page.page_size)
            ).all()
            items = [
                {
                    "id": row.id,
                    "actor_id": row.actor_id,
                    "action": row.action,
                    "target_type": row.target_type,
                    "target_id": row.target_id,
                    "result": row.result,
                    "summary": row.summary,
                    "request_id": row.request_id,
                    "ip_address": row.ip_address,
                    "details": row.details,
                    "occurred_at": row.occurred_at,
                }
                for row in rows
            ]
            return make_page(items, total, page.page, page.page_size)
