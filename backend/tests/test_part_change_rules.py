from __future__ import annotations

from fastapi.testclient import TestClient


def test_category_change_requires_explicit_parameter_replacement(
    auth_client: TestClient,
):
    client = auth_client
    first = client.post("/api/v1/categories", json={"code": "CHG-A", "name": "Change A"})
    second = client.post("/api/v1/categories", json={"code": "CHG-B", "name": "Change B"})
    assert first.status_code == second.status_code == 201
    parameter = client.post(
        f"/api/v1/categories/{first.json()['id']}/parameters",
        json={
            "key": "note",
            "label": "Note",
            "data_type": "text",
        },
    )
    assert parameter.status_code == 201
    part = client.post(
        "/api/v1/parts",
        json={
            "internal_code": "CHG-1",
            "name": "Changeable",
            "category_id": first.json()["id"],
            "base_unit": "pcs",
            "quantity_scale": 0,
            "parameters": [{"definition_id": parameter.json()["id"], "value": "initial"}],
        },
    )
    assert part.status_code == 201, part.text
    without_parameters = client.patch(
        f"/api/v1/parts/{part.json()['id']}",
        json={"revision": 1, "category_id": second.json()["id"]},
    )
    assert without_parameters.status_code == 422
    assert without_parameters.json()["code"] == "parameters_required_for_category_change"
    changed = client.patch(
        f"/api/v1/parts/{part.json()['id']}",
        json={
            "revision": 1,
            "category_id": second.json()["id"],
            "parameters": [],
        },
    )
    assert changed.status_code == 200, changed.text
    assert changed.json()["category_id"] == second.json()["id"]
    assert changed.json()["parameters"] == []


def test_unit_and_scale_changes_before_stock_and_min_stock_conversion(
    auth_client: TestClient,
):
    client = auth_client
    category = client.post("/api/v1/categories", json={"code": "UNIT-CHG", "name": "Unit Change"})
    assert category.status_code == 201
    part = client.post(
        "/api/v1/parts",
        json={
            "internal_code": "UNIT-CHG-1",
            "name": "Length with stock later",
            "category_id": category.json()["id"],
            "base_unit": "m",
            "quantity_scale": 2,
            "min_stock": "1.50",
        },
    )
    assert part.status_code == 201, part.text
    scaled = client.patch(
        f"/api/v1/parts/{part.json()['id']}",
        json={"revision": 1, "quantity_scale": 3},
    )
    assert scaled.status_code == 200, scaled.text
    assert scaled.json()["min_stock"] == "1.500"
    unit_change_without_min_stock = client.patch(
        f"/api/v1/parts/{part.json()['id']}",
        json={"revision": 2, "base_unit": "mm"},
    )
    assert unit_change_without_min_stock.status_code == 422
    assert unit_change_without_min_stock.json()["code"] == "min_stock_required_for_unit_change"
    converted = client.patch(
        f"/api/v1/parts/{part.json()['id']}",
        json={
            "revision": 2,
            "base_unit": "mm",
            "quantity_scale": 3,
            "min_stock": "1500",
        },
    )
    assert converted.status_code == 200, converted.text
    assert converted.json()["base_unit"] == "mm"
    assert converted.json()["quantity_scale"] == 3
    assert converted.json()["min_stock"] == "1500.000"


def test_location_availability_and_actor_time_filters(auth_client: TestClient):
    client = auth_client
    category = client.post("/api/v1/categories", json={"code": "TST", "name": "Time Filter"})
    assert category.status_code == 201
    part = client.post(
        "/api/v1/parts",
        json={
            "internal_code": "TST-1",
            "name": "Timed part",
            "category_id": category.json()["id"],
            "base_unit": "pcs",
            "quantity_scale": 0,
        },
    )
    assert part.status_code == 201
    location = client.post("/api/v1/locations", json={"code": "TST-LOC", "name": "Timed location"})
    assert location.status_code == 201
    receive = client.post(
        "/api/v1/inventory/receive",
        json={
            "part_id": part.json()["id"],
            "location_id": location.json()["id"],
            "lot_code": "TST-LOT",
            "quantity": "2",
        },
    )
    assert receive.status_code == 200
    blocked_availability = client.patch(
        f"/api/v1/locations/{location.json()['id']}",
        json={"availability": "quarantine"},
    )
    assert blocked_availability.status_code == 409
    assert blocked_availability.json()["code"] == "location_has_stock"
    me = client.get("/api/v1/auth/me").json()
    by_actor = client.get("/api/v1/movements", params={"actor_id": me["user"]["id"]})
    assert by_actor.status_code == 200
    assert by_actor.json()["total"] == 1
    no_results = client.get("/api/v1/movements", params={"date_to": "2000-01-01T00:00:00Z"})
    assert no_results.status_code == 200
    assert no_results.json()["total"] == 0
