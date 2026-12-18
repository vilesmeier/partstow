from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from fastapi.testclient import TestClient

from app.core.context import ServiceContext
from app.core.db import Database
from app.core.errors import ConflictError
from app.modules.inventory.service import InventoryService
from app.modules.purchase.receipt import PurchaseReceiptService
from app.modules.purchase.schemas import PurchaseReceiptCreate
from tests.test_purchase import purchase_setup


def create_confirmed_order(client: TestClient, env: dict, quantity: str, *, order_no: str) -> dict:
    created = client.post(
        "/api/v1/purchase-orders",
        json={
            "supplier_id": env["supplier"]["id"],
            "order_no": order_no,
            "items": [
                {
                    "part_id": env["part_id"],
                    "quantity": quantity,
                    "supplier_part_id": env["channel"]["id"],
                }
            ],
        },
    )
    assert created.status_code == 201, created.text
    confirmed = client.post(f"/api/v1/purchase-orders/{created.json()['id']}/confirm", json={})
    assert confirmed.status_code == 200, confirmed.text
    return confirmed.json()


def receipt_payload(
    purchase_item_id: str,
    location_id: str,
    lot_code: str,
    quantity: str,
    *,
    disposition: str = "qualified",
    reason: str | None = None,
) -> dict:
    item = {
        "purchase_item_id": purchase_item_id,
        "disposition": disposition,
        "quantity": quantity,
        "location_id": location_id,
        "lot_code": lot_code,
    }
    if reason is not None:
        item["reason"] = reason
    return {"items": [item], "notes": "Receipt test"}


def test_receipts_support_partial_then_full_and_movement_links(
    auth_client: TestClient,
):
    env = purchase_setup(auth_client, suffix="R8", stock="")
    order = create_confirmed_order(auth_client, env, "100", order_no="PO-R8")
    order_id = order["id"]
    item_id = order["items"][0]["id"]
    normal = env["locations"]["INV-A"]

    first = auth_client.post(
        f"/api/v1/purchase-orders/{order_id}/receipts",
        json=receipt_payload(item_id, normal, "PO-R8-L1", "40"),
    )
    assert first.status_code == 200, first.text
    first_body = first.json()
    assert first_body["receipt"]["items"][0]["quantity"] == "40"
    assert first_body["receipt"]["items"][0]["lot_code"] == "PO-R8-L1"
    assert first_body["order"]["state"] == "partially_received"
    assert first_body["order"]["items"][0]["qty_received"] == "40"
    assert first_body["order"]["items"][0]["qty_pending"] == "60"
    first_receipt_item_id = first_body["receipt"]["items"][0]["id"]

    second = auth_client.post(
        f"/api/v1/purchase-orders/{order_id}/receipts",
        json=receipt_payload(item_id, normal, "PO-R8-L2", "60"),
    )
    assert second.status_code == 200, second.text
    second_body = second.json()
    assert second_body["order"]["state"] == "received"
    assert second_body["order"]["items"][0]["qty_received"] == "100"
    assert second_body["order"]["items"][0]["qty_pending"] == "0"
    assert second_body["order"]["closed_at"] is not None

    part = auth_client.get(f"/api/v1/parts/{env['part_id']}").json()
    assert part["available_stock"] == "100"
    assert part["physical_stock"] == "100"

    movements = auth_client.get("/api/v1/movements", params={"part_id": env["part_id"]}).json()[
        "items"
    ]
    receipts = auth_client.get(f"/api/v1/purchase-orders/{order_id}").json()["receipts"]
    receipt_item_ids = {item["id"] for receipt in receipts for item in receipt["items"]}
    assert first_receipt_item_id in receipt_item_ids
    receive_movements = [movement for movement in movements if movement["type"] == "receive"]
    assert len(receive_movements) == 2
    assert {movement["receipt_item_id"] for movement in receive_movements} == receipt_item_ids
    assert all(movement["project_id"] is None for movement in receive_movements)


def test_receipt_idempotency_replay_and_different_payload_conflict(
    auth_client: TestClient,
):
    env = purchase_setup(auth_client, suffix="R9", stock="")
    order = create_confirmed_order(auth_client, env, "10", order_no="PO-R9")
    order_id = order["id"]
    item_id = order["items"][0]["id"]
    payload = receipt_payload(item_id, env["locations"]["INV-A"], "PO-R9-LOT", "5")
    headers = {"Idempotency-Key": "receipt-idem-1"}
    first = auth_client.post(
        f"/api/v1/purchase-orders/{order_id}/receipts",
        json=payload,
        headers=headers,
    )
    assert first.status_code == 200, first.text
    receipt_id = first.json()["receipt"]["id"]

    replay = auth_client.post(
        f"/api/v1/purchase-orders/{order_id}/receipts",
        json=payload,
        headers=headers,
    )
    assert replay.status_code == 200, replay.text
    assert replay.json()["receipt"]["id"] == receipt_id
    order_after_replay = auth_client.get(f"/api/v1/purchase-orders/{order_id}").json()
    assert order_after_replay["items"][0]["qty_received"] == "5"
    assert len(order_after_replay["receipts"]) == 1
    assert auth_client.get(f"/api/v1/parts/{env['part_id']}").json()["available_stock"] == "5"

    different = auth_client.post(
        f"/api/v1/purchase-orders/{order_id}/receipts",
        json=receipt_payload(item_id, env["locations"]["INV-A"], "PO-R9-LOT", "6"),
        headers=headers,
    )
    assert different.status_code == 409
    assert different.json()["code"] == "idempotency_conflict"
    order_after_conflict = auth_client.get(f"/api/v1/purchase-orders/{order_id}").json()
    assert order_after_conflict["items"][0]["qty_received"] == "5"
    assert len(order_after_conflict["receipts"]) == 1


def test_receipt_acceptance_quarantine_rejection_and_overreceipt(
    auth_client: TestClient,
):
    env = purchase_setup(auth_client, suffix="RQ", stock="")
    order = create_confirmed_order(auth_client, env, "10", order_no="PO-RQ")
    order_id = order["id"]
    item_id = order["items"][0]["id"]
    normal = env["locations"]["INV-A"]
    quarantine = env["locations"]["INV-Q"]

    over = auth_client.post(
        f"/api/v1/purchase-orders/{order_id}/receipts",
        json=receipt_payload(item_id, normal, "OVER", "11"),
    )
    assert over.status_code == 409
    assert over.json()["code"] == "over_receipt"

    rejected = auth_client.post(
        f"/api/v1/purchase-orders/{order_id}/receipts",
        json={
            "items": [
                {
                    "purchase_item_id": item_id,
                    "disposition": "rejected",
                    "quantity": "2",
                    "reason": "Damaged in transit",
                }
            ]
        },
    )
    assert rejected.status_code == 200, rejected.text
    rejected_item = rejected.json()["receipt"]["items"][0]
    assert rejected_item["disposition"] == "rejected"
    assert rejected_item["lot_id"] is None
    assert rejected_item["location_id"] is None
    assert rejected.json()["order"]["state"] == "ordered"
    assert rejected.json()["order"]["items"][0]["qty_received"] == "0"

    missing_reason = auth_client.post(
        f"/api/v1/purchase-orders/{order_id}/receipts",
        json={
            "items": [
                {
                    "purchase_item_id": item_id,
                    "disposition": "rejected",
                    "quantity": "1",
                }
            ]
        },
    )
    assert missing_reason.status_code == 422

    wrong_quarantine_location = auth_client.post(
        f"/api/v1/purchase-orders/{order_id}/receipts",
        json=receipt_payload(item_id, normal, "Q-1", "1", disposition="quarantine"),
    )
    assert wrong_quarantine_location.status_code == 422
    assert wrong_quarantine_location.json()["code"] == "location_availability_mismatch"
    wrong_normal_location = auth_client.post(
        f"/api/v1/purchase-orders/{order_id}/receipts",
        json=receipt_payload(item_id, quarantine, "N-1", "1", disposition="qualified"),
    )
    assert wrong_normal_location.status_code == 422
    assert wrong_normal_location.json()["code"] == "location_availability_mismatch"
    missing_lot = auth_client.post(
        f"/api/v1/purchase-orders/{order_id}/receipts",
        json={
            "items": [
                {
                    "purchase_item_id": item_id,
                    "disposition": "qualified",
                    "quantity": "1",
                    "location_id": normal,
                }
            ]
        },
    )
    assert missing_lot.status_code == 422
    assert missing_lot.json()["code"] == "lot_code_required"

    quarantined = auth_client.post(
        f"/api/v1/purchase-orders/{order_id}/receipts",
        json=receipt_payload(item_id, quarantine, "Q-1", "3", disposition="quarantine"),
    )
    assert quarantined.status_code == 200, quarantined.text
    assert quarantined.json()["order"]["state"] == "partially_received"
    part_mid = auth_client.get(f"/api/v1/parts/{env['part_id']}").json()
    assert part_mid["available_stock"] == "0"
    assert part_mid["physical_stock"] == "3"

    qualified = auth_client.post(
        f"/api/v1/purchase-orders/{order_id}/receipts",
        json=receipt_payload(item_id, normal, "N-1", "7"),
    )
    assert qualified.status_code == 200, qualified.text
    assert qualified.json()["order"]["state"] == "received"
    part_final = auth_client.get(f"/api/v1/parts/{env['part_id']}").json()
    assert part_final["available_stock"] == "7"
    assert part_final["physical_stock"] == "10"
    receipt_items = [
        item for receipt in qualified.json()["order"]["receipts"] for item in receipt["items"]
    ]
    assert any(item["disposition"] == "quarantine" for item in receipt_items)
    assert any(item["disposition"] == "rejected" for item in receipt_items)


def test_receipt_failure_rolls_back_the_whole_second_receipt(
    auth_client: TestClient, db: Database, monkeypatch
):
    env = purchase_setup(auth_client, suffix="RT", stock="")
    order = create_confirmed_order(auth_client, env, "100", order_no="PO-RT")
    order_id = order["id"]
    item_id = order["items"][0]["id"]
    normal = env["locations"]["INV-A"]
    first = auth_client.post(
        f"/api/v1/purchase-orders/{order_id}/receipts",
        json=receipt_payload(item_id, normal, "PO-RT-L1", "40"),
    )
    assert first.status_code == 200, first.text

    original = InventoryService.receive_in_session
    calls = {"count": 0}

    def failing_receive(self, session, ctx, payload, **kwargs):
        calls["count"] += 1
        if calls["count"] == 2:
            raise RuntimeError("simulated stock write failure")
        return original(self, session, ctx, payload, **kwargs)

    monkeypatch.setattr(InventoryService, "receive_in_session", failing_receive)
    admin_id = auth_client.get("/api/v1/auth/me").json()["user"]["id"]
    service = PurchaseReceiptService(db)
    payload = PurchaseReceiptCreate.model_validate(
        {
            "items": [
                {
                    "purchase_item_id": item_id,
                    "disposition": "qualified",
                    "quantity": "10",
                    "location_id": normal,
                    "lot_code": "PO-RT-L2",
                },
                {
                    "purchase_item_id": item_id,
                    "disposition": "qualified",
                    "quantity": "20",
                    "location_id": env["locations"]["INV-B"],
                    "lot_code": "PO-RT-L3",
                },
            ]
        }
    )
    try:
        service.confirm_receipt(
            ServiceContext(actor_id=admin_id, request_id="rollback-test", ip_address=None),
            order_id,
            payload,
        )
        raise AssertionError("receipt should have failed")
    except RuntimeError as exc:
        assert "simulated" in str(exc)

    current = auth_client.get(f"/api/v1/purchase-orders/{order_id}").json()
    assert current["state"] == "partially_received"
    assert current["items"][0]["qty_received"] == "40"
    assert current["items"][0]["qty_pending"] == "60"
    assert len(current["receipts"]) == 1
    assert auth_client.get(f"/api/v1/parts/{env['part_id']}").json()["available_stock"] == "40"


def test_cancel_and_close_orders_with_receipts(auth_client: TestClient):
    env = purchase_setup(auth_client, suffix="RC", stock="")
    order = create_confirmed_order(auth_client, env, "10", order_no="PO-RC")
    order_id = order["id"]
    item_id = order["items"][0]["id"]
    normal = env["locations"]["INV-A"]
    received = auth_client.post(
        f"/api/v1/purchase-orders/{order_id}/receipts",
        json=receipt_payload(item_id, normal, "PO-RC-L1", "4"),
    )
    assert received.status_code == 200, received.text
    cannot_cancel = auth_client.post(f"/api/v1/purchase-orders/{order_id}/cancel")
    assert cannot_cancel.status_code == 409
    assert cannot_cancel.json()["code"] == "purchase_order_not_cancellable"
    closed = auth_client.post(f"/api/v1/purchase-orders/{order_id}/close")
    assert closed.status_code == 200, closed.text
    assert closed.json()["state"] == "closed_partial"
    assert closed.json()["closed_at"] is not None
    assert closed.json()["items"][0]["qty_cancelled"] == "6"
    assert closed.json()["items"][0]["qty_pending"] == "0"
    after_close = auth_client.post(
        f"/api/v1/purchase-orders/{order_id}/receipts",
        json=receipt_payload(item_id, normal, "PO-RC-L2", "1"),
    )
    assert after_close.status_code == 409
    assert after_close.json()["code"] == "purchase_order_not_receivable"

    full_order = create_confirmed_order(auth_client, env, "5", order_no="PO-RC-2")
    full_id = full_order["id"]
    full_item_id = full_order["items"][0]["id"]
    full = auth_client.post(
        f"/api/v1/purchase-orders/{full_id}/receipts",
        json=receipt_payload(full_item_id, normal, "PO-RC-L3", "5"),
    )
    assert full.status_code == 200, full.text
    assert full.json()["order"]["state"] == "received"
    cannot_close = auth_client.post(f"/api/v1/purchase-orders/{full_id}/close")
    assert cannot_close.status_code == 409

    draft = auth_client.post(
        "/api/v1/purchase-orders",
        json={
            "supplier_id": env["supplier"]["id"],
            "order_no": "PO-RC-DRAFT",
            "items": [{"part_id": env["part_id"], "quantity": "5"}],
        },
    )
    assert draft.status_code == 201
    cancelled = auth_client.post(f"/api/v1/purchase-orders/{draft.json()['id']}/cancel")
    assert cancelled.status_code == 200
    assert cancelled.json()["state"] == "cancelled"
    assert cancelled.json()["items"][0]["qty_pending"] == "0"
    assert cancelled.json()["items"][0]["qty_cancelled"] == "5"


def test_concurrent_receipts_never_over_receive_or_double_stock(
    auth_client: TestClient, db: Database
):
    env = purchase_setup(auth_client, suffix="RX", stock="")
    order = create_confirmed_order(auth_client, env, "100", order_no="PO-RX")
    order_id = order["id"]
    item_id = order["items"][0]["id"]
    normal = env["locations"]["INV-A"]
    admin_id = auth_client.get("/api/v1/auth/me").json()["user"]["id"]
    barrier = Barrier(2)

    def attempt(lot_code: str, key: str):
        barrier.wait()
        service = PurchaseReceiptService(db)
        payload = PurchaseReceiptCreate.model_validate(
            {
                "items": [
                    {
                        "purchase_item_id": item_id,
                        "disposition": "qualified",
                        "quantity": "60",
                        "location_id": normal,
                        "lot_code": lot_code,
                    }
                ]
            }
        )
        try:
            result = service.confirm_receipt(
                ServiceContext(
                    actor_id=admin_id,
                    request_id=f"receipt-concurrency-{key}",
                    ip_address=None,
                ),
                order_id,
                payload,
                idempotency_key=key,
            )
            return ("ok", result.receipt.id)
        except ConflictError as exc:
            return ("conflict", exc.code)

    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [
            executor.submit(attempt, "PO-RX-L1", "receipt-concurrency-a"),
            executor.submit(attempt, "PO-RX-L2", "receipt-concurrency-b"),
        ]
        results = [future.result(timeout=60) for future in futures]

    assert sorted(result[0] for result in results) == ["conflict", "ok"], results
    current = auth_client.get(f"/api/v1/purchase-orders/{order_id}").json()
    assert current["state"] == "partially_received"
    assert current["items"][0]["qty_received"] == "60"
    assert current["items"][0]["qty_pending"] == "40"
    assert len(current["receipts"]) == 1
    assert auth_client.get(f"/api/v1/parts/{env['part_id']}").json()["available_stock"] == "60"


def test_in_transit_excludes_drafts_cancelled_closed_and_counts_quarantine(
    auth_client: TestClient,
):
    env = purchase_setup(auth_client, suffix="RIT", stock="")
    part_id = env["part_id"]
    draft = auth_client.post(
        "/api/v1/purchase-orders",
        json={
            "supplier_id": env["supplier"]["id"],
            "order_no": "PO-RIT-DRAFT",
            "items": [{"part_id": part_id, "quantity": "7"}],
        },
    )
    assert draft.status_code == 201
    assert auth_client.get(f"/api/v1/parts/{part_id}").json()["in_transit"] == "0"

    order = create_confirmed_order(auth_client, env, "10", order_no="PO-RIT-MAIN")
    order_id = order["id"]
    item_id = order["items"][0]["id"]
    assert auth_client.get(f"/api/v1/parts/{part_id}").json()["in_transit"] == "10"
    quarantine = auth_client.post(
        f"/api/v1/purchase-orders/{order_id}/receipts",
        json=receipt_payload(
            item_id,
            env["locations"]["INV-Q"],
            "RIT-Q",
            "4",
            disposition="quarantine",
        ),
    )
    assert quarantine.status_code == 200, quarantine.text
    mid = auth_client.get(f"/api/v1/parts/{part_id}").json()
    assert mid["available_stock"] == "0"
    assert mid["physical_stock"] == "4"
    assert mid["in_transit"] == "6"
    qualified = auth_client.post(
        f"/api/v1/purchase-orders/{order_id}/receipts",
        json=receipt_payload(item_id, env["locations"]["INV-A"], "RIT-A", "2"),
    )
    assert qualified.status_code == 200, qualified.text
    assert auth_client.get(f"/api/v1/parts/{part_id}").json()["in_transit"] == "4"
    closed = auth_client.post(f"/api/v1/purchase-orders/{order_id}/close")
    assert closed.status_code == 200, closed.text
    assert auth_client.get(f"/api/v1/parts/{part_id}").json()["in_transit"] == "0"

    cancellable = create_confirmed_order(auth_client, env, "3", order_no="PO-RIT-CANCEL")
    assert auth_client.get(f"/api/v1/parts/{part_id}").json()["in_transit"] == "3"
    cancelled = auth_client.post(f"/api/v1/purchase-orders/{cancellable['id']}/cancel")
    assert cancelled.status_code == 200, cancelled.text
    assert auth_client.get(f"/api/v1/parts/{part_id}").json()["in_transit"] == "0"
