"""In-process asynchronous webhook delivery worker."""

from __future__ import annotations

import logging
import threading
from datetime import UTC, datetime, timedelta

from sqlalchemy import and_, or_, select, update
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.db import Database
from app.models import WebhookDelivery, WebhookEvent, WebhookSubscription
from app.modules.webhook.service import WebhookService

logger = logging.getLogger("partstow.webhook")

PROCESSING_LEASE_SECONDS = 180
CLEANUP_INTERVAL_SECONDS = 3600


class WebhookWorker:
    def __init__(
        self,
        db: Database,
        settings: Settings,
        service: WebhookService,
        *,
        poll_interval: float | None = None,
    ) -> None:
        self.db = db
        self.settings = settings
        self.service = service
        self.poll_interval = poll_interval or settings.webhook_poll_interval_seconds
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._last_cleanup = 0.0

    def start(self) -> None:
        if not self.settings.webhook_enabled or self._thread is not None:
            return
        self._thread = threading.Thread(
            target=self._run, name="partstow-webhook-worker", daemon=True
        )
        self._thread.start()

    def stop(self, timeout: float = 10.0) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=timeout)
            self._thread = None

    def _run(self) -> None:
        import time

        while not self._stop.is_set():
            try:
                now = time.monotonic()
                if now - self._last_cleanup >= CLEANUP_INTERVAL_SECONDS:
                    self._last_cleanup = now
                    self.service.cleanup_retention()
                self.process_due()
            except Exception as exc:  # pragma: no cover - defensive worker loop
                logger.warning(
                    "webhook_worker_iteration_failed",
                    extra={"error_type": type(exc).__name__},
                )
            self._stop.wait(self.poll_interval)

    def _due_predicate(self, now: datetime):
        stale_before = now - timedelta(seconds=PROCESSING_LEASE_SECONDS)
        return or_(
            and_(
                WebhookDelivery.status == "pending",
                or_(
                    WebhookDelivery.next_attempt_at.is_(None),
                    WebhookDelivery.next_attempt_at <= now,
                ),
            ),
            and_(
                WebhookDelivery.status == "processing",
                WebhookDelivery.locked_at.is_not(None),
                WebhookDelivery.locked_at < stale_before,
            ),
        )

    def claim_due(self, limit: int = 10) -> list[str]:
        now = datetime.now(UTC)

        def operation(session: Session) -> list[str]:
            rows = session.scalars(
                select(WebhookDelivery.id)
                .join(
                    WebhookSubscription,
                    WebhookSubscription.id == WebhookDelivery.subscription_id,
                )
                .where(
                    WebhookSubscription.enabled.is_(True),
                    self._due_predicate(now),
                )
                .order_by(WebhookDelivery.next_attempt_at, WebhookDelivery.created_at)
                .limit(limit)
            ).all()
            claimed: list[str] = []
            for delivery_id in rows:
                result = session.execute(
                    update(WebhookDelivery)
                    .where(
                        WebhookDelivery.id == delivery_id,
                        self._due_predicate(now),
                    )
                    .values(status="processing", locked_at=now)
                    .execution_options(synchronize_session=False)
                )
                if result.rowcount == 1:
                    claimed.append(delivery_id)
            return claimed

        return self.db.run_write(operation)

    def process_due(self, limit: int = 10) -> int:
        claimed = self.claim_due(limit=limit)
        for delivery_id in claimed:
            self.deliver(delivery_id)
        return len(claimed)

    def deliver(self, delivery_id: str) -> None:
        with self.db.session() as session:
            delivery = session.get(WebhookDelivery, delivery_id)
            if delivery is None:
                return
            event = session.get(WebhookEvent, delivery.event_id)
            subscription = session.get(WebhookSubscription, delivery.subscription_id)
            if event is None or subscription is None:
                return
            if not subscription.enabled:
                return
            url = subscription.url
            encrypted_secret = subscription.secret_encrypted
            payload = event.payload_json or {}
            timeout_seconds = subscription.timeout_seconds
            attempt_count = delivery.attempt_count
            max_attempts = subscription.max_attempts
            backoff = subscription.retry_backoff_seconds
            event_type = event.event_type
            subscription_id = subscription.id
        result = self.service._send_result(
            url=url,
            encrypted_secret=encrypted_secret,
            payload=payload,
            timeout_seconds=timeout_seconds,
        )
        now = datetime.now(UTC)
        attempt = attempt_count + 1

        def operation(session: Session) -> None:
            delivery = session.get(WebhookDelivery, delivery_id)
            if delivery is None:
                return
            delivery.attempt_count = attempt
            delivery.last_attempt_at = now
            delivery.last_status_code = result.status_code
            delivery.last_error = result.error
            delivery.locked_at = None
            if result.ok:
                delivery.status = "success"
                delivery.delivered_at = now
                delivery.next_attempt_at = None
            elif result.retryable and attempt < max_attempts:
                delay = min(3600, backoff * (2 ** (attempt - 1)))
                delivery.status = "pending"
                delivery.next_attempt_at = now + timedelta(seconds=delay)
            else:
                delivery.status = "failed"
                delivery.next_attempt_at = None
            session.flush()

        self.db.run_write(operation)
        logger.info(
            "webhook_delivery_attempt",
            extra={
                "event_type": event_type,
                "subscription_id": subscription_id,
                "delivery_id": delivery_id,
                "attempt": attempt,
                "status_code": result.status_code,
                "ok": result.ok,
                "retryable": result.retryable,
            },
        )
