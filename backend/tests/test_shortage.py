from __future__ import annotations

from fastapi.testclient import TestClient

from tests.test_auth_rbac import create_local_user, logged_in_client
from tests.test_inventory import api_receive
from tests.test_material import create_category, create_location, create_part
from tests.test_purchase import purchase_setup


def create_bom_bundle(client: TestClient, project_code: str) -> tuple[dict, dict, dict]:
    project = client.post(
        "/api/v1/projects", json={"code": project_code, "name": f"Project {project_code}"}
    )
    assert project.status_code == 201, project.text
    bom = client.post(
        f"/api/v1/projects/{project.json()['id']}/boms",
        json={"code": "MAIN", "name": "Main Board"},
    )
    assert bom.status_code == 201, bom.text
    version = client.post(f"/api/v1/boms/{bom.json()['id']}/versions", json={"version": "A"})
    assert version.status_code == 201, version.text
    return project.json(), bom.json(), version.json()


def add_bom_item(client: TestClient, version_id: str, **payload) -> dict:
    response = client.post(f"/api/v1/bom-versions/{version_id}/items", json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def release_version(client: TestClient, version_id: str) -> dict:
    response = client.post(f"/api/v1/bom-versions/{version_id}/release")
    assert response.status_code == 200, response.text
    return response.json()


def confirm_manual_order(client: TestClient, env: dict, quantity: str, order_no: str) -> dict:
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


def test_shortage_t06_includes_stock_in_transit_and_both_bases(
    auth_client: TestClient,
):
    env = purchase_setup(auth_client, suffix="S06", stock="20")
    confirm_manual_order(auth_client, env, "10", "PO-S06")
    project, _bom, version = create_bom_bundle(auth_client, "S06")
    add_bom_item(
        auth_client,
        version["id"],
        part_id=env["part_id"],
        designators="Q1",
        quantity="8",
        unit="pcs",
    )
    released = release_version(auth_client, version["id"])
    assert released["state"] == "released"

    response = auth_client.get(
        f"/api/v1/bom-versions/{version['id']}/shortage",
        params={"planned_quantity": 3},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["project_code"] == "S06"
    assert body["bom_code"] == "MAIN"
    assert body["version"] == "A"
    assert body["planned_quantity"] == 3
    assert body["pending"] == []
    assert len(body["parts"]) == 1
    part = body["parts"][0]
    assert part["part_id"] == env["part_id"]
    assert part["per_unit_quantity"] == "8"
    assert part["requirement"] == "24"
    assert part["physical_stock"] == "20"
    assert part["available_stock"] == "20"
    assert part["in_transit"] == "10"
    assert part["realtime_shortage"] == "4"
    assert part["projected_shortage"] == "0"
    assert part["designators"] == ["Q1"]
    assert len(part["bom_item_ids"]) == 1
    assert part["stock_locations"][0]["location_code"] == "INV-A-S06"
    assert part["stock_locations"][0]["quantity"] == "20"
    assert project["id"] == body["project_id"]


def test_shortage_units_precision_unmatched_pending_and_permissions(auth_client: TestClient, app):
    category = create_category(auth_client, "SUNIT", "Shortage Units")
    part = create_part(
        auth_client,
        internal_code="SH-MM",
        name="Length Part",
        category_id=category["id"],
        base_unit="mm",
        quantity_scale=2,
    )
    location = create_location(auth_client, "SH-LOC", "Shortage Stock", availability="normal")
    api_receive(
        auth_client,
        part_id=part["id"],
        location_id=location["id"],
        lot_code="SH-LOT",
        quantity="20",
    )
    _project, _bom, version = create_bom_bundle(auth_client, "SUNIT")
    add_bom_item(
        auth_client,
        version["id"],
        part_id=part["id"],
        designators="L1",
        quantity="1.5",
        unit="cm",
    )
    add_bom_item(
        auth_client,
        version["id"],
        part_id=part["id"],
        designators="L2",
        quantity="1",
        unit="kg",
    )
    add_bom_item(
        auth_client,
        version["id"],
        part_id=part["id"],
        designators="L3",
        quantity="0.001",
        unit="mm",
    )
    add_bom_item(
        auth_client,
        version["id"],
        designators="U1",
        quantity="1",
        raw_mpn="UNKNOWN-MPN",
        raw_name="Unmatched line",
    )
    release_version(auth_client, version["id"])
    response = auth_client.get(
        f"/api/v1/bom-versions/{version['id']}/shortage",
        params={"planned_quantity": 2},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert len(body["parts"]) == 1
    shortage_part = body["parts"][0]
    assert shortage_part["per_unit_quantity"] == "15.00"
    assert shortage_part["requirement"] == "30.00"
    assert shortage_part["available_stock"] == "20.00"
    assert shortage_part["physical_stock"] == "20.00"
    assert shortage_part["realtime_shortage"] == "10.00"
    assert shortage_part["projected_shortage"] == "10.00"
    pending = {item["designators"]: item for item in body["pending"]}
    assert set(pending) == {"L2", "L3", "U1"}
    assert pending["L2"]["reason"] == "unit_incompatible"
    assert pending["L2"]["part_name"] == "Length Part"
    assert pending["L3"]["reason"] == "quantity_precision"
    assert pending["U1"]["reason"] == "unmatched_part"
    assert pending["U1"]["part_id"] is None
    assert pending["U1"]["raw_mpn"] == "UNKNOWN-MPN"

    create_local_user(auth_client, "shortage-viewer", "Viewer")
    with logged_in_client(app, "shortage-viewer", "User-password-123") as viewer:
        assert (
            viewer.get(
                f"/api/v1/bom-versions/{version['id']}/shortage",
                params={"planned_quantity": 1},
            ).status_code
            == 200
        )
        denied = viewer.post(
            f"/api/v1/bom-versions/{version['id']}/purchase-requests",
            json={"planned_quantity": 1, "basis": "projected"},
        )
        assert denied.status_code == 403


def test_shortage_t07_merge_recalculation_and_duplicate_source_protection(
    auth_client: TestClient,
):
    env = purchase_setup(auth_client, suffix="S07", stock="")
    project_a, _bom_a, version_a = create_bom_bundle(auth_client, "S07A")
    project_b, _bom_b, version_b = create_bom_bundle(auth_client, "S07B")
    for version in (version_a, version_b):
        add_bom_item(
            auth_client,
            version["id"],
            part_id=env["part_id"],
            designators="Q1",
            quantity="8",
            unit="pcs",
            raw_mpn="SHARED-MPN",
            raw_name="Shared part",
        )
        release_version(auth_client, version["id"])

    first_analysis = auth_client.get(
        f"/api/v1/bom-versions/{version_a['id']}/shortage",
        params={"planned_quantity": 1},
    ).json()
    assert first_analysis["parts"][0]["requirement"] == "8"
    assert first_analysis["parts"][0]["projected_shortage"] == "8"

    too_much = auth_client.post(
        f"/api/v1/bom-versions/{version_a['id']}/purchase-requests",
        json={
            "planned_quantity": 1,
            "basis": "projected",
            "items": [{"part_id": env["part_id"], "quantity": "9"}],
        },
    )
    assert too_much.status_code == 422
    assert too_much.json()["code"] == "quantity_exceeds_shortage"

    converted_a = auth_client.post(
        f"/api/v1/bom-versions/{version_a['id']}/purchase-requests",
        json={
            "planned_quantity": 1,
            "basis": "projected",
            "items": [{"part_id": env["part_id"], "quantity": "8"}],
        },
    )
    assert converted_a.status_code == 201, converted_a.text
    request_a_id = converted_a.json()["created"][0]["purchase_request_id"]
    converted_b = auth_client.post(
        f"/api/v1/bom-versions/{version_b['id']}/purchase-requests",
        json={"planned_quantity": 1, "basis": "projected"},
    )
    assert converted_b.status_code == 201, converted_b.text
    request_b_id = converted_b.json()["created"][0]["purchase_request_id"]

    request_a = auth_client.get(f"/api/v1/purchase-requests/{request_a_id}").json()
    assert request_a["source_type"] == "shortage"
    assert request_a["project_code"] == "S07A"
    assert request_a["bom_version"] == "A"
    assert request_a["bom_code"] == "MAIN"
    assert request_a["planned_quantity"] == 1
    assert request_a["basis"] == "projected"
    assert request_a["source_demand_qty"] == "8"
    assert request_a["requested_qty"] == "8"
    assert request_a["state"] == "open"
    source_ref = request_a["source_ref"]
    assert source_ref["project_id"] == project_a["id"]
    assert source_ref["planned_quantity"] == 1
    assert source_ref["bom_items"][0]["designators"] == "Q1"
    assert source_ref["bom_items"][0]["raw_mpn"] == "SHARED-MPN"
    assert source_ref["realtime_shortage"] == "8"
    assert project_b["id"]

    for request_id in (request_a_id, request_b_id):
        confirmed = auth_client.post(f"/api/v1/purchase-requests/{request_id}/confirm")
        assert confirmed.status_code == 200, confirmed.text

    duplicate_source = auth_client.post(
        f"/api/v1/bom-versions/{version_a['id']}/purchase-requests",
        json={"planned_quantity": 1, "basis": "realtime"},
    )
    assert duplicate_source.status_code == 409
    assert duplicate_source.json()["code"] == "purchase_request_exists"

    api_receive(
        auth_client,
        part_id=env["part_id"],
        location_id=env["locations"]["INV-A"],
        lot_code="S07-SHARED",
        quantity="10",
    )
    analysis_a = auth_client.get(
        f"/api/v1/bom-versions/{version_a['id']}/shortage",
        params={"planned_quantity": 1},
    ).json()
    analysis_b = auth_client.get(
        f"/api/v1/bom-versions/{version_b['id']}/shortage",
        params={"planned_quantity": 1},
    ).json()
    assert analysis_a["parts"][0]["realtime_shortage"] == "0"
    assert analysis_b["parts"][0]["projected_shortage"] == "0"

    preview = auth_client.post(
        "/api/v1/purchase-requests/merge-preview",
        json={
            "request_ids": [request_a_id, request_b_id],
            "basis": "projected",
        },
    )
    assert preview.status_code == 200, preview.text
    group = preview.json()["parts"][0]
    assert group["source_demand_qty"] == "16"
    assert group["available_qty"] == "10"
    assert group["in_transit_qty"] == "0"
    assert group["before_qty"] == "16"
    assert group["after_qty"] == "6"
    assert group["order_qty"] == "6"
    assert group["projected_shortage"] == "6"
    assert len(group["sources"]) == 2
    assert sum(int(item["quantity"]) for item in group["allocations"]) == 6

    ordered = auth_client.post(
        "/api/v1/purchase-orders/from-requests",
        json={
            "supplier_id": env["supplier"]["id"],
            "order_no": "PO-S07-MERGE",
            "request_ids": [request_a_id, request_b_id],
            "basis": "projected",
            "channels": [
                {
                    "part_id": env["part_id"],
                    "supplier_part_id": env["channel"]["id"],
                }
            ],
        },
    )
    assert ordered.status_code == 201, ordered.text
    assert ordered.json()["state"] == "ordered"
    assert ordered.json()["items"][0]["qty_ordered"] == "6"

    after_order = auth_client.post(
        "/api/v1/purchase-requests/merge-preview",
        json={
            "request_ids": [request_a_id, request_b_id],
            "basis": "projected",
        },
    )
    assert after_order.status_code == 200, after_order.text
    after_group = after_order.json()["parts"][0]
    assert after_group["in_transit_qty"] == "6"
    assert after_group["projected_shortage"] == "0"
    assert after_group["after_qty"] == "0"

    final_a = auth_client.get(f"/api/v1/purchase-requests/{request_a_id}").json()
    final_b = auth_client.get(f"/api/v1/purchase-requests/{request_b_id}").json()
    assert final_a["allocated_qty"] == final_b["allocated_qty"] == "3"
    assert final_a["remaining_qty"] == final_b["remaining_qty"] == "5"
