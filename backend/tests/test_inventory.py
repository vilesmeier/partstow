from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from fastapi.testclient import TestClient

from app.core.context import ServiceContext
from app.core.db import Database
from app.core.errors import ConflictError
from app.models import Category, Location, Part, StockItem, StockLot, StockMovement
from app.modules.inventory.schemas import IssueRequest, TransferRequest
from app.modules.inventory.service import InventoryService


def api_create_stock_setup(
    client: TestClient,
    *,
    min_stock: str | None = None,
    scale: int = 0,
    unit: str = "pcs",
    suffix: str = "1",
) -> dict:
    code = f"INV-CAT-{suffix}"
    part_code = f"INV-PART-{suffix}"
    category = client.post(
        "/api/v1/categories", json={"code": code, "name": f"Inventory Test {suffix}"}
    )
    assert category.status_code == 201, category.text
    part = client.post(
        "/api/v1/parts",
        json={
            "internal_code": part_code,
            "name": "Inventory Test Part",
            "category_id": category.json()["id"],
            "base_unit": unit,
            "quantity_scale": scale,
            "min_stock": min_stock,
        },
    )
    assert part.status_code == 201, part.text
    locations = {}
    for key, suffix_code, availability in (
        ("INV-A", "A", "normal"),
        ("INV-B", "B", "normal"),
        ("INV-Q", "Q", "quarantine"),
    ):
        location_code = f"INV-{suffix_code}-{suffix}"
        response = client.post(
            "/api/v1/locations",
            json={
                "code": location_code,
                "name": location_code,
                "availability": availability,
            },
        )
        assert response.status_code == 201, response.text
        locations[key] = response.json()["id"]
    return {"part_id": part.json()["id"], "locations": locations, "suffix": suffix}


def api_receive(
    client: TestClient,
    *,
    part_id: str,
    location_id: str,
    lot_code: str,
    quantity: str,
    key: str | None = None,
) -> dict:
    headers = {"Idempotency-Key": key} if key else {}
    response = client.post(
        "/api/v1/inventory/receive",
        headers=headers,
        json={
            "part_id": part_id,
            "location_id": location_id,
            "lot_code": lot_code,
            "quantity": quantity,
        },
    )
    assert response.status_code == 200, response.text
    return response.json()


def direct_stock_setup(db: Database, *, quantity: int = 10) -> dict:
    with db.session() as session:
        category = Category(code="DIRECT", name="Direct")
        part = Part(
            internal_code="DIRECT-PART",
            name="Direct Part",
            category=category,
            base_unit="pcs",
            quantity_scale=0,
        )
        source_location = Location(code="DIRECT-A", name="Direct A")
        target_location = Location(code="DIRECT-B", name="Direct B")
        lot = StockLot(part=part, lot_code="DIRECT-LOT")
        source = StockItem(
            id="00000000-0000-0000-0000-000000000001",
            lot=lot,
            location=source_location,
            quantity=quantity,
            revision=1,
        )
        target = StockItem(
            id="ffffffff-ffff-ffff-ffff-ffffffffffff",
            lot=lot,
            location=target_location,
            quantity=0,
            revision=1,
        )
        session.add_all([category, part, source_location, target_location, lot, source, target])
        session.commit()
        return {
            "source_id": source.id,
            "target_id": target.id,
            "target_location_id": target_location.id,
        }


def test_receive_transfer_issue_quarantine_and_totals(auth_client: TestClient):
    data = api_create_stock_setup(auth_client, min_stock="5")
    part_id = data["part_id"]
    loc_a = data["locations"]["INV-A"]
    loc_b = data["locations"]["INV-B"]
    loc_q = data["locations"]["INV-Q"]

    receive_a = api_receive(
        auth_client,
        part_id=part_id,
        location_id=loc_a,
        lot_code="LOT-A",
        quantity="20",
        key="r-a",
    )
    api_receive(
        auth_client,
        part_id=part_id,
        location_id=loc_b,
        lot_code="LOT-B",
        quantity="10",
        key="r-b",
    )
    transfer = auth_client.post(
        "/api/v1/inventory/transfer",
        headers={"Idempotency-Key": "t-1"},
        json={
            "stock_item_id": receive_a["stock_item"]["id"],
            "location_id": loc_b,
            "quantity": "5",
        },
    )
    assert transfer.status_code == 200, transfer.text
    issue = auth_client.post(
        "/api/v1/inventory/issue",
        headers={"Idempotency-Key": "i-1"},
        json={"stock_item_id": receive_a["stock_item"]["id"], "quantity": "4"},
    )
    assert issue.status_code == 200, issue.text
    quarantine = api_receive(
        auth_client,
        part_id=part_id,
        location_id=loc_q,
        lot_code="LOT-B",
        quantity="7",
        key="r-q",
    )
    assert quarantine["stock_item"]["location_availability"] == "quarantine"
    detail = auth_client.get(f"/api/v1/parts/{part_id}")
    assert detail.status_code == 200
    body = detail.json()
    assert body["available_stock"] == "26"
    assert body["physical_stock"] == "33"
    assert body["stock_status"] == "in_stock"
    movements = auth_client.get("/api/v1/movements", params={"part_id": part_id, "page_size": 100})
    assert movements.status_code == 200
    assert movements.json()["total"] == 6
    assert {item["type"] for item in movements.json()["items"]} == {
        "receive",
        "issue",
        "transfer_out",
        "transfer_in",
    }
    stock = auth_client.get("/api/v1/stock", params={"part_id": part_id, "include_zero": True})
    assert stock.json()["total"] == 4


def test_quantity_precision_and_negative_stock_rejection(auth_client: TestClient):
    data = api_create_stock_setup(auth_client, scale=3, unit="m")
    part_id = data["part_id"]
    loc_a = data["locations"]["INV-A"]
    receive = auth_client.post(
        "/api/v1/inventory/receive",
        json={
            "part_id": part_id,
            "location_id": loc_a,
            "lot_code": "LOT-M",
            "quantity": "1.234",
        },
    )
    assert receive.status_code == 200, receive.text
    too_precise = auth_client.post(
        "/api/v1/inventory/receive",
        json={
            "part_id": part_id,
            "location_id": loc_a,
            "lot_code": "LOT-M",
            "quantity": "1.2345",
        },
    )
    assert too_precise.status_code == 422
    assert too_precise.json()["code"] == "invalid_quantity"
    negative = auth_client.post(
        "/api/v1/inventory/receive",
        json={
            "part_id": part_id,
            "location_id": loc_a,
            "lot_code": "LOT-M",
            "quantity": "-1",
        },
    )
    assert negative.status_code == 422
    zero = auth_client.post(
        "/api/v1/inventory/receive",
        json={
            "part_id": part_id,
            "location_id": loc_a,
            "lot_code": "LOT-M",
            "quantity": "0",
        },
    )
    assert zero.status_code == 422
    over_issue = auth_client.post(
        "/api/v1/inventory/issue",
        json={
            "stock_item_id": receive.json()["stock_item"]["id"],
            "quantity": "2.000",
        },
    )
    assert over_issue.status_code == 409
    assert over_issue.json()["code"] == "insufficient_stock"


def test_idempotency_replays_and_rejects_changed_payload(auth_client: TestClient):
    data = api_create_stock_setup(auth_client)
    payload = {
        "part_id": data["part_id"],
        "location_id": data["locations"]["INV-A"],
        "lot_code": "LOT-I",
        "quantity": "3",
    }
    first = auth_client.post(
        "/api/v1/inventory/receive",
        headers={"Idempotency-Key": "idem-1"},
        json=payload,
    )
    second = auth_client.post(
        "/api/v1/inventory/receive",
        headers={"Idempotency-Key": "idem-1"},
        json=payload,
    )
    assert first.status_code == second.status_code == 200
    assert first.json() == second.json()
    changed = auth_client.post(
        "/api/v1/inventory/receive",
        headers={"Idempotency-Key": "idem-1"},
        json={**payload, "quantity": "4"},
    )
    assert changed.status_code == 409
    assert changed.json()["code"] == "idempotency_conflict"
    stock = auth_client.get("/api/v1/stock", params={"part_id": data["part_id"]})
    assert stock.json()["items"][0]["quantity"] == "3"


def test_adjust_rejects_stale_revision(auth_client: TestClient):
    data = api_create_stock_setup(auth_client)
    received = api_receive(
        auth_client,
        part_id=data["part_id"],
        location_id=data["locations"]["INV-A"],
        lot_code="LOT-ADJ",
        quantity="10",
    )
    stock_item_id = received["stock_item"]["id"]
    stale_revision = received["stock_item"]["revision"]
    issue = auth_client.post(
        "/api/v1/inventory/issue",
        json={"stock_item_id": stock_item_id, "quantity": "2"},
    )
    assert issue.status_code == 200
    stale = auth_client.post(
        "/api/v1/inventory/adjust",
        json={
            "stock_item_id": stock_item_id,
            "counted_quantity": "9",
            "expected_revision": stale_revision,
        },
    )
    assert stale.status_code == 409
    assert stale.json()["code"] == "stock_revision_conflict"
    assert stale.json()["details"]["current_quantity"] == "8"
    current = auth_client.get(f"/api/v1/stock/{stock_item_id}").json()
    adjusted = auth_client.post(
        "/api/v1/inventory/adjust",
        json={
            "stock_item_id": stock_item_id,
            "counted_quantity": "9",
            "expected_revision": current["revision"],
        },
    )
    assert adjusted.status_code == 200
    assert adjusted.json()["movement"]["delta_qty"] == "1"


def test_transfer_reversal_restores_both_legs_and_blocks_double_reverse(
    auth_client: TestClient,
):
    data = api_create_stock_setup(auth_client)
    received = api_receive(
        auth_client,
        part_id=data["part_id"],
        location_id=data["locations"]["INV-A"],
        lot_code="LOT-T",
        quantity="10",
    )
    stock_item_id = received["stock_item"]["id"]
    transfer = auth_client.post(
        "/api/v1/inventory/transfer",
        json={
            "stock_item_id": stock_item_id,
            "location_id": data["locations"]["INV-B"],
            "quantity": "4",
        },
    )
    assert transfer.status_code == 200
    movement_id = transfer.json()["movements"][0]["id"]
    reversed_response = auth_client.post(
        "/api/v1/inventory/reverse",
        json={"movement_id": movement_id, "reason": "wrong transfer"},
    )
    assert reversed_response.status_code == 200, reversed_response.text
    assert len(reversed_response.json()["movements"]) == 2
    stock = auth_client.get(
        "/api/v1/stock",
        params={"part_id": data["part_id"], "sort": "location_code"},
    ).json()
    quantities = {item["location_code"]: item["quantity"] for item in stock["items"]}
    assert quantities["INV-A-1"] == "10"
    assert quantities["INV-B-1"] == "0"
    again = auth_client.post(
        "/api/v1/inventory/reverse",
        json={"movement_id": movement_id, "reason": "repeat"},
    )
    assert again.status_code == 409
    reverse_of_reverse = auth_client.post(
        "/api/v1/inventory/reverse",
        json={
            "movement_id": reversed_response.json()["movements"][0]["id"],
            "reason": "invalid",
        },
    )
    assert reverse_of_reverse.status_code == 409


def test_lot_archive_requires_zero_stock(auth_client: TestClient):
    data = api_create_stock_setup(auth_client)
    received = api_receive(
        auth_client,
        part_id=data["part_id"],
        location_id=data["locations"]["INV-A"],
        lot_code="LOT-ARC",
        quantity="2",
    )
    lot_id = received["lot"]["id"]
    blocked = auth_client.post(f"/api/v1/lots/{lot_id}/archive")
    assert blocked.status_code == 409
    issued = auth_client.post(
        "/api/v1/inventory/issue",
        json={"stock_item_id": received["stock_item"]["id"], "quantity": "2"},
    )
    assert issued.status_code == 200
    archived = auth_client.post(f"/api/v1/lots/{lot_id}/archive")
    assert archived.status_code == 200
    assert archived.json()["status"] == "archived"
    cannot_receive = auth_client.post(
        "/api/v1/inventory/receive",
        json={
            "part_id": data["part_id"],
            "location_id": data["locations"]["INV-A"],
            "lot_code": "LOT-ARC",
            "quantity": "1",
        },
    )
    assert cannot_receive.status_code == 409
    assert cannot_receive.json()["code"] == "lot_archived"


def test_quarantine_is_not_available_and_low_stock_uses_available_only(
    auth_client: TestClient,
):
    data = api_create_stock_setup(auth_client, min_stock="5")
    part_id = data["part_id"]
    api_receive(
        auth_client,
        part_id=part_id,
        location_id=data["locations"]["INV-A"],
        lot_code="LOW-1",
        quantity="3",
    )
    api_receive(
        auth_client,
        part_id=part_id,
        location_id=data["locations"]["INV-Q"],
        lot_code="LOW-2",
        quantity="4",
    )
    detail = auth_client.get(f"/api/v1/parts/{part_id}").json()
    assert detail["available_stock"] == "3"
    assert detail["physical_stock"] == "7"
    assert detail["stock_status"] == "low_stock"
    filtered = auth_client.get("/api/v1/parts", params={"stock_status": "low_stock"}).json()
    assert filtered["total"] == 1

    out = api_create_stock_setup(auth_client, unit="m", scale=2, suffix="2")
    api_receive(
        auth_client,
        part_id=out["part_id"],
        location_id=out["locations"]["INV-Q"],
        lot_code="Q-ONLY",
        quantity="1",
    )
    out_detail = auth_client.get(f"/api/v1/parts/{out['part_id']}").json()
    assert out_detail["available_stock"] == "0.00"
    assert out_detail["physical_stock"] == "1.00"
    assert out_detail["stock_status"] == "out_of_stock"


def test_issue_concurrency_never_creates_negative_stock(db: Database, auth_client: TestClient):
    data = api_create_stock_setup(auth_client)
    received = api_receive(
        auth_client,
        part_id=data["part_id"],
        location_id=data["locations"]["INV-A"],
        lot_code="LOT-CONC",
        quantity="10",
    )
    stock_item_id = received["stock_item"]["id"]
    service = InventoryService(db)
    barrier = Barrier(2)

    def attempt(quantity: str, key: str):
        barrier.wait()
        try:
            response = service.issue(
                ServiceContext(actor_id=None, request_id=f"req-{key}", ip_address="127.0.0.1"),
                IssueRequest(stock_item_id=stock_item_id, quantity=quantity),
                idempotency_key=key,
            )
            return ("ok", response.stock_item.quantity)
        except ConflictError as exc:
            return ("conflict", exc.code)

    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [
            executor.submit(attempt, "8", "concurrency-a"),
            executor.submit(attempt, "7", "concurrency-b"),
        ]
        results = [future.result(timeout=30) for future in futures]

    assert sorted(result[0] for result in results) == ["conflict", "ok"]
    final = auth_client.get(f"/api/v1/stock/{stock_item_id}").json()
    assert int(final["quantity"]) >= 0
    with db.session() as session:
        movements = session.query(StockMovement).all()
        assert len([m for m in movements if m.type == "issue"]) == 1


def test_transfer_target_failure_rolls_back_source(db: Database, monkeypatch):
    ids = direct_stock_setup(db, quantity=10)
    service = InventoryService(db)

    def fail_increment(*args, **kwargs):
        raise RuntimeError("simulated target write failure")

    monkeypatch.setattr(service, "_increment_stock", fail_increment)
    with pytest.raises(RuntimeError, match="simulated"):
        service.transfer(
            ServiceContext(actor_id=None, request_id="rollback", ip_address=None),
            TransferRequest(
                stock_item_id=ids["source_id"],
                location_id=ids["target_location_id"],
                quantity="2",
            ),
            idempotency_key="transfer-rollback",
        )
    with db.session() as session:
        source = session.get(StockItem, ids["source_id"])
        target = session.get(StockItem, ids["target_id"])
        assert source is not None and target is not None
        assert source.quantity == 10
        assert target.quantity == 0
        assert session.query(StockMovement).count() == 0


def test_inventory_history_filters(auth_client: TestClient):
    data = api_create_stock_setup(auth_client)
    first = api_receive(
        auth_client,
        part_id=data["part_id"],
        location_id=data["locations"]["INV-A"],
        lot_code="HIST-1",
        quantity="6",
    )
    second = api_receive(
        auth_client,
        part_id=data["part_id"],
        location_id=data["locations"]["INV-B"],
        lot_code="HIST-2",
        quantity="4",
    )
    lots = auth_client.get("/api/v1/lots", params={"part_id": data["part_id"]}).json()
    assert lots["total"] == 2
    assert {item["lot_code"] for item in lots["items"]} == {"HIST-1", "HIST-2"}
    by_lot = auth_client.get(
        "/api/v1/movements",
        params={"lot_id": first["lot"]["id"], "type": "receive"},
    ).json()
    assert by_lot["total"] == 1
    by_location = auth_client.get(
        "/api/v1/movements",
        params={"location_id": data["locations"]["INV-B"]},
    ).json()
    assert by_location["total"] == 1
    assert by_location["items"][0]["part_internal_code"] == "INV-PART-1"
    detail = auth_client.get(f"/api/v1/stock/{second['stock_item']['id']}").json()
    assert detail["quantity"] == "4"
