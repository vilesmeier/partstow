from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from fastapi.testclient import TestClient

from app.core.context import ServiceContext
from app.core.db import Database
from app.core.errors import ConflictError
from app.models import StockMovement
from app.modules.inventory.schemas import IssueRequest
from app.modules.inventory.service import InventoryService
from tests.test_auth_rbac import create_local_user, logged_in_client
from tests.test_inventory import api_create_stock_setup, api_receive
from tests.test_material import (
    create_category,
    create_location,
    create_part,
    create_supplier,
)
from tests.test_purchase import purchase_setup
from tests.test_shortage import add_bom_item, create_bom_bundle, release_version


def test_project_issue_links_validation_reversal_and_project_history(auth_client: TestClient, app):
    env = api_create_stock_setup(auth_client, suffix="ISS")
    received = api_receive(
        auth_client,
        part_id=env["part_id"],
        location_id=env["locations"]["INV-A"],
        lot_code="ISS-LOT",
        quantity="10",
    )
    stock_item_id = received["stock_item"]["id"]

    project_a, _bom_a, version_a = create_bom_bundle(auth_client, "ISSA")
    add_bom_item(
        auth_client,
        version_a["id"],
        part_id=env["part_id"],
        designators="Q1",
        quantity="1",
        unit="pcs",
    )
    release_version(auth_client, version_a["id"])
    project_b, _bom_b, version_b = create_bom_bundle(auth_client, "ISSB")

    valid = auth_client.post(
        "/api/v1/inventory/issue",
        json={
            "stock_item_id": stock_item_id,
            "quantity": "2",
            "reason": "Project build",
            "project_id": project_a["id"],
            "bom_version_id": version_a["id"],
        },
    )
    assert valid.status_code == 200, valid.text
    movement = valid.json()["movement"]
    assert movement["project_id"] == project_a["id"]
    assert movement["project_code"] == "ISSA"
    assert movement["bom_version_id"] == version_a["id"]
    assert movement["bom_version"] == "A"
    assert movement["bom_code"] == "MAIN"
    assert valid.json()["stock_item"]["quantity"] == "8"

    reversed_response = auth_client.post(
        "/api/v1/inventory/reverse",
        json={"movement_id": movement["id"], "reason": "Wrong project charge"},
    )
    assert reversed_response.status_code == 200, reversed_response.text
    reversal = reversed_response.json()["movements"][0]
    assert reversal["type"] == "reversal"
    assert reversal["project_id"] == project_a["id"]
    assert reversal["bom_version_id"] == version_a["id"]
    assert auth_client.get(f"/api/v1/stock/{stock_item_id}").json()["quantity"] == "10"

    missing_project = auth_client.post(
        "/api/v1/inventory/issue",
        json={
            "stock_item_id": stock_item_id,
            "quantity": "1",
            "bom_version_id": version_a["id"],
        },
    )
    assert missing_project.status_code == 422
    assert missing_project.json()["code"] == "project_required_for_bom_version"
    unknown_project = auth_client.post(
        "/api/v1/inventory/issue",
        json={
            "stock_item_id": stock_item_id,
            "quantity": "1",
            "project_id": "missing",
        },
    )
    assert unknown_project.status_code == 404
    mismatch = auth_client.post(
        "/api/v1/inventory/issue",
        json={
            "stock_item_id": stock_item_id,
            "quantity": "1",
            "project_id": project_a["id"],
            "bom_version_id": version_b["id"],
        },
    )
    assert mismatch.status_code == 422
    assert mismatch.json()["code"] == "bom_version_project_mismatch"
    archived_project = auth_client.post(f"/api/v1/projects/{project_b['id']}/archive")
    assert archived_project.status_code == 200
    archived_issue = auth_client.post(
        "/api/v1/inventory/issue",
        json={
            "stock_item_id": stock_item_id,
            "quantity": "1",
            "project_id": project_b["id"],
            "bom_version_id": version_b["id"],
        },
    )
    assert archived_issue.status_code == 409
    assert archived_issue.json()["code"] == "project_archived"
    assert auth_client.get(f"/api/v1/stock/{stock_item_id}").json()["quantity"] == "10"

    create_local_user(auth_client, "issue-operator", "Operator")
    create_local_user(auth_client, "issue-viewer", "Viewer")
    with logged_in_client(app, "issue-operator", "User-password-123") as operator:
        operator_issue = operator.post(
            "/api/v1/inventory/issue",
            json={
                "stock_item_id": stock_item_id,
                "quantity": "1",
                "project_id": project_a["id"],
                "bom_version_id": version_a["id"],
            },
        )
        assert operator_issue.status_code == 200, operator_issue.text
    with logged_in_client(app, "issue-viewer", "User-password-123") as viewer:
        denied = viewer.post(
            "/api/v1/inventory/issue",
            json={
                "stock_item_id": stock_item_id,
                "quantity": "1",
                "project_id": project_a["id"],
                "bom_version_id": version_a["id"],
            },
        )
        assert denied.status_code == 403

    project_movements = auth_client.get(
        "/api/v1/movements", params={"project_id": project_a["id"], "page_size": 100}
    )
    assert project_movements.status_code == 200
    rows = project_movements.json()["items"]
    assert {row["type"] for row in rows} == {"issue", "reversal"}
    assert all(row["project_id"] == project_a["id"] for row in rows)
    part_movements = auth_client.get(
        "/api/v1/movements", params={"part_id": env["part_id"], "page_size": 100}
    ).json()["items"]
    linked = [row for row in part_movements if row["project_id"] == project_a["id"]]
    assert len(linked) == len(rows)
    assert all(row["bom_version"] == "A" for row in linked)


def test_alternatives_are_directional_do_not_change_stock_and_bom_replacement(
    auth_client: TestClient, app
):
    category = create_category(auth_client, "ALT", "Alternatives")
    part_a = create_part(
        auth_client,
        internal_code="ALT-A",
        name="Alternative A",
        category_id=category["id"],
        base_unit="pcs",
        quantity_scale=0,
    )
    part_b = create_part(
        auth_client,
        internal_code="ALT-B",
        name="Alternative B",
        category_id=category["id"],
        base_unit="pcs",
        quantity_scale=0,
    )
    create_part(
        auth_client,
        internal_code="ALT-C",
        name="Alternative C",
        category_id=category["id"],
        base_unit="pcs",
        quantity_scale=0,
    )
    location = create_location(auth_client, "ALT-LOC", "Alternative Stock")
    api_receive(
        auth_client,
        part_id=part_b["id"],
        location_id=location["id"],
        lot_code="ALT-B-LOT",
        quantity="5",
    )
    assert auth_client.get(f"/api/v1/parts/{part_a['id']}").json()["available_stock"] == "0"

    created = auth_client.post(
        f"/api/v1/parts/{part_a['id']}/alternatives",
        json={"alternative_part_id": part_b["id"], "note": "Form fit function"},
    )
    assert created.status_code == 201, created.text
    link = created.json()
    assert link["alternative"]["internal_code"] == "ALT-B"
    assert link["note"] == "Form fit function"
    listed = auth_client.get(f"/api/v1/parts/{part_a['id']}/alternatives")
    assert listed.status_code == 200
    assert [row["id"] for row in listed.json()] == [link["id"]]
    assert auth_client.get(f"/api/v1/parts/{part_a['id']}").json()["available_stock"] == "0"
    assert auth_client.get(f"/api/v1/parts/{part_b['id']}").json()["available_stock"] == "5"

    self_link = auth_client.post(
        f"/api/v1/parts/{part_a['id']}/alternatives",
        json={"alternative_part_id": part_a["id"]},
    )
    assert self_link.status_code == 422
    assert self_link.json()["code"] == "alternative_self_reference"
    duplicate = auth_client.post(
        f"/api/v1/parts/{part_a['id']}/alternatives",
        json={"alternative_part_id": part_b["id"]},
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["code"] == "alternative_exists"
    reverse = auth_client.post(
        f"/api/v1/parts/{part_b['id']}/alternatives",
        json={"alternative_part_id": part_a["id"]},
    )
    assert reverse.status_code == 201, reverse.text
    reverse_link_id = reverse.json()["id"]

    updated = auth_client.patch(
        f"/api/v1/parts/{part_a['id']}/alternatives/{link['id']}",
        json={"note": "Updated note"},
    )
    assert updated.status_code == 200
    assert updated.json()["note"] == "Updated note"

    create_local_user(auth_client, "alt-viewer", "Viewer")
    with logged_in_client(app, "alt-viewer", "User-password-123") as viewer:
        denied = viewer.post(
            f"/api/v1/parts/{part_a['id']}/alternatives",
            json={"alternative_part_id": part_b["id"]},
        )
        assert denied.status_code == 403

    _project, _bom, version = create_bom_bundle(auth_client, "ALTBOM")
    item = add_bom_item(
        auth_client,
        version["id"],
        part_id=part_a["id"],
        designators="U1",
        quantity="1",
        unit="pcs",
    )
    replaced = auth_client.patch(
        f"/api/v1/bom-versions/{version['id']}/items/{item['id']}",
        json={"part_id": part_b["id"]},
    )
    assert replaced.status_code == 200, replaced.text
    assert replaced.json()["part"]["internal_code"] == "ALT-B"
    released = release_version(auth_client, version["id"])
    assert released["items"][0]["snapshot"]["part"]["internal_code"] == "ALT-B"
    locked = auth_client.patch(
        f"/api/v1/bom-versions/{version['id']}/items/{item['id']}",
        json={"part_id": part_a["id"]},
    )
    assert locked.status_code == 409

    delete_blocked = auth_client.delete(f"/api/v1/parts/{part_a['id']}")
    assert delete_blocked.status_code == 409
    assert delete_blocked.json()["code"] == "part_in_use"
    deleted = auth_client.delete(f"/api/v1/parts/{part_a['id']}/alternatives/{link['id']}")
    assert deleted.status_code == 204
    assert auth_client.get(f"/api/v1/parts/{part_a['id']}/alternatives").json() == []
    deleted_reverse = auth_client.delete(
        f"/api/v1/parts/{part_b['id']}/alternatives/{reverse_link_id}"
    )
    assert deleted_reverse.status_code == 204
    deleted_part = auth_client.delete(f"/api/v1/parts/{part_a['id']}")
    assert deleted_part.status_code == 204, deleted_part.text


def test_part_channel_and_purchase_reference_guards(auth_client: TestClient):
    category = create_category(auth_client, "GRD", "Guards")
    bom_part = create_part(
        auth_client,
        internal_code="GRD-BOM",
        name="BOM referenced",
        category_id=category["id"],
        base_unit="pcs",
        quantity_scale=0,
    )
    _project, _bom, version = create_bom_bundle(auth_client, "GRDBOM")
    add_bom_item(
        auth_client,
        version["id"],
        part_id=bom_part["id"],
        designators="R1",
        quantity="1",
        unit="pcs",
    )
    blocked = auth_client.delete(f"/api/v1/parts/{bom_part['id']}")
    assert blocked.status_code == 409
    assert blocked.json()["details"]["bom_items"] == 1

    env = purchase_setup(auth_client, suffix="GRDP", stock="")
    part = auth_client.get(f"/api/v1/parts/{env['part_id']}").json()
    purchase_request = auth_client.post(
        "/api/v1/purchase-requests",
        json={"part_id": env["part_id"], "quantity": "1"},
    )
    assert purchase_request.status_code == 201, purchase_request.text
    blocked_part = auth_client.delete(f"/api/v1/parts/{env['part_id']}")
    assert blocked_part.status_code == 409
    assert blocked_part.json()["details"]["purchase_requests"] == 1
    blocked_unit = auth_client.patch(
        f"/api/v1/parts/{env['part_id']}",
        json={"revision": part["revision"], "base_unit": "kg", "quantity_scale": 0},
    )
    assert blocked_unit.status_code == 409
    assert blocked_unit.json()["code"] == "part_has_purchase_history"

    supplier = create_supplier(auth_client, "Guard Supplier")
    channel = auth_client.post(
        f"/api/v1/parts/{bom_part['id']}/supplier-parts",
        json={"supplier_id": supplier["id"], "sku": "GRD-SKU"},
    )
    assert channel.status_code == 201, channel.text
    order = auth_client.post(
        "/api/v1/purchase-orders",
        json={
            "supplier_id": supplier["id"],
            "items": [
                {
                    "part_id": bom_part["id"],
                    "quantity": "1",
                    "supplier_part_id": channel.json()["id"],
                }
            ],
        },
    )
    assert order.status_code == 201, order.text
    blocked_channel = auth_client.delete(
        f"/api/v1/parts/{bom_part['id']}/supplier-parts/{channel.json()['id']}"
    )
    assert blocked_channel.status_code == 409
    assert blocked_channel.json()["code"] == "supplier_part_in_use"


def test_project_linked_issue_concurrency_never_creates_negative_stock(
    db: Database, auth_client: TestClient
):
    env = api_create_stock_setup(auth_client, suffix="ISSC")
    received = api_receive(
        auth_client,
        part_id=env["part_id"],
        location_id=env["locations"]["INV-A"],
        lot_code="ISSC-LOT",
        quantity="10",
    )
    stock_item_id = received["stock_item"]["id"]
    project, _bom, version = create_bom_bundle(auth_client, "ISSC")
    add_bom_item(
        auth_client,
        version["id"],
        part_id=env["part_id"],
        designators="Q1",
        quantity="1",
        unit="pcs",
    )
    release_version(auth_client, version["id"])
    service = InventoryService(db)
    barrier = Barrier(2)

    def attempt(quantity: str, key: str):
        barrier.wait()
        try:
            response = service.issue(
                ServiceContext(actor_id=None, request_id=f"req-{key}", ip_address="127.0.0.1"),
                IssueRequest(
                    stock_item_id=stock_item_id,
                    quantity=quantity,
                    project_id=project["id"],
                    bom_version_id=version["id"],
                ),
                idempotency_key=key,
            )
            return ("ok", response.stock_item.quantity)
        except ConflictError as exc:
            return ("conflict", exc.code)

    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [
            executor.submit(attempt, "8", "concat-a"),
            executor.submit(attempt, "7", "concat-b"),
        ]
        results = [future.result(timeout=30) for future in futures]

    assert sorted(result[0] for result in results) == ["conflict", "ok"]
    assert int(auth_client.get(f"/api/v1/stock/{stock_item_id}").json()["quantity"]) in {2, 3}
    with db.session() as session:
        movements = session.query(StockMovement).filter(StockMovement.type == "issue").all()
        assert len(movements) == 1
        assert movements[0].project_id == project["id"]
        assert movements[0].bom_version_id == version["id"]
