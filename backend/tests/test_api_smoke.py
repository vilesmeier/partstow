from __future__ import annotations

import json

from fastapi.testclient import TestClient


def test_full_foundation_smoke(auth_client: TestClient):
    client = auth_client

    category = client.post(
        "/api/v1/categories",
        json={"code": "mosfet", "name": "MOSFET"},
    )
    assert category.status_code == 201, category.text
    category_id = category.json()["id"]
    assert category.json()["code"] == "MOSFET"

    parameter = client.post(
        f"/api/v1/categories/{category_id}/parameters",
        json={
            "key": "rds_on",
            "label": "Rds(on)",
            "data_type": "number",
            "unit_family": "resistance",
            "base_unit": "ohm",
            "scale": 3,
            "min_value": "0",
            "max_value": "1000",
        },
    )
    assert parameter.status_code == 201, parameter.text
    definition_id = parameter.json()["id"]

    manufacturer = client.post(
        "/api/v1/manufacturers",
        json={"name": "Wolfspeed", "website": "https://example.com"},
    )
    assert manufacturer.status_code == 201, manufacturer.text
    manufacturer_id = manufacturer.json()["id"]

    supplier = client.post(
        "/api/v1/suppliers",
        json={"name": "Mouser"},
    )
    assert supplier.status_code == 201, supplier.text
    supplier_id = supplier.json()["id"]

    location = client.post(
        "/api/v1/locations",
        json={"code": "LAB-A1", "name": "Lab A1"},
    )
    assert location.status_code == 201, location.text
    location_id = location.json()["id"]
    location2 = client.post(
        "/api/v1/locations",
        json={"code": "LAB-B1", "name": "Lab B1"},
    )
    assert location2.status_code == 201, location2.text
    location2_id = location2.json()["id"]

    part = client.post(
        "/api/v1/parts",
        json={
            "internal_code": "MOS-001",
            "name": "C3M0032120K",
            "category_id": category_id,
            "manufacturer_id": manufacturer_id,
            "mpn": "C3M0032120K",
            "package": "TO-247-3",
            "base_unit": "pcs",
            "quantity_scale": 0,
            "min_stock": "5",
            "tags": ["SiC", "power"],
            "parameters": [
                {"definition_id": definition_id, "value": "32"},
            ],
        },
    )
    assert part.status_code == 201, part.text
    part_id = part.json()["id"]
    assert part.json()["parameters"][0]["value"] == "32.000"

    channel = client.post(
        f"/api/v1/parts/{part_id}/supplier-parts",
        json={"supplier_id": supplier_id, "sku": "512-C3M0032120K"},
    )
    assert channel.status_code == 201, channel.text

    receive = client.post(
        "/api/v1/inventory/receive",
        headers={"Idempotency-Key": "receive-1"},
        json={
            "part_id": part_id,
            "location_id": location_id,
            "lot_code": "LOT-001",
            "quantity": "20",
            "source": "initial",
        },
    )
    assert receive.status_code == 200, receive.text
    stock_item_id = receive.json()["stock_item"]["id"]
    assert receive.json()["stock_item"]["quantity"] == "20"
    replay = client.post(
        "/api/v1/inventory/receive",
        headers={"Idempotency-Key": "receive-1"},
        json={
            "part_id": part_id,
            "location_id": location_id,
            "lot_code": "LOT-001",
            "quantity": "20",
            "source": "initial",
        },
    )
    assert replay.status_code == 200
    assert replay.json()["stock_item"]["quantity"] == "20"
    assert replay.json()["movement"]["id"] == receive.json()["movement"]["id"]

    transfer = client.post(
        "/api/v1/inventory/transfer",
        headers={"Idempotency-Key": "transfer-1"},
        json={
            "stock_item_id": stock_item_id,
            "location_id": location2_id,
            "quantity": "5",
        },
    )
    assert transfer.status_code == 200, transfer.text
    assert transfer.json()["source"]["quantity"] == "15"
    assert transfer.json()["target"]["quantity"] == "5"

    issue = client.post(
        "/api/v1/inventory/issue",
        headers={"Idempotency-Key": "issue-1"},
        json={"stock_item_id": stock_item_id, "quantity": "4", "reason": "prototype"},
    )
    assert issue.status_code == 200, issue.text
    assert issue.json()["stock_item"]["quantity"] == "11"

    adjust = client.post(
        "/api/v1/inventory/adjust",
        headers={"Idempotency-Key": "adjust-1"},
        json={
            "stock_item_id": stock_item_id,
            "counted_quantity": "10",
            "expected_revision": issue.json()["stock_item"]["revision"],
            "reason": "stocktake",
        },
    )
    assert adjust.status_code == 200, adjust.text
    assert adjust.json()["changed"] is True
    assert adjust.json()["stock_item"]["quantity"] == "10"

    reverse = client.post(
        "/api/v1/inventory/reverse",
        headers={"Idempotency-Key": "reverse-1"},
        json={"movement_id": adjust.json()["movement"]["id"], "reason": "correction"},
    )
    assert reverse.status_code == 200, reverse.text
    assert reverse.json()["movements"][0]["delta_qty"] == "1"

    stock = client.get("/api/v1/stock", params={"part_id": part_id})
    assert stock.status_code == 200, stock.text
    assert stock.json()["total"] == 2

    part_detail = client.get(f"/api/v1/parts/{part_id}")
    assert part_detail.status_code == 200, part_detail.text
    assert part_detail.json()["available_stock"] == "16"
    assert part_detail.json()["supplier_parts"][0]["sku"] == "512-C3M0032120K"

    attachment = client.post(
        f"/api/v1/parts/{part_id}/attachments",
        data={
            "title": "Datasheet",
            "url": "https://example.com/datasheet.pdf",
            "doc_type": "datasheet",
        },
    )
    assert attachment.status_code == 201, attachment.text
    attachment_id = attachment.json()["id"]
    attachments = client.get(f"/api/v1/parts/{part_id}/attachments")
    assert attachments.status_code == 200
    assert attachments.json()[0]["title"] == "Datasheet"
    delete_attachment = client.delete(f"/api/v1/parts/{part_id}/attachments/{attachment_id}")
    assert delete_attachment.status_code == 204

    duplicate = client.get(
        "/api/v1/parts/duplicate-candidates",
        params={
            "manufacturer_id": manufacturer_id,
            "mpn": "c3m0032120k",
        },
    )
    assert duplicate.status_code == 200, duplicate.text
    assert duplicate.json()[0]["id"] == part_id

    dashboard = client.get("/api/v1/dashboard")
    assert dashboard.status_code == 200, dashboard.text
    assert dashboard.json()["active_part_count"] == 1
    assert dashboard.json()["stock_by_unit"][0]["unit"] == "pcs"
    assert dashboard.json()["stock_by_unit"][0]["available"] == "16"

    export = client.get("/api/v1/exports/parts", params={"format": "csv"})
    assert export.status_code == 200, export.text
    assert "internal_code" in export.text
    assert "MOS-001" in export.text

    csv_body = (
        "内部编号,物料名称,分类编码,单位,数量精度,最低库存,标签\n"
        "MOS-002,Imported MOSFET,MOSFET,pcs,0,2,imported\n"
        "MOS-002,Duplicate row,MOSFET,pcs,0,2,imported\n"
        "MOS-003,Bad category,UNKNOWN,pcs,0,2,imported\n"
    )
    preview = client.post(
        "/api/v1/imports/preview",
        data={
            "import_type": "parts",
            "options": json.dumps(
                {
                    "field_mapping": {
                        "内部编号": "internal_code",
                        "物料名称": "name",
                        "分类编码": "category_code",
                        "单位": "base_unit",
                        "数量精度": "quantity_scale",
                        "最低库存": "min_stock",
                        "标签": "tags",
                    },
                    "mode": "create",
                }
            ),
        },
        files={"file": ("parts.csv", csv_body.encode("utf-8"), "text/csv")},
    )
    assert preview.status_code == 200, preview.text
    preview_json = preview.json()
    assert preview_json["total_rows"] == 3
    assert preview_json["valid_rows"] == 1
    assert preview_json["invalid_rows"] == 2
    commit = client.post(
        f"/api/v1/imports/{preview_json['job_id']}/commit",
        json={"selected_rows": [2]},
    )
    assert commit.status_code == 200, commit.text
    assert commit.json()["applied_rows"] == 1
    assert commit.json()["rows"][0]["status"] == "created"

    jobs = client.get("/api/v1/imports")
    assert jobs.status_code == 200, jobs.text
    assert jobs.json()["total"] == 1

    audit = client.get("/api/v1/audit-logs")
    assert audit.status_code == 200, audit.text
    actions = {entry["action"] for entry in audit.json()["items"]}
    assert "auth.login_success" in actions
    assert "inventory.receive" in actions
    assert "part.create" in actions

    settings_response = client.get("/api/v1/settings")
    assert settings_response.status_code == 200, settings_response.text
    assert settings_response.json()["database_type"] in {"sqlite", "postgresql"}
