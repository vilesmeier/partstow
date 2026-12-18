"""Webhook subscription management, test delivery, history and manual retry."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

import httpx
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.context import ServiceContext
from app.core.db import Database
from app.core.errors import ConflictError, DomainValidationError, NotFoundError
from app.core.pagination import PageParams
from app.core.schemas import Page, make_page
from app.models import User, WebhookDelivery, WebhookEvent, WebhookSubscription
from app.modules.audit.service import record_audit
from app.modules.webhook.events import SCHEMA_VERSION, SUPPORTED_EVENT_TYPES
from app.modules.webhook.schemas import (
    WebhookDeliveryDetail,
    WebhookDeliveryView,
    WebhookEventTypeView,
    WebhookFilter,
    WebhookSecretRotateResponse,
    WebhookSubscriptionCreate,
    WebhookSubscriptionCreated,
    WebhookSubscriptionUpdate,
    WebhookSubscriptionView,
    WebhookTestResult,
)
from app.modules.webhook.secret import decrypt_secret, encrypt_secret, generate_secret
from app.modules.webhook.sender import DeliveryResult, send_webhook, validate_webhook_url


class WebhookService:
    def __init__(self, db: Database, settings: Settings) -> None:
        self.db = db
        self.settings = settings
        self.transport: httpx.BaseTransport | None = None

    # ------------------------------------------------------------------ helpers
    def _secret_key(self) -> str:
        assert self.settings.secret_key is not None
        return self.settings.secret_key

    @staticmethod
    def _validate_events(event_types: list[str]) -> list[str]:
        cleaned: list[str] = []
        for raw in event_types:
            value = raw.strip()
            if not value:
                continue
            if value != "*" and value not in SUPPORTED_EVENT_TYPES:
                raise DomainValidationError(
                    "Unknown webhook event type",
                    code="invalid_webhook_event",
                    details={"event_type": value},
                )
            if value not in cleaned:
                cleaned.append(value)
        if not cleaned:
            raise DomainValidationError(
                "Select at least one webhook event", code="webhook_event_required"
            )
        return ["*"] if "*" in cleaned else cleaned

    @staticmethod
    def _filter_dict(payload_filter: WebhookFilter | None) -> dict[str, str]:
        if payload_filter is None:
            return {}
        return {
            key: value
            for key, value in payload_filter.model_dump(exclude_none=True).items()
            if value
        }

    @staticmethod
    def _username(session: Session, user_id: str | None) -> str | None:
        if not user_id:
            return None
        return session.scalar(select(User.username).where(User.id == user_id))

    def _view(self, session: Session, subscription: WebhookSubscription) -> WebhookSubscriptionView:
        return WebhookSubscriptionView(
            id=subscription.id,
            name=subscription.name,
            url=subscription.url,
            event_types=list(subscription.event_types_json or []),
            filter=WebhookFilter(**(subscription.filter_json or {})),
            has_secret=bool(subscription.secret_encrypted),
            timeout_seconds=subscription.timeout_seconds,
            max_attempts=subscription.max_attempts,
            retry_backoff_seconds=subscription.retry_backoff_seconds,
            enabled=subscription.enabled,
            created_by=subscription.created_by,
            created_by_username=self._username(session, subscription.created_by),
            created_at=subscription.created_at,
            updated_at=subscription.updated_at,
        )

    @staticmethod
    def _delivery_view(
        delivery: WebhookDelivery,
        event: WebhookEvent,
        subscription: WebhookSubscription,
        *,
        include_payload: bool = False,
    ) -> WebhookDeliveryView | WebhookDeliveryDetail:
        base = {
            "id": delivery.id,
            "event_id": event.id,
            "event_type": event.event_type,
            "object_type": event.object_type,
            "object_id": event.object_id,
            "subscription_id": subscription.id,
            "subscription_name": subscription.name,
            "status": delivery.status,
            "attempt_count": delivery.attempt_count,
            "last_status_code": delivery.last_status_code,
            "last_error": delivery.last_error,
            "next_attempt_at": delivery.next_attempt_at,
            "last_attempt_at": delivery.last_attempt_at,
            "delivered_at": delivery.delivered_at,
            "created_at": delivery.created_at,
            "updated_at": delivery.updated_at,
        }
        if include_payload:
            return WebhookDeliveryDetail(**base, payload=event.payload_json or {})
        return WebhookDeliveryView(**base)

    def _load_subscription(self, session: Session, subscription_id: str) -> WebhookSubscription:
        subscription = session.get(WebhookSubscription, subscription_id)
        if subscription is None:
            raise NotFoundError("Webhook subscription not found", code="webhook_not_found")
        return subscription

    def _ensure_name_unique(
        self, session: Session, name: str, *, exclude_id: str | None = None
    ) -> None:
        existing = session.scalar(
            select(WebhookSubscription.id).where(WebhookSubscription.name == name)
        )
        if existing is not None and existing != exclude_id:
            raise ConflictError(
                "webhook_name_exists", "A webhook subscription with this name already exists"
            )

    # ------------------------------------------------------------------ subscriptions
    def list_subscriptions(self) -> list[WebhookSubscriptionView]:
        with self.db.session() as session:
            rows = session.scalars(
                select(WebhookSubscription).order_by(WebhookSubscription.name)
            ).all()
            return [self._view(session, row) for row in rows]

    def get_subscription(self, subscription_id: str) -> WebhookSubscriptionView:
        with self.db.session() as session:
            return self._view(session, self._load_subscription(session, subscription_id))

    def create_subscription(
        self, ctx: ServiceContext, payload: WebhookSubscriptionCreate
    ) -> WebhookSubscriptionCreated:
        name = payload.name.strip()
        if not name:
            raise DomainValidationError("name must not be empty", code="invalid_webhook_name")
        url = validate_webhook_url(payload.url, self.settings)
        events = self._validate_events(payload.event_types)
        filter_data = self._filter_dict(payload.filter)
        secret = payload.secret or generate_secret()
        if len(secret) < 8:
            raise DomainValidationError(
                "Webhook secret must be at least 8 characters", code="invalid_webhook_secret"
            )

        def operation(session: Session) -> WebhookSubscriptionView:
            self._ensure_name_unique(session, name)
            subscription = WebhookSubscription(
                name=name,
                url=url,
                event_types_json=events,
                filter_json=filter_data,
                secret_encrypted=encrypt_secret(self._secret_key(), secret),
                timeout_seconds=payload.timeout_seconds,
                max_attempts=payload.max_attempts,
                retry_backoff_seconds=payload.retry_backoff_seconds,
                enabled=payload.enabled,
                created_by=ctx.actor_id,
            )
            session.add(subscription)
            session.flush()
            record_audit(
                session,
                ctx,
                action="webhook.subscription.create",
                target_type="webhook_subscription",
                target_id=subscription.id,
                summary=f"Created webhook subscription {name}",
                details={"name": name, "event_types": events, "enabled": payload.enabled},
            )
            return self._view(session, subscription)

        view = self.db.run_write(operation)
        return WebhookSubscriptionCreated(**view.model_dump(), secret=secret)

    def update_subscription(
        self, ctx: ServiceContext, subscription_id: str, payload: WebhookSubscriptionUpdate
    ) -> WebhookSubscriptionView:
        fields = payload.model_fields_set
        if "url" in fields and payload.url is not None:
            validate_webhook_url(payload.url, self.settings)
        if "event_types" in fields and payload.event_types is not None:
            self._validate_events(payload.event_types)

        def operation(session: Session) -> WebhookSubscriptionView:
            subscription = self._load_subscription(session, subscription_id)
            if "name" in fields and payload.name is not None:
                name = payload.name.strip()
                if not name:
                    raise DomainValidationError(
                        "name must not be empty", code="invalid_webhook_name"
                    )
                self._ensure_name_unique(session, name, exclude_id=subscription.id)
                subscription.name = name
            if "url" in fields and payload.url is not None:
                subscription.url = validate_webhook_url(payload.url, self.settings)
            if "event_types" in fields and payload.event_types is not None:
                subscription.event_types_json = self._validate_events(payload.event_types)
            if "filter" in fields:
                subscription.filter_json = self._filter_dict(payload.filter)
            if "timeout_seconds" in fields and payload.timeout_seconds is not None:
                subscription.timeout_seconds = payload.timeout_seconds
            if "max_attempts" in fields and payload.max_attempts is not None:
                subscription.max_attempts = payload.max_attempts
            if "retry_backoff_seconds" in fields and payload.retry_backoff_seconds is not None:
                subscription.retry_backoff_seconds = payload.retry_backoff_seconds
            if "enabled" in fields and payload.enabled is not None:
                subscription.enabled = payload.enabled
            if "secret" in fields and payload.secret is not None:
                subscription.secret_encrypted = encrypt_secret(self._secret_key(), payload.secret)
            record_audit(
                session,
                ctx,
                action="webhook.subscription.update",
                target_type="webhook_subscription",
                target_id=subscription.id,
                summary=f"Updated webhook subscription {subscription.name}",
                details={"changed": sorted(fields)},
            )
            session.flush()
            return self._view(session, subscription)

        return self.db.run_write(operation)

    def rotate_secret(
        self, ctx: ServiceContext, subscription_id: str
    ) -> WebhookSecretRotateResponse:
        secret = generate_secret()

        def operation(session: Session) -> WebhookSubscriptionView:
            subscription = self._load_subscription(session, subscription_id)
            subscription.secret_encrypted = encrypt_secret(self._secret_key(), secret)
            record_audit(
                session,
                ctx,
                action="webhook.subscription.rotate_secret",
                target_type="webhook_subscription",
                target_id=subscription.id,
                summary=f"Rotated signing secret for webhook {subscription.name}",
            )
            session.flush()
            return self._view(session, subscription)

        view = self.db.run_write(operation)
        return WebhookSecretRotateResponse(subscription=view, secret=secret)

    def delete_subscription(self, ctx: ServiceContext, subscription_id: str) -> None:
        def operation(session: Session) -> None:
            subscription = self._load_subscription(session, subscription_id)
            name = subscription.name
            session.delete(subscription)
            record_audit(
                session,
                ctx,
                action="webhook.subscription.delete",
                target_type="webhook_subscription",
                target_id=subscription_id,
                summary=f"Deleted webhook subscription {name}",
            )

        self.db.run_write(operation)

    def list_event_types(self) -> list[WebhookEventTypeView]:
        return [
            WebhookEventTypeView(name=name, description=description)
            for name, description in SUPPORTED_EVENT_TYPES.items()
        ]

    # ------------------------------------------------------------------ deliveries
    def list_deliveries(
        self,
        *,
        page: PageParams,
        subscription_id: str | None = None,
        status: str | None = None,
        event_type: str | None = None,
        sort: str | None = None,
    ) -> Page[WebhookDeliveryView]:
        if status is not None and status not in {"pending", "processing", "success", "failed"}:
            raise DomainValidationError("Unknown delivery status", code="invalid_delivery_status")
        with self.db.session() as session:
            conditions = []
            if subscription_id:
                conditions.append(WebhookDelivery.subscription_id == subscription_id)
            if status:
                conditions.append(WebhookDelivery.status == status)
            if event_type:
                conditions.append(WebhookEvent.event_type == event_type)
            base = (
                select(WebhookDelivery, WebhookEvent, WebhookSubscription)
                .join(WebhookEvent, WebhookEvent.id == WebhookDelivery.event_id)
                .join(
                    WebhookSubscription,
                    WebhookSubscription.id == WebhookDelivery.subscription_id,
                )
                .where(*conditions)
            )
            from sqlalchemy import func

            total = session.scalar(select(func.count()).select_from(base.subquery())) or 0
            descending = (sort or "-created_at").startswith("-")
            column_name = (sort or "-created_at").lstrip("-")
            column = {
                "created_at": WebhookDelivery.created_at,
                "updated_at": WebhookDelivery.updated_at,
                "status": WebhookDelivery.status,
                "next_attempt_at": WebhookDelivery.next_attempt_at,
            }.get(column_name, WebhookDelivery.created_at)
            order = column.desc() if descending else column.asc()
            rows = session.execute(
                base.order_by(order, WebhookDelivery.id).offset(page.offset).limit(page.page_size)
            ).all()
            items = [
                self._delivery_view(delivery, event, subscription)
                for delivery, event, subscription in rows
            ]
            return make_page(items, total, page.page, page.page_size)

    def _load_delivery_bundle(
        self, session: Session, delivery_id: str
    ) -> tuple[WebhookDelivery, WebhookEvent, WebhookSubscription]:
        row = session.execute(
            select(WebhookDelivery, WebhookEvent, WebhookSubscription)
            .join(WebhookEvent, WebhookEvent.id == WebhookDelivery.event_id)
            .join(
                WebhookSubscription,
                WebhookSubscription.id == WebhookDelivery.subscription_id,
            )
            .where(WebhookDelivery.id == delivery_id)
        ).first()
        if row is None:
            raise NotFoundError("Webhook delivery not found", code="webhook_delivery_not_found")
        return row[0], row[1], row[2]

    def get_delivery(self, delivery_id: str) -> WebhookDeliveryDetail:
        with self.db.session() as session:
            delivery, event, subscription = self._load_delivery_bundle(session, delivery_id)
            return self._delivery_view(delivery, event, subscription, include_payload=True)  # type: ignore[return-value]

    def retry_delivery(self, ctx: ServiceContext, delivery_id: str) -> WebhookDeliveryView:
        def operation(session: Session) -> WebhookDeliveryView:
            delivery, event, subscription = self._load_delivery_bundle(session, delivery_id)
            if delivery.status == "processing":
                raise ConflictError(
                    "webhook_delivery_processing",
                    "Delivery is currently being processed; try again later",
                )
            if delivery.status == "success":
                raise ConflictError(
                    "webhook_delivery_already_succeeded",
                    "Successful deliveries are not replayed; create a test delivery instead",
                )
            delivery.status = "pending"
            delivery.next_attempt_at = datetime.now(UTC)
            delivery.locked_at = None
            record_audit(
                session,
                ctx,
                action="webhook.delivery.retry",
                target_type="webhook_delivery",
                target_id=delivery.id,
                summary=f"Queued manual retry for webhook {subscription.name}",
                details={"event_id": event.id, "event_type": event.event_type},
            )
            session.flush()
            return self._delivery_view(delivery, event, subscription)  # type: ignore[return-value]

        return self.db.run_write(operation)

    def _send_result(
        self,
        *,
        url: str,
        encrypted_secret: str,
        payload: dict[str, Any],
        timeout_seconds: int,
    ) -> DeliveryResult:
        try:
            secret = decrypt_secret(self._secret_key(), encrypted_secret)
        except DomainValidationError as exc:
            return DeliveryResult(
                ok=False,
                status_code=None,
                error=exc.code,
                retryable=False,
                latency_ms=0,
            )
        return send_webhook(
            self.settings,
            url=url,
            secret=secret,
            payload=payload,
            timeout_seconds=timeout_seconds,
            transport=self.transport,
        )

    def test_delivery(self, ctx: ServiceContext, subscription_id: str) -> WebhookTestResult:
        subscription = self.get_subscription(subscription_id)
        validate_webhook_url(subscription.url, self.settings)
        now = datetime.now(UTC)
        event_id = str(uuid4())
        envelope = {
            "event_id": event_id,
            "event_type": "webhook.test",
            "schema_version": SCHEMA_VERSION,
            "occurred_at": now.isoformat(),
            "object_type": "webhook_subscription",
            "object_id": subscription_id,
            "request_id": ctx.request_id,
            "data": {
                "subscription_id": subscription_id,
                "subscription_name": subscription.name,
                "message": "PartStow webhook test delivery",
            },
        }

        def create(session: Session) -> tuple[str, str]:
            row = self._load_subscription(session, subscription_id)
            event = WebhookEvent(
                id=event_id,
                event_type="webhook.test",
                schema_version=SCHEMA_VERSION,
                occurred_at=now,
                object_type="webhook_subscription",
                object_id=subscription_id,
                request_id=ctx.request_id,
                payload_json=envelope,
            )
            session.add(event)
            session.flush()
            delivery = WebhookDelivery(
                event_id=event_id,
                subscription_id=subscription_id,
                status="processing",
                attempt_count=0,
                locked_at=now,
                next_attempt_at=now,
            )
            session.add(delivery)
            session.flush()
            record_audit(
                session,
                ctx,
                action="webhook.test",
                target_type="webhook_subscription",
                target_id=subscription_id,
                summary=f"Test delivery for webhook {row.name}",
                details={"event_id": event_id, "delivery_id": delivery.id},
            )
            return delivery.id, decrypt_secret(self._secret_key(), row.secret_encrypted)

        delivery_id, secret = self.db.run_write(create)
        result = send_webhook(
            self.settings,
            url=subscription.url,
            secret=secret,
            payload=envelope,
            timeout_seconds=subscription.timeout_seconds,
            transport=self.transport,
        )

        def complete(session: Session) -> WebhookDeliveryView:
            delivery, event, row = self._load_delivery_bundle(session, delivery_id)
            delivery.attempt_count = 1
            delivery.last_attempt_at = datetime.now(UTC)
            delivery.last_status_code = result.status_code
            delivery.last_error = result.error
            delivery.locked_at = None
            delivery.next_attempt_at = None
            if result.ok:
                delivery.status = "success"
                delivery.delivered_at = datetime.now(UTC)
            else:
                delivery.status = "failed"
            session.flush()
            return self._delivery_view(delivery, event, row)  # type: ignore[return-value]

        delivery = self.db.run_write(complete)
        return WebhookTestResult(
            ok=result.ok,
            status_code=result.status_code,
            error=result.error,
            latency_ms=result.latency_ms,
            event_id=event_id,
            delivery=delivery,
        )

    # ------------------------------------------------------------------ retention
    def cleanup_retention(self) -> int:
        cutoff = datetime.now(UTC) - timedelta(days=self.settings.webhook_retention_days)

        def operation(session: Session) -> int:
            events = list(
                session.scalars(
                    select(WebhookEvent.id).where(WebhookEvent.occurred_at < cutoff)
                ).all()
            )
            if events:
                session.execute(delete(WebhookDelivery).where(WebhookDelivery.event_id.in_(events)))
                session.execute(delete(WebhookEvent).where(WebhookEvent.id.in_(events)))
            return len(events)

        return self.db.run_write(operation)
