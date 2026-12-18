from __future__ import annotations

from fastapi.testclient import TestClient

from tests.test_purchase import purchase_setup
from tests.test_purchase_receipts import (
    create_confirmed_order,
    receipt_payload,
)
from tests.test_shortage import add_bom_item, create_bom_bundle, release_version


def test_part_detail_purchase_project_references_and_dashboard_summary(
    auth_client: TestClient,
):
    env = purchase_setup(auth_client, suffix="PD", stock="10")
    part_id = env["part_id"]
    _project, _bom, version = create_bom_bundle(auth_client, "PD")
    add_bom_item(
        auth_client,
        version["id"],
        part_id=part_id,
        designators="Q1",
        quantity="1",
        unit="pcs",
    )
    add_bom_item(
        auth_client,
        version["id"],
        designators="X1",
        quantity="1",
        raw_mpn="UNMATCHED-PD",
    )
    release_version(auth_client, version["id"])

    order = create_confirmed_order(auth_client, env, "5", order_no="PO-PD")
    order_id = order["id"]
    order_item_id = order["items"][0]["id"]
    open_request = auth_client.post(
        "/api/v1/purchase-requests",
        json={"part_id": part_id, "quantity": "2"},
    )
    assert open_request.status_code == 201

    detail = auth_client.get(f"/api/v1/parts/{part_id}")
    assert detail.status_code == 200, detail.text
    body = detail.json()
    assert body["available_stock"] == "10"
    assert body["in_transit"] == "5"
    assert len(body["project_references"]) == 1
    reference = body["project_references"][0]
    assert reference["project_code"] == "PD"
    assert reference["bom_code"] == "MAIN"
    assert reference["version"] == "A"
    assert reference["state"] == "released"
    assert reference["designators"] == "Q1"
    assert reference["quantity"] == "1"
    assert reference["unit"] == "pcs"
    assert body["purchase_history"]
    history = body["purchase_history"][0]
    assert history["order_id"] == order_id
    assert history["order_no"] == "PO-PD"
    assert history["order_state"] == "ordered"
    assert history["supplier_name"] == "Supplier PD"
    assert history["supplier_sku"] == "SKU-PD"
    assert history["qty_ordered"] == "5"
    assert history["qty_received"] == "0"
    assert history["qty_pending"] == "5"

    received = auth_client.post(
        f"/api/v1/purchase-orders/{order_id}/receipts",
        json=receipt_payload(order_item_id, env["locations"]["INV-A"], "PD-LOT", "2"),
    )
    assert received.status_code == 200, received.text
    detail_after = auth_client.get(f"/api/v1/parts/{part_id}").json()
    assert detail_after["available_stock"] == "12"
    assert detail_after["in_transit"] == "3"
    history_after = detail_after["purchase_history"][0]
    assert history_after["order_state"] == "partially_received"
    assert history_after["qty_received"] == "2"
    assert history_after["qty_pending"] == "3"

    listed = auth_client.get("/api/v1/parts", params={"q": "INV-PART-PD", "page_size": 10}).json()
    assert listed["items"][0]["in_transit"] == "3"

    dashboard = auth_client.get("/api/v1/dashboard")
    assert dashboard.status_code == 200, dashboard.text
    dashboard_body = dashboard.json()
    assert dashboard_body["active_project_count"] == 1
    assert dashboard_body["pending_bom_item_count"] == 1
    assert dashboard_body["open_purchase_request_count"] == 1
    assert dashboard_body["awaiting_receipt_order_count"] == 1
    assert [item["id"] for item in dashboard_body["awaiting_receipt_orders"]] == [order_id]
    assert dashboard_body["awaiting_receipt_orders"][0]["state"] == "partially_received"
    assert {item["unit"]: item["quantity"] for item in dashboard_body["in_transit_by_unit"]} == {
        "pcs": "3"
    }
