from __future__ import annotations

from fastapi.testclient import TestClient

from tests.test_auth_rbac import create_local_user, logged_in_client
from tests.test_inventory import api_create_stock_setup, api_receive
from tests.test_material import create_supplier


def purchase_setup(
    client: TestClient,
    *,
    suffix: str = "P",
    stock: str = "10",
    min_stock: str | None = None,
) -> dict:
    env = api_create_stock_setup(client, suffix=suffix, min_stock=min_stock)
    if stock:
        api_receive(
            client,
            part_id=env["part_id"],
            location_id=env["locations"]["INV-A"],
            lot_code=f"LOT-{suffix}",
            quantity=stock,
        )
    supplier = create_supplier(client, f"Supplier {suffix}")
    channel = client.post(
        f"/api/v1/parts/{env['part_id']}/supplier-parts",
        json={
            "supplier_id": supplier["id"],
            "sku": f"SKU-{suffix}",
            "url": f"https://shop.example.com/{suffix}",
        },
    )
    assert channel.status_code == 201, channel.text
    env["supplier"] = supplier
    env["channel"] = channel.json()
    return env


def create_request(client: TestClient, part_id: str, quantity: str, **payload) -> dict:
    response = client.post(
        "/api/v1/purchase-requests",
        json={"part_id": part_id, "quantity": quantity, **payload},
    )
    assert response.status_code == 201, response.text
    return response.json()


def confirm_request(client: TestClient, request_id: str) -> dict:
    response = client.post(f"/api/v1/purchase-requests/{request_id}/confirm")
    assert response.status_code == 200, response.text
    return response.json()


def test_purchase_request_lifecycle_and_permissions(auth_client: TestClient, app):
    env = purchase_setup(auth_client, suffix="REQ", stock="2")
    create_local_user(auth_client, "buyer-viewer", "Viewer")
    create_local_user(auth_client, "buyer-operator", "Operator")
    create_local_user(auth_client, "buyer-editor", "Editor")

    with logged_in_client(app, "buyer-viewer", "User-password-123") as viewer:
        assert viewer.get("/api/v1/purchase-requests").status_code == 200
        denied = viewer.post(
            "/api/v1/purchase-requests",
            json={"part_id": env["part_id"], "quantity": "1"},
        )
        assert denied.status_code == 403
        assert viewer.get("/api/v1/purchase-orders").status_code == 200
        assert viewer.post("/api/v1/purchase-requests/from-low-stock", json={}).status_code == 403

    with logged_in_client(app, "buyer-operator", "User-password-123") as operator:
        denied = operator.post(
            "/api/v1/purchase-requests",
            json={"part_id": env["part_id"], "quantity": "1"},
        )
        assert denied.status_code == 403
        denied_order = operator.post(
            "/api/v1/purchase-orders",
            json={
                "supplier_id": env["supplier"]["id"],
                "items": [{"part_id": env["part_id"], "quantity": "1"}],
            },
        )
        assert denied_order.status_code == 403

    requested = create_request(auth_client, env["part_id"], "3", notes="Initial request")
    assert requested["state"] == "open"
    assert requested["source_type"] == "manual"
    assert requested["requested_qty"] == "3"
    assert requested["source_demand_qty"] == "3"
    assert requested["allocated_qty"] == "0"
    assert requested["remaining_qty"] == "3"
    assert requested["notes"] == "Initial request"
    request_id = requested["id"]

    edited = auth_client.patch(
        f"/api/v1/purchase-requests/{request_id}",
        json={"quantity": "4", "notes": "Adjusted"},
    )
    assert edited.status_code == 200, edited.text
    assert edited.json()["requested_qty"] == "4"
    assert edited.json()["source_demand_qty"] == "4"
    assert edited.json()["notes"] == "Adjusted"

    confirmed = confirm_request(auth_client, request_id)
    assert confirmed["state"] == "confirmed"
    assert confirmed["confirmed_at"] is not None
    locked = auth_client.patch(f"/api/v1/purchase-requests/{request_id}", json={"quantity": "5"})
    assert locked.status_code == 409
    assert locked.json()["code"] == "purchase_request_not_open"
    assert auth_client.get(
        "/api/v1/audit-logs",
        params={
            "target_type": "purchase_request",
            "target_id": request_id,
            "page_size": 100,
        },
    ).json()["items"]

    cancelled = auth_client.post(f"/api/v1/purchase-requests/{request_id}/cancel")
    assert cancelled.status_code == 200, cancelled.text
    assert cancelled.json()["state"] == "cancelled"
    assert cancelled.json()["cancelled_at"] is not None
    cannot_cancel = auth_client.post(f"/api/v1/purchase-requests/{request_id}/cancel")
    assert cannot_cancel.status_code == 409

    missing_part = auth_client.post(
        "/api/v1/purchase-requests",
        json={"part_id": "missing", "quantity": "1"},
    )
    assert missing_part.status_code == 404
    bad_precision = auth_client.post(
        "/api/v1/purchase-requests",
        json={"part_id": env["part_id"], "quantity": "1.5"},
    )
    assert bad_precision.status_code == 422
    assert bad_precision.json()["code"] == "invalid_quantity"

    part = auth_client.get(f"/api/v1/parts/{env['part_id']}").json()
    inactive = auth_client.patch(
        f"/api/v1/parts/{part['id']}",
        json={"revision": part["revision"], "status": "inactive"},
    )
    assert inactive.status_code == 200, inactive.text
    inactive_request = auth_client.post(
        "/api/v1/purchase-requests",
        json={"part_id": env["part_id"], "quantity": "1"},
    )
    assert inactive_request.status_code == 422
    assert inactive_request.json()["code"] == "part_not_purchasable"

    with logged_in_client(app, "buyer-editor", "User-password-123") as editor:
        editor_request = editor.post(
            "/api/v1/purchase-requests",
            json={"part_id": env["part_id"], "quantity": "1"},
        )
        # The part was intentionally made inactive above.
        assert editor_request.status_code == 422


def test_low_stock_request_generation_dedupe_and_cancellation(
    auth_client: TestClient,
):
    env = purchase_setup(auth_client, suffix="LOW", stock="2", min_stock="5")

    generated = auth_client.post("/api/v1/purchase-requests/from-low-stock", json={})
    assert generated.status_code == 201, generated.text
    body = generated.json()
    assert len(body["created"]) == 1
    assert body["skipped"] == []
    created = body["created"][0]
    assert created["source_type"] == "low_stock"
    assert created["requested_qty"] == "3"
    assert created["source_demand_qty"] == "5"
    assert created["source_ref"]["min_stock"] == "5"
    assert created["source_ref"]["available_stock"] == "2"
    request_id = created["id"]

    second = auth_client.post("/api/v1/purchase-requests/from-low-stock", json={})
    assert second.status_code == 201
    assert second.json()["created"] == []
    assert second.json()["skipped"][0]["reason"] == "existing_request"

    selected = auth_client.post(
        "/api/v1/purchase-requests/from-low-stock",
        json={"part_ids": ["missing"]},
    )
    assert selected.status_code == 201
    assert selected.json()["created"] == []
    assert selected.json()["skipped"][0]["reason"] == "part_not_found"

    cancelled = auth_client.post(f"/api/v1/purchase-requests/{request_id}/cancel")
    assert cancelled.status_code == 200
    regenerated = auth_client.post("/api/v1/purchase-requests/from-low-stock", json={})
    assert regenerated.status_code == 201
    assert len(regenerated.json()["created"]) == 1
    assert regenerated.json()["created"][0]["requested_qty"] == "3"

    stocked = auth_client.get(f"/api/v1/parts/{env['part_id']}").json()
    assert stocked["min_stock"] == "5"


def test_manual_orders_draft_edit_confirm_cancel_and_adjust(auth_client: TestClient):
    env = purchase_setup(auth_client, suffix="ORD", stock="")
    supplier_id = env["supplier"]["id"]
    created = auth_client.post(
        "/api/v1/purchase-orders",
        json={
            "supplier_id": supplier_id,
            "order_no": "PO-100",
            "notes": "Draft",
            "items": [
                {
                    "part_id": env["part_id"],
                    "quantity": "4",
                    "supplier_part_id": env["channel"]["id"],
                    "url": "https://shop.example.com/po-100",
                }
            ],
        },
    )
    assert created.status_code == 201, created.text
    order = created.json()
    assert order["state"] == "draft"
    assert order["supplier_name"] == "Supplier ORD"
    assert order["item_count"] == 1
    assert order["ordered_at"] is None
    item = order["items"][0]
    assert item["qty_ordered"] == "4"
    assert item["qty_pending"] == "4"
    assert item["supplier_sku"] == "SKU-ORD"
    order_id = order["id"]

    duplicate_no = auth_client.post(
        "/api/v1/purchase-orders",
        json={
            "supplier_id": supplier_id,
            "order_no": "PO-100",
            "items": [{"part_id": env["part_id"], "quantity": "1"}],
        },
    )
    assert duplicate_no.status_code == 409
    assert duplicate_no.json()["code"] == "purchase_order_no_exists"
    missing_channel_validation = auth_client.post(
        "/api/v1/purchase-orders",
        json={
            "supplier_id": supplier_id,
            "items": [
                {
                    "part_id": env["part_id"],
                    "quantity": "1",
                    "supplier_part_id": "missing",
                }
            ],
        },
    )
    assert missing_channel_validation.status_code == 404

    updated = auth_client.patch(
        f"/api/v1/purchase-orders/{order_id}",
        json={
            "order_no": "PO-101",
            "notes": "Edited",
            "items": [{"part_id": env["part_id"], "quantity": "6"}],
        },
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["order_no"] == "PO-101"
    assert updated.json()["notes"] == "Edited"
    assert updated.json()["items"][0]["qty_ordered"] == "6"
    assert updated.json()["items"][0]["supplier_part_id"] is None

    confirmed = auth_client.post(f"/api/v1/purchase-orders/{order_id}/confirm", json={})
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["state"] == "ordered"
    assert confirmed.json()["ordered_at"] is not None
    cannot_edit = auth_client.patch(
        f"/api/v1/purchase-orders/{order_id}", json={"notes": "Not draft"}
    )
    assert cannot_edit.status_code == 409
    assert cannot_edit.json()["code"] == "purchase_order_not_draft"

    adjusted = auth_client.post(
        f"/api/v1/purchase-orders/{order_id}/adjust",
        json={
            "items": [{"purchase_item_id": item["id"], "quantity": "8"}],
            "reason": "Supplier confirmed larger quantity",
        },
    )
    # The item id changed when the draft items were replaced.
    assert adjusted.status_code == 404
    current_item_id = confirmed.json()["items"][0]["id"]
    adjusted = auth_client.post(
        f"/api/v1/purchase-orders/{order_id}/adjust",
        json={
            "items": [{"purchase_item_id": current_item_id, "quantity": "8"}],
            "reason": "Supplier confirmed larger quantity",
        },
    )
    assert adjusted.status_code == 200, adjusted.text
    assert adjusted.json()["items"][0]["qty_ordered"] == "8"
    assert adjusted.json()["items"][0]["qty_pending"] == "8"
    assert auth_client.get(
        "/api/v1/audit-logs",
        params={
            "action": "purchase_order.adjust",
            "target_id": order_id,
        },
    ).json()["items"]

    cancelled = auth_client.post(f"/api/v1/purchase-orders/{order_id}/cancel")
    assert cancelled.status_code == 200, cancelled.text
    assert cancelled.json()["state"] == "cancelled"
    assert cancelled.json()["cancelled_at"] is not None
    assert cancelled.json()["items"][0]["qty_pending"] == "0"
    assert cancelled.json()["items"][0]["qty_cancelled"] == "8"
    cannot_adjust_cancelled = auth_client.post(
        f"/api/v1/purchase-orders/{order_id}/adjust",
        json={
            "items": [{"purchase_item_id": current_item_id, "quantity": "9"}],
            "reason": "No",
        },
    )
    assert cannot_adjust_cancelled.status_code == 409

    listed = auth_client.get(
        "/api/v1/purchase-orders",
        params={"state": "cancelled", "part_id": env["part_id"], "q": "PO-101"},
    )
    assert listed.status_code == 200
    assert [row["id"] for row in listed.json()["items"]] == [order_id]


def test_merge_preview_shared_stock_in_transit_and_order_allocation(
    auth_client: TestClient,
):
    env = purchase_setup(auth_client, suffix="MERGE", stock="10")
    part_id = env["part_id"]
    channel_id = env["channel"]["id"]
    first = create_request(auth_client, part_id, "8")
    second = create_request(auth_client, part_id, "8")
    first_id, second_id = first["id"], second["id"]

    unconfirmed = auth_client.post(
        "/api/v1/purchase-requests/merge-preview",
        json={"request_ids": [first_id, second_id], "basis": "projected"},
    )
    assert unconfirmed.status_code == 409
    assert unconfirmed.json()["code"] == "purchase_request_not_confirmed"
    confirm_request(auth_client, first_id)
    confirm_request(auth_client, second_id)

    preview = auth_client.post(
        "/api/v1/purchase-requests/merge-preview",
        json={"request_ids": [first_id, second_id], "basis": "projected"},
    )
    assert preview.status_code == 200, preview.text
    body = preview.json()
    assert body["basis"] == "projected"
    group = body["parts"][0]
    assert group["source_demand_qty"] == "16"
    assert group["available_qty"] == "10"
    assert group["in_transit_qty"] == "0"
    assert group["before_qty"] == "16"
    assert group["after_qty"] == "6"
    assert group["order_qty"] == "6"
    assert group["uncovered_qty"] == "0"
    assert group["realtime_shortage"] == "6"
    assert group["projected_shortage"] == "6"
    assert sum(int(item["quantity"]) for item in group["allocations"]) == 6
    assert len(group["allocations"]) == 2
    assert len(group["sources"]) == 2

    ordered = auth_client.post(
        "/api/v1/purchase-orders/from-requests",
        json={
            "supplier_id": env["supplier"]["id"],
            "order_no": "PO-MERGE-1",
            "request_ids": [first_id, second_id],
            "basis": "projected",
            "channels": [
                {
                    "part_id": part_id,
                    "supplier_part_id": channel_id,
                    "url": "https://shop.example.com/merge",
                }
            ],
        },
    )
    assert ordered.status_code == 201, ordered.text
    order = ordered.json()
    assert order["state"] == "ordered"
    assert order["ordered_at"] is not None
    assert order["items"][0]["qty_ordered"] == "6"
    assert order["items"][0]["supplier_part_id"] == channel_id
    assert (
        sum(int(allocation["allocated_qty"]) for allocation in order["items"][0]["allocations"])
        == 6
    )
    assert len(order["items"][0]["allocations"]) == 2

    first_after = auth_client.get(f"/api/v1/purchase-requests/{first_id}").json()
    second_after = auth_client.get(f"/api/v1/purchase-requests/{second_id}").json()
    assert first_after["allocated_qty"] == second_after["allocated_qty"] == "3"
    assert first_after["remaining_qty"] == second_after["remaining_qty"] == "5"
    assert first_after["allocations"][0]["order_no"] == "PO-MERGE-1"
    assert first_after["allocations"][0]["supplier_name"] == "Supplier MERGE"

    second_preview = auth_client.post(
        "/api/v1/purchase-requests/merge-preview",
        json={"request_ids": [first_id, second_id], "basis": "projected"},
    )
    assert second_preview.status_code == 200, second_preview.text
    second_group = second_preview.json()["parts"][0]
    assert second_group["source_demand_qty"] == "16"
    assert second_group["available_qty"] == "10"
    assert second_group["in_transit_qty"] == "6"
    assert second_group["before_qty"] == "10"
    assert second_group["after_qty"] == "0"
    assert second_group["order_qty"] == "0"
    assert second_group["projected_shortage"] == "0"
    assert second_group["realtime_shortage"] == "6"

    nothing = auth_client.post(
        "/api/v1/purchase-orders/from-requests",
        json={
            "supplier_id": env["supplier"]["id"],
            "order_no": "PO-MERGE-2",
            "request_ids": [first_id, second_id],
            "basis": "projected",
        },
    )
    assert nothing.status_code == 409
    assert nothing.json()["code"] == "nothing_to_order"
