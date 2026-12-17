from __future__ import annotations

import json

from fastapi.testclient import TestClient


def create_category(
    client: TestClient, code: str, name: str, *, parent_id: str | None = None
) -> dict:
    response = client.post(
        "/api/v1/categories",
        json={"code": code, "name": name, "parent_id": parent_id},
    )
    assert response.status_code == 201, response.text
    return response.json()


def create_definition(client: TestClient, category_id: str, **payload) -> dict:
    response = client.post(f"/api/v1/categories/{category_id}/parameters", json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def create_manufacturer(client: TestClient, name: str) -> dict:
    response = client.post("/api/v1/manufacturers", json={"name": name})
    assert response.status_code == 201, response.text
    return response.json()


def create_supplier(client: TestClient, name: str) -> dict:
    response = client.post("/api/v1/suppliers", json={"name": name})
    assert response.status_code == 201, response.text
    return response.json()


def create_location(client: TestClient, code: str, name: str, *args, **kwargs) -> dict:
    response = client.post("/api/v1/locations", json={"code": code, "name": name, **kwargs})
    assert response.status_code == 201, response.text
    return response.json()


def create_part(client: TestClient, **payload) -> dict:
    response = client.post("/api/v1/parts", json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def test_category_tree_rules_and_reference_protection(auth_client: TestClient):
    client = auth_client
    root = create_category(client, "power", "Power")
    assert root["code"] == "POWER"
    child = create_category(client, "mosfet", "MOSFET", parent_id=root["id"])
    assert child["path"] == ["Power", "MOSFET"]
    duplicate_code = client.post("/api/v1/categories", json={"code": "POWER", "name": "Other"})
    assert duplicate_code.status_code == 409
    duplicate_name = client.post("/api/v1/categories", json={"code": "SIBLING", "name": "Power"})
    assert duplicate_name.status_code == 409
    cycle = client.patch(f"/api/v1/categories/{root['id']}", json={"parent_id": child["id"]})
    assert cycle.status_code == 409
    assert cycle.json()["code"] == "category_cycle"
    has_children = client.patch(f"/api/v1/categories/{root['id']}", json={"status": "disabled"})
    assert has_children.status_code == 409
    assert has_children.json()["code"] == "category_has_active_children"

    part = create_part(
        client,
        internal_code="POWER-1",
        name="Power part",
        category_id=root["id"],
        base_unit="pcs",
        quantity_scale=0,
    )
    disabled_child = client.patch(f"/api/v1/categories/{child['id']}", json={"status": "disabled"})
    assert disabled_child.status_code == 200
    has_parts = client.patch(f"/api/v1/categories/{root['id']}", json={"status": "disabled"})
    assert has_parts.status_code == 409
    assert has_parts.json()["code"] == "category_has_active_parts"
    inactivated = client.patch(
        f"/api/v1/parts/{part['id']}", json={"revision": 1, "status": "inactive"}
    )
    assert inactivated.status_code == 200, inactivated.text
    disabled_root = client.patch(f"/api/v1/categories/{root['id']}", json={"status": "disabled"})
    assert disabled_root.status_code == 200
    cannot_create_under_disabled = client.post(
        "/api/v1/categories",
        json={"code": "SUB", "name": "Sub", "parent_id": root["id"]},
    )
    assert cannot_create_under_disabled.status_code == 409


def test_parameter_inheritance_units_and_validation(auth_client: TestClient):
    client = auth_client
    root = create_category(client, "active", "Active Devices")
    child = create_category(client, "sic", "SiC MOSFET", parent_id=root["id"])
    vds = create_definition(
        client,
        root["id"],
        key="vds",
        label="Vds",
        data_type="number",
        unit_family="voltage",
        base_unit="V",
        scale=2,
        required=True,
        min_value="100",
        max_value="1000",
    )
    effective = client.get(f"/api/v1/categories/{child['id']}/parameters")
    assert effective.status_code == 200
    inherited = effective.json()[0]
    assert inherited["key"] == "vds"
    assert inherited["inherited"] is True
    assert inherited["source_category_id"] == root["id"]

    bad_override = client.post(
        f"/api/v1/categories/{child['id']}/parameters",
        json={
            "key": "vds",
            "label": "Vds",
            "data_type": "number",
            "unit_family": "resistance",
            "base_unit": "ohm",
            "scale": 2,
        },
    )
    assert bad_override.status_code == 422
    assert bad_override.json()["code"] == "parameter_override_incompatible"
    too_wide = client.post(
        f"/api/v1/categories/{child['id']}/parameters",
        json={
            "key": "vds",
            "label": "Vds",
            "data_type": "number",
            "unit_family": "voltage",
            "base_unit": "V",
            "scale": 2,
            "min_value": "50",
            "max_value": "800",
        },
    )
    assert too_wide.status_code == 422
    override = create_definition(
        client,
        child["id"],
        key="vds",
        label="Vds rating",
        data_type="number",
        unit_family="voltage",
        base_unit="V",
        scale=2,
        required=True,
        min_value="600",
        max_value="800",
    )
    assert override["inherited"] is False
    child_params = client.get(f"/api/v1/categories/{child['id']}/parameters").json()
    assert child_params[0]["label"] == "Vds rating"
    assert child_params[0]["min_value"] == "600.00"

    create_definition(
        client,
        root["id"],
        key="channel",
        label="Channel",
        data_type="enum",
        options=["N", "P"],
    )
    bad_enum_override = client.post(
        f"/api/v1/categories/{child['id']}/parameters",
        json={
            "key": "channel",
            "label": "Channel",
            "data_type": "enum",
            "options": ["N", "P", "X"],
        },
    )
    assert bad_enum_override.status_code == 422
    good_enum_override = create_definition(
        client,
        child["id"],
        key="channel",
        label="Channel",
        data_type="enum",
        options=["N"],
    )
    assert good_enum_override["options"] == ["N"]

    missing = client.post(
        "/api/v1/parts",
        json={
            "name": "Missing parameters",
            "category_id": root["id"],
            "base_unit": "pcs",
            "quantity_scale": 0,
        },
    )
    assert missing.status_code == 422
    assert missing.json()["code"] == "required_parameters_missing"
    part = create_part(
        client,
        internal_code="SIC-1",
        name="SiC device",
        category_id=child["id"],
        base_unit="pcs",
        quantity_scale=0,
        parameters=[
            {"definition_id": override["id"], "value": "0.65", "unit": "kV"},
            {"definition_id": good_enum_override["id"], "value": "N"},
        ],
    )
    values = {item["key"]: item for item in part["parameters"]}
    assert values["vds"]["value"] == "650.00"
    assert values["vds"]["value_unit"] == "V"
    assert values["channel"]["value"] == "N"

    bad_value = client.post(
        "/api/v1/parts",
        json={
            "internal_code": "SIC-2",
            "name": "Bad value",
            "category_id": child["id"],
            "base_unit": "pcs",
            "quantity_scale": 0,
            "parameters": [
                {"definition_id": override["id"], "value": "0.2", "unit": "kV"},
                {"definition_id": good_enum_override["id"], "value": "P"},
            ],
        },
    )
    assert bad_value.status_code == 422
    assert bad_value.json()["code"] == "invalid_parameter_value"

    parent_effective_before = client.get(f"/api/v1/categories/{root['id']}/parameters").json()
    vds_parent = next(item for item in parent_effective_before if item["key"] == "vds")
    assert vds_parent["id"] == vds["id"]
    narrowed_parent = client.patch(
        f"/api/v1/categories/{root['id']}/parameters/{vds['id']}",
        json={"max_value": "700"},
    )
    assert narrowed_parent.status_code == 409
    assert narrowed_parent.json()["code"] == "parameter_override_conflict"
    deletion_blocked = client.delete(
        f"/api/v1/categories/{child['id']}/parameters/{override['id']}"
    )
    assert deletion_blocked.status_code == 409
    assert deletion_blocked.json()["code"] == "parameter_definition_in_use"


def test_part_search_filters_duplicates_and_auto_code(auth_client: TestClient):
    client = auth_client
    power = create_category(client, "power", "Power")
    mosfet = create_category(client, "mosfet", "MOSFET", parent_id=power["id"])
    vds = create_definition(
        client,
        power["id"],
        key="vds",
        label="Vds",
        data_type="number",
        unit_family="voltage",
        base_unit="V",
        scale=2,
    )
    manufacturer = create_manufacturer(client, "Acme")
    shelf_a = create_location(client, "SHELF-A", "Shelf A")
    part_one = create_part(
        client,
        internal_code="P-ONE",
        name="First MOSFET",
        category_id=mosfet["id"],
        manufacturer_id=manufacturer["id"],
        mpn="M1",
        package="TO-220",
        base_unit="pcs",
        quantity_scale=0,
        min_stock="5",
        tags=["SiC", "power"],
        parameters=[{"definition_id": vds["id"], "value": "650.2"}],
    )
    part_two = create_part(
        client,
        name="Second legacy part",
        category_id=power["id"],
        package="DPAK",
        base_unit="pcs",
        quantity_scale=0,
        tags=["Legacy"],
        parameters=[{"definition_id": vds["id"], "value": "100"}],
    )
    assert part_two["internal_code"].startswith("P-")
    assert part_two["internal_code"] != part_one["internal_code"]
    duplicate = create_part(
        client,
        internal_code="P-DUP",
        name="Duplicate MOSFET",
        category_id=mosfet["id"],
        manufacturer_id=manufacturer["id"],
        mpn="m1",
        base_unit="pcs",
        quantity_scale=0,
    )
    assert duplicate["duplicate_candidates"][0]["id"] == part_one["id"]
    duplicate_endpoint = client.get(
        "/api/v1/parts/duplicate-candidates",
        params={"manufacturer_id": manufacturer["id"], "mpn": " M1 "},
    )
    assert duplicate_endpoint.status_code == 200
    assert {item["id"] for item in duplicate_endpoint.json()} == {
        part_one["id"],
        duplicate["id"],
    }

    receive_one = client.post(
        "/api/v1/inventory/receive",
        json={
            "part_id": part_one["id"],
            "location_id": shelf_a["id"],
            "lot_code": "SEARCH-LOT",
            "quantity": "10",
        },
    )
    assert receive_one.status_code == 200, receive_one.text

    def results(**params) -> set[str]:
        response = client.get("/api/v1/parts", params=params)
        assert response.status_code == 200, response.text
        return {item["internal_code"] for item in response.json()["items"]}

    assert results(q="M1") >= {"P-ONE", "P-DUP"}
    assert results(q="mosfet") == {"P-ONE", "P-DUP"}
    assert results(q="SiC") == {"P-ONE"}
    assert results(tag="power") == {"P-ONE"}
    assert results(package="dpak") == {part_two["internal_code"]}
    assert results(category_id=power["id"]) == {
        "P-ONE",
        "P-DUP",
        part_two["internal_code"],
    }
    assert results(manufacturer_id=manufacturer["id"]) == {"P-ONE", "P-DUP"}
    assert results(location_id=shelf_a["id"]) == {"P-ONE"}
    assert results(stock_status="in_stock") == {"P-ONE"}
    assert results(stock_status="out_of_stock") == {
        "P-DUP",
        part_two["internal_code"],
    }
    assert results(parameter_filters=json.dumps([{"key": "vds", "min": "500", "max": "700"}])) == {
        "P-ONE"
    }
    assert results(
        parameter_filters=json.dumps([{"key": "vds", "min": "0.5", "max": "0.7", "unit": "kV"}])
    ) == {"P-ONE"}
    assert results(parameter_filters=json.dumps([{"key": "vds", "max": "0.2", "unit": "kV"}])) == {
        part_two["internal_code"]
    }

    page = client.get("/api/v1/parts", params={"page": 1, "page_size": 2, "sort": "-name"})
    assert page.status_code == 200
    assert len(page.json()["items"]) == 2
    assert page.json()["total"] == 3
    search = client.get("/api/v1/search", params={"q": "M1"})
    assert search.status_code == 200
    assert search.json()["total"] >= 2

    detail = client.get(f"/api/v1/parts/{part_one['id']}").json()
    assert detail["tags"] == ["SiC", "power"]
    assert detail["available_stock"] == "10"
    assert detail["stock_status"] == "in_stock"


def test_part_archive_duplicate_candidates_and_delete_protection(
    auth_client: TestClient,
):
    client = auth_client
    category = create_category(client, "misc", "Misc")
    manufacturer = create_manufacturer(client, "Maker")
    supplier = create_supplier(client, "Vendor")
    part = create_part(
        client,
        internal_code="MISC-1",
        name="Misc part",
        category_id=category["id"],
        manufacturer_id=manufacturer["id"],
        mpn="X-1",
        base_unit="pcs",
        quantity_scale=0,
    )
    stale = client.patch(
        f"/api/v1/parts/{part['id']}",
        json={"revision": 99, "name": "Changed"},
    )
    assert stale.status_code == 409
    assert stale.json()["code"] == "part_revision_conflict"
    channel = client.post(
        f"/api/v1/parts/{part['id']}/supplier-parts",
        json={"supplier_id": supplier["id"], "sku": "SKU-1"},
    )
    assert channel.status_code == 201
    duplicate_channel = client.post(
        f"/api/v1/parts/{part['id']}/supplier-parts",
        json={"supplier_id": supplier["id"], "sku": "SKU-1"},
    )
    assert duplicate_channel.status_code == 409
    blocked_delete = client.delete(f"/api/v1/parts/{part['id']}")
    assert blocked_delete.status_code == 409
    assert blocked_delete.json()["code"] == "part_in_use"
    archived = client.post(f"/api/v1/parts/{part['id']}/archive", json={"revision": 1})
    assert archived.status_code == 200
    assert archived.json()["status"] == "archived"
    cannot_edit = client.patch(
        f"/api/v1/parts/{part['id']}",
        json={"revision": 2, "name": "Nope"},
    )
    assert cannot_edit.status_code == 409
    assert cannot_edit.json()["code"] == "part_archived"
    cannot_add_channel = client.post(
        f"/api/v1/parts/{part['id']}/supplier-parts",
        json={"supplier_id": supplier["id"], "sku": "SKU-2"},
    )
    assert cannot_add_channel.status_code == 409
    channel_delete = client.delete(
        f"/api/v1/parts/{part['id']}/supplier-parts/{channel.json()['id']}"
    )
    assert channel_delete.status_code == 204
    restored = client.post(f"/api/v1/parts/{part['id']}/unarchive", json={"revision": 2})
    assert restored.status_code == 200
    assert restored.json()["status"] == "inactive"

    ephemeral = create_part(
        client,
        internal_code="MISC-2",
        name="Ephemeral",
        category_id=category["id"],
        base_unit="pcs",
        quantity_scale=0,
    )
    deleted = client.delete(f"/api/v1/parts/{ephemeral['id']}")
    assert deleted.status_code == 204


def test_bulk_edit_preview_commit_revisions_and_categories(
    auth_client: TestClient,
):
    client = auth_client
    first_category = create_category(client, "bulk-a", "Bulk A")
    second_category = create_category(client, "bulk-b", "Bulk B")
    required_category = create_category(client, "bulk-required", "Required")
    create_definition(
        client,
        required_category["id"],
        key="value",
        label="Value",
        data_type="text",
        required=True,
    )
    manufacturer = create_manufacturer(client, "Bulk Maker")
    part_one = create_part(
        client,
        internal_code="BULK-1",
        name="Bulk One",
        category_id=first_category["id"],
        base_unit="pcs",
        quantity_scale=0,
    )
    part_two = create_part(
        client,
        internal_code="BULK-2",
        name="Bulk Two",
        category_id=first_category["id"],
        base_unit="pcs",
        quantity_scale=0,
    )
    request = {
        "items": [
            {"part_id": part_one["id"], "revision": 1},
            {"part_id": part_two["id"], "revision": 1},
        ],
        "changes": {
            "category_id": second_category["id"],
            "manufacturer_id": manufacturer["id"],
            "package": "BULK",
            "status": "inactive",
        },
    }
    preview = client.post("/api/v1/parts/bulk-edit/preview", json=request)
    assert preview.status_code == 200, preview.text
    assert preview.json()["valid_count"] == 2
    assert preview.json()["invalid_count"] == 0
    commit = client.post("/api/v1/parts/bulk-edit", json=request)
    assert commit.status_code == 200, commit.text
    assert commit.json()["applied_count"] == 2
    updated = client.get(f"/api/v1/parts/{part_one['id']}").json()
    assert updated["category_id"] == second_category["id"]
    assert updated["manufacturer_id"] == manufacturer["id"]
    assert updated["package"] == "BULK"
    assert updated["status"] == "inactive"
    assert updated["revision"] == 2

    stale = client.post(
        "/api/v1/parts/bulk-edit/preview",
        json={
            "items": [{"part_id": part_one["id"], "revision": 1}],
            "changes": {"package": "STALE"},
        },
    )
    assert stale.status_code == 200
    assert stale.json()["invalid_count"] == 1
    assert "revision_conflict" in stale.json()["items"][0]["errors"]
    stale_commit = client.post(
        "/api/v1/parts/bulk-edit",
        json={
            "items": [{"part_id": part_one["id"], "revision": 1}],
            "changes": {"package": "STALE"},
        },
    )
    assert stale_commit.status_code == 409
    assert stale_commit.json()["code"] == "bulk_edit_invalid"

    required_preview = client.post(
        "/api/v1/parts/bulk-edit/preview",
        json={
            "items": [{"part_id": part_two["id"], "revision": 2}],
            "changes": {"category_id": required_category["id"]},
        },
    )
    assert required_preview.status_code == 200
    assert "required_parameters_missing" in required_preview.json()["items"][0]["errors"]


def test_manufacturers_suppliers_reference_status_and_channels(
    auth_client: TestClient,
):
    client = auth_client
    category = create_category(client, "refs", "Refs")
    first = create_manufacturer(client, "Acme Corp")
    duplicate = client.post("/api/v1/manufacturers", json={"name": "  ACME   corp "})
    assert duplicate.status_code == 409
    disable = client.patch(f"/api/v1/manufacturers/{first['id']}", json={"status": "disabled"})
    assert disable.status_code == 200
    part_with_disabled = client.post(
        "/api/v1/parts",
        json={
            "internal_code": "REF-1",
            "name": "No",
            "category_id": category["id"],
            "manufacturer_id": first["id"],
            "base_unit": "pcs",
            "quantity_scale": 0,
        },
    )
    assert part_with_disabled.status_code == 409
    supplier = create_supplier(client, "Supplier One")
    duplicate_supplier = client.post("/api/v1/suppliers", json={"name": "supplier one"})
    assert duplicate_supplier.status_code == 409
    part = create_part(
        client,
        internal_code="REF-2",
        name="Reference part",
        category_id=category["id"],
        base_unit="pcs",
        quantity_scale=0,
    )
    channel = client.post(
        f"/api/v1/parts/{part['id']}/supplier-parts",
        json={
            "supplier_id": supplier["id"],
            "sku": "ABC-1",
            "url": "https://example.com/product",
        },
    )
    assert channel.status_code == 201
    updated = client.patch(
        f"/api/v1/parts/{part['id']}/supplier-parts/{channel.json()['id']}",
        json={"sku": "ABC-2", "url": "https://example.com/new"},
    )
    assert updated.status_code == 200
    assert updated.json()["sku"] == "ABC-2"
    channels = client.get(f"/api/v1/parts/{part['id']}/supplier-parts")
    assert channels.status_code == 200
    assert channels.json()[0]["supplier_name"] == "Supplier One"


def test_location_tree_rules_and_unit_change_protection(auth_client: TestClient):
    client = auth_client
    root = create_location(client, "lab", "Lab")
    child = create_location(client, "lab-a", "Lab A", parent_id=root["id"])
    assert child["path"] == ["Lab", "Lab A"]
    cycle = client.patch(f"/api/v1/locations/{root['id']}", json={"parent_id": child["id"]})
    assert cycle.status_code == 409
    cannot_disable = client.patch(f"/api/v1/locations/{root['id']}", json={"status": "disabled"})
    assert cannot_disable.status_code == 409
    category = create_category(client, "unit", "Unit")
    part = create_part(
        client,
        internal_code="UNIT-1",
        name="Length part",
        category_id=category["id"],
        base_unit="m",
        quantity_scale=3,
        min_stock="1.500",
    )
    received = client.post(
        "/api/v1/inventory/receive",
        json={
            "part_id": part["id"],
            "location_id": child["id"],
            "lot_code": "UNIT-LOT",
            "quantity": "2.000",
        },
    )
    assert received.status_code == 200
    blocked_unit_change = client.patch(
        f"/api/v1/parts/{part['id']}",
        json={"revision": 1, "base_unit": "mm", "min_stock": "1500"},
    )
    assert blocked_unit_change.status_code == 409
    assert blocked_unit_change.json()["code"] == "part_has_stock_history"
    can_change_availability_only_when_empty = client.patch(
        f"/api/v1/locations/{root['id']}", json={"availability": "quarantine"}
    )
    assert can_change_availability_only_when_empty.status_code == 200
    cannot_disable_with_stock = client.patch(
        f"/api/v1/locations/{child['id']}", json={"status": "disabled"}
    )
    assert cannot_disable_with_stock.status_code == 409
    assert cannot_disable_with_stock.json()["code"] == "location_has_stock"
    invalid_scale = client.post(
        "/api/v1/parts",
        json={
            "internal_code": "UNIT-2",
            "name": "Count part",
            "category_id": category["id"],
            "base_unit": "pcs",
            "quantity_scale": 2,
        },
    )
    assert invalid_scale.status_code == 422
    assert invalid_scale.json()["code"] == "invalid_quantity_scale"


def test_parameter_definition_delete_rules(auth_client: TestClient):
    client = auth_client
    category = create_category(client, "delcat", "Delete Def")
    definition = create_definition(
        client,
        category["id"],
        key="note_field",
        label="Note field",
        data_type="text",
    )
    deleted = client.delete(f"/api/v1/categories/{category['id']}/parameters/{definition['id']}")
    assert deleted.status_code == 204
