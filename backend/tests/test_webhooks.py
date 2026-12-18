from __future__ import annotations

import hashlib
import hmac
import json
import time
from datetime import UTC, datetime, timedelta

import httpx
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.core.db import Database
from app.models import WebhookDelivery, WebhookEvent, WebhookSubscription
from app.modules.webhook.worker import WebhookWorker

SECRET = "webhook-secret-1234567890"
ALLOWED_HOST = "hooks.example.test"


def _setup(client: TestClient) -> None:
    client.app.state.webhook_worker.stop()
    client.app.state.settings.webhook_allowed_hosts = ALLOWED_HOST


def _subscription(
    client: TestClient,
    *,
    event_types: list[str] | None = None,
    url: str = f"https://{ALLOWED_HOST}/hook",
    secret: str = SECRET,
    **extra: object,
) -> dict:
    payload: dict[str, object] = {
        "name": f"sub-{time.time_ns()}",
        "url": url,
        "event_types": event_types or ["material.created"],
        "secret": secret,
        **extra,
    }
    response = client.post("/api/v1/webhooks/subscriptions", json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def _category_and_part(client: TestClient, *, min_stock: str | None = None) -> dict:
    category = client.post(
        "/api/v1/categories",
        json={"code": f"WH-{time.time_ns()}", "name": "Webhook category"},
    )
    assert category.status_code == 201, category.text
    part = client.post(
        "/api/v1/parts",
        json={
            "name": "Webhook Resistor",
            "mpn": "WH-R-10K",
            "category_id": category.json()["id"],
            "base_unit": "pcs",
            "min_stock": min_stock,
        },
    )
    assert part.status_code == 201, part.text
    return part.json()


def _location(client: TestClient) -> str:
    code = f"WH-LOC-{time.time_ns()}"
    response = client.post(
        "/api/v1/locations",
        json={"code": code, "name": code, "availability": "normal"},
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


def _verify_signature(request: httpx.Request, secret: str = SECRET) -> bool:
    timestamp = request.headers.get("X-PartStow-Timestamp", "")
    signature = request.headers.get("X-PartStow-Signature", "")
    expected = hmac.new(
        secret.encode(),
        timestamp.encode() + b"." + request.content,
        hashlib.sha256,
    ).hexdigest()
    return signature == f"sha256={expected}"


def test_subscription_crud_validates_and_hides_secret(auth_client: TestClient, db: Database):
    _setup(auth_client)
    created = _subscription(auth_client, event_types=["material.created", "inventory.received"])
    secret = created["secret"]
    assert secret == SECRET
    assert created["has_secret"] is True
    assert created["event_types"] == ["material.created", "inventory.received"]
    listed = auth_client.get("/api/v1/webhooks/subscriptions")
    assert listed.status_code == 200, listed.text
    assert secret not in listed.text
    detail = auth_client.get(f"/api/v1/webhooks/subscriptions/{created['id']}")
    assert detail.status_code == 200
    assert secret not in detail.text
    with db.session() as session:
        row = session.get(WebhookSubscription, created["id"])
        assert row is not None
        assert row.secret_encrypted != secret
        assert secret not in row.secret_encrypted

    updated = auth_client.patch(
        f"/api/v1/webhooks/subscriptions/{created['id']}",
        json={"enabled": False, "event_types": ["inventory.issued"]},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["enabled"] is False
    assert updated.json()["event_types"] == ["inventory.issued"]

    invalid_event = auth_client.post(
        "/api/v1/webhooks/subscriptions",
        json={
            "name": "bad-event",
            "url": f"https://{ALLOWED_HOST}/hook",
            "event_types": ["not.an.event"],
        },
    )
    assert invalid_event.status_code == 422
    assert invalid_event.json()["code"] == "invalid_webhook_event"

    private = auth_client.post(
        "/api/v1/webhooks/subscriptions",
        json={
            "name": "private-target",
            "url": "http://127.0.0.1:8080/hook",
            "event_types": ["material.created"],
        },
    )
    assert private.status_code == 422
    assert private.json()["code"] == "webhook_target_not_allowed"

    rotated = auth_client.post(f"/api/v1/webhooks/subscriptions/{created['id']}/rotate-secret")
    assert rotated.status_code == 200, rotated.text
    rotated_secret = rotated.json()["secret"]
    assert rotated_secret != secret
    assert rotated.json()["subscription"]["has_secret"] is True
    assert secret not in rotated.text
    assert rotated_secret not in rotated.json()["subscription"]["url"]

    deleted = auth_client.delete(f"/api/v1/webhooks/subscriptions/{created['id']}")
    assert deleted.status_code == 204
    assert auth_client.get(f"/api/v1/webhooks/subscriptions/{created['id']}").status_code == 404


def test_test_delivery_signs_request_and_records_history(auth_client: TestClient):
    _setup(auth_client)
    subscription = _subscription(auth_client)
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        assert _verify_signature(request)
        assert request.headers["X-PartStow-Event-Type"] == "webhook.test"
        return httpx.Response(204)

    auth_client.app.state.webhook_service.transport = httpx.MockTransport(handler)
    response = auth_client.post(f"/api/v1/webhooks/subscriptions/{subscription['id']}/test")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["ok"] is True
    assert body["status_code"] == 204
    assert body["delivery"]["status"] == "success"
    assert len(captured) == 1
    delivered = json.loads(captured[0].content)
    assert delivered["event_type"] == "webhook.test"
    assert delivered["event_id"] == body["event_id"]
    assert body["event_id"] == body["delivery"]["event_id"]

    history = auth_client.get(
        "/api/v1/webhooks/deliveries", params={"subscription_id": subscription["id"]}
    )
    assert history.status_code == 200
    items = history.json()["items"]
    assert len(items) == 1
    assert items[0]["status"] == "success"
    assert SECRET not in history.text


def test_business_event_outbox_delivery_signature_and_payload(
    auth_client: TestClient, db: Database
):
    _setup(auth_client)
    subscription = _subscription(auth_client, event_types=["material.created"])
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        assert _verify_signature(request)
        return httpx.Response(200)

    auth_client.app.state.webhook_service.transport = httpx.MockTransport(handler)
    part = _category_and_part(auth_client)
    processed = auth_client.app.state.webhook_worker.process_due()
    assert processed == 1
    assert len(captured) == 1
    body = json.loads(captured[0].content)
    assert body["event_type"] == "material.created"
    assert body["object_type"] == "part"
    assert body["object_id"] == part["id"]
    assert body["data"]["mpn"] == "WH-R-10K"
    assert captured[0].headers["X-PartStow-Event-Id"] == body["event_id"]
    with db.session() as session:
        event = session.get(WebhookEvent, body["event_id"])
        assert event is not None
        assert event.payload_json["data"]["part_id"] == part["id"]
        delivery = session.scalar(
            select(WebhookDelivery).where(WebhookDelivery.event_id == event.id)
        )
        assert delivery is not None
        assert delivery.status == "success"
        assert delivery.subscription_id == subscription["id"]


def test_outbox_rollback_creates_no_event(auth_client: TestClient, db: Database):
    _setup(auth_client)
    _subscription(auth_client)
    from app.modules.webhook.events import publish_event

    with db.session() as session:
        publish_event(
            session,
            event_type="material.created",
            object_type="part",
            object_id="rollback",
            data={"part_id": "rollback"},
        )
        session.rollback()
    with db.session() as session:
        assert session.scalar(select(func.count()).select_from(WebhookEvent)) == 0
        assert session.scalar(select(func.count()).select_from(WebhookDelivery)) == 0


def test_transient_failure_is_retried(auth_client: TestClient, db: Database):
    _setup(auth_client)
    subscription = _subscription(
        auth_client,
        event_types=["material.created"],
        max_attempts=2,
        retry_backoff_seconds=0,
    )
    responses = [500, 204]

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(responses.pop(0))

    auth_client.app.state.webhook_service.transport = httpx.MockTransport(handler)
    _category_and_part(auth_client)
    with db.session() as session:
        original_count = session.scalar(select(func.count()).select_from(WebhookEvent))
    assert original_count == 1
    assert auth_client.app.state.webhook_worker.process_due() == 1
    with db.session() as session:
        delivery = session.scalar(
            select(WebhookDelivery).where(WebhookDelivery.subscription_id == subscription["id"])
        )
        assert delivery is not None
        assert delivery.status == "pending"
        assert delivery.attempt_count == 1
        assert delivery.last_status_code == 500
    assert auth_client.app.state.webhook_worker.process_due() == 1
    with db.session() as session:
        delivery = session.scalar(
            select(WebhookDelivery).where(WebhookDelivery.subscription_id == subscription["id"])
        )
        assert delivery is not None
        assert delivery.status == "success"
        assert delivery.attempt_count == 2
        assert session.scalar(select(func.count()).select_from(WebhookEvent)) == 1
        # Re-delivery must not execute the material-creation workflow again.
        from app.models import Part

        assert session.scalar(select(func.count()).select_from(Part)) == 1


def test_failed_delivery_can_be_manually_retried_without_replaying_business(
    auth_client: TestClient, db: Database
):
    _setup(auth_client)
    subscription = _subscription(
        auth_client,
        event_types=["material.created"],
        max_attempts=1,
        retry_backoff_seconds=0,
    )
    state = {"status": 500}

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(state["status"])

    auth_client.app.state.webhook_service.transport = httpx.MockTransport(handler)
    _category_and_part(auth_client)
    assert auth_client.app.state.webhook_worker.process_due() == 1
    with db.session() as session:
        delivery = session.scalar(
            select(WebhookDelivery).where(WebhookDelivery.subscription_id == subscription["id"])
        )
        assert delivery is not None
        assert delivery.status == "failed"
        delivery_id = delivery.id
    state["status"] = 204
    retry = auth_client.post(f"/api/v1/webhooks/deliveries/{delivery_id}/retry")
    assert retry.status_code == 200, retry.text
    assert retry.json()["status"] == "pending"
    assert auth_client.app.state.webhook_worker.process_due() == 1
    with db.session() as session:
        delivery = session.get(WebhookDelivery, delivery_id)
        assert delivery is not None
        assert delivery.status == "success"
        assert delivery.attempt_count == 2
        assert session.scalar(select(func.count()).select_from(WebhookEvent)) == 1
        from app.models import Part

        assert session.scalar(select(func.count()).select_from(Part)) == 1


def test_low_stock_transition_events_are_not_repeated(auth_client: TestClient, db: Database):
    _setup(auth_client)
    _subscription(
        auth_client,
        event_types=["inventory.low_stock", "inventory.stock_recovered"],
        retry_backoff_seconds=0,
    )
    part = _category_and_part(auth_client, min_stock="5")
    location_id = _location(auth_client)
    received = auth_client.post(
        "/api/v1/inventory/receive",
        json={
            "part_id": part["id"],
            "location_id": location_id,
            "lot_code": "WH-LOT",
            "quantity": "10",
        },
    )
    assert received.status_code == 200, received.text
    stock_item_id = received.json()["stock_item"]["id"]
    for quantity in ("6", "1"):
        issued = auth_client.post(
            "/api/v1/inventory/issue",
            json={"stock_item_id": stock_item_id, "quantity": quantity, "reason": "test"},
        )
        assert issued.status_code == 200, issued.text
    for quantity in ("1", "1"):
        received = auth_client.post(
            "/api/v1/inventory/receive",
            json={
                "part_id": part["id"],
                "location_id": location_id,
                "lot_code": "WH-LOT",
                "quantity": quantity,
            },
        )
        assert received.status_code == 200, received.text
    with db.session() as session:
        events = list(
            session.scalars(
                select(WebhookEvent).order_by(WebhookEvent.occurred_at, WebhookEvent.id)
            ).all()
        )
        event_types = [event.event_type for event in events]
        assert event_types == ["inventory.low_stock", "inventory.stock_recovered"]
        assert events[0].payload_json["data"]["available_after"] == "4"
        assert events[1].payload_json["data"]["available_after"] == "5"


def test_expired_processing_lock_is_recovered_by_a_new_worker(
    auth_client: TestClient, db: Database
):
    _setup(auth_client)
    subscription = _subscription(auth_client)
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return httpx.Response(204)

    auth_client.app.state.webhook_service.transport = httpx.MockTransport(handler)
    _category_and_part(auth_client)
    with db.session() as session:
        delivery = session.scalar(
            select(WebhookDelivery).where(WebhookDelivery.subscription_id == subscription["id"])
        )
        assert delivery is not None
        delivery.status = "processing"
        delivery.locked_at = datetime.now(UTC) - timedelta(minutes=10)
        delivery_id = delivery.id
        session.commit()
    new_worker = WebhookWorker(
        auth_client.app.state.database,
        auth_client.app.state.settings,
        auth_client.app.state.webhook_service,
        poll_interval=0.1,
    )
    assert new_worker.process_due() == 1
    assert len(captured) == 1
    with db.session() as session:
        delivery = session.get(WebhookDelivery, delivery_id)
        assert delivery is not None
        assert delivery.status == "success"
        assert delivery.attempt_count == 1


def test_subscription_filters_match_event_context(auth_client: TestClient, db: Database):
    _setup(auth_client)
    category_a = auth_client.post(
        "/api/v1/categories", json={"code": "WHA", "name": "Filter A"}
    ).json()
    category_b = auth_client.post(
        "/api/v1/categories", json={"code": "WHB", "name": "Filter B"}
    ).json()
    _subscription(
        auth_client,
        event_types=["material.created"],
        filter={"category_id": category_a["id"]},
    )
    for category in (category_a, category_b):
        response = auth_client.post(
            "/api/v1/parts",
            json={
                "name": f"Filtered part {category['code']}",
                "category_id": category["id"],
                "base_unit": "pcs",
            },
        )
        assert response.status_code == 201, response.text
    with db.session() as session:
        events = list(session.scalars(select(WebhookEvent)).all())
        assert len(events) == 1
        assert events[0].payload_json["data"]["category_id"] == category_a["id"]


def test_bom_and_purchase_lifecycle_emits_expected_events(auth_client: TestClient, db: Database):
    from tests.test_inventory import api_create_stock_setup, api_receive
    from tests.test_material import create_supplier

    _setup(auth_client)
    _subscription(
        auth_client,
        event_types=[
            "material.updated",
            "inventory.received",
            "inventory.issued",
            "bom.published",
            "purchase.ordered",
            "purchase.received",
            "purchase.closed",
        ],
    )
    env = api_create_stock_setup(auth_client, suffix="EVT")
    received = api_receive(
        auth_client,
        part_id=env["part_id"],
        location_id=env["locations"]["INV-A"],
        lot_code="EVT-LOT",
        quantity="10",
    )
    issued = auth_client.post(
        "/api/v1/inventory/issue",
        json={
            "stock_item_id": received["stock_item"]["id"],
            "quantity": "1",
            "reason": "event test",
        },
    )
    assert issued.status_code == 200, issued.text
    updated = auth_client.patch(
        f"/api/v1/parts/{env['part_id']}",
        json={"revision": 1, "description": "updated for webhook"},
    )
    assert updated.status_code == 200, updated.text

    project = auth_client.post(
        "/api/v1/projects", json={"code": "WH-PRJ", "name": "Webhook Project"}
    )
    assert project.status_code == 201, project.text
    bom = auth_client.post(
        f"/api/v1/projects/{project.json()['id']}/boms",
        json={"code": "MAIN", "name": "Main BOM"},
    )
    assert bom.status_code == 201, bom.text
    version = auth_client.post(f"/api/v1/boms/{bom.json()['id']}/versions", json={"version": "A"})
    assert version.status_code == 201, version.text
    item = auth_client.post(
        f"/api/v1/bom-versions/{version.json()['id']}/items",
        json={"part_id": env["part_id"], "quantity": "2", "unit": "pcs"},
    )
    assert item.status_code == 201, item.text
    released = auth_client.post(f"/api/v1/bom-versions/{version.json()['id']}/release")
    assert released.status_code == 200, released.text

    supplier = create_supplier(auth_client, "Webhook Supplier")
    order = auth_client.post(
        "/api/v1/purchase-orders",
        json={
            "supplier_id": supplier["id"],
            "order_no": "WH-PO-1",
            "items": [{"part_id": env["part_id"], "quantity": "2"}],
        },
    )
    assert order.status_code == 201, order.text
    confirmed = auth_client.post(f"/api/v1/purchase-orders/{order.json()['id']}/confirm", json={})
    assert confirmed.status_code == 200, confirmed.text
    receipt = auth_client.post(
        f"/api/v1/purchase-orders/{order.json()['id']}/receipts",
        headers={"Idempotency-Key": "wh-receipt-1"},
        json={
            "items": [
                {
                    "purchase_item_id": confirmed.json()["items"][0]["id"],
                    "disposition": "qualified",
                    "quantity": "2",
                    "location_id": env["locations"]["INV-A"],
                    "lot_code": "WH-PO-LOT",
                }
            ]
        },
    )
    assert receipt.status_code == 200, receipt.text
    assert receipt.json()["order"]["state"] == "received"
    with db.session() as session:
        event_types = {event.event_type for event in session.scalars(select(WebhookEvent)).all()}
    assert {
        "material.updated",
        "inventory.received",
        "inventory.issued",
        "bom.published",
        "purchase.ordered",
        "purchase.received",
        "purchase.closed",
    } <= event_types
