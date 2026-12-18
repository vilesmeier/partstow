from __future__ import annotations

import csv
import io

from fastapi.testclient import TestClient
from openpyxl import load_workbook

from tests.test_material import create_category, create_part
from tests.test_purchase import purchase_setup
from tests.test_shortage import (
    add_bom_item,
    create_bom_bundle,
    release_version,
)


def read_csv(response) -> list[dict[str, str]]:
    reader = csv.reader(io.StringIO(response.content.decode("utf-8-sig")))
    rows = list(reader)
    header = rows[0]
    return [dict(zip(header, row, strict=True)) for row in rows[1:]]


def test_bom_and_shortage_exports_csv_xlsx_formula_safety(
    auth_client: TestClient,
):
    category = create_category(auth_client, "EXPB", "Export BOM")
    part = create_part(
        auth_client,
        internal_code="EXP-BOM-1",
        name="Exported Part",
        category_id=category["id"],
        base_unit="pcs",
        quantity_scale=0,
    )
    _project, _bom, version = create_bom_bundle(auth_client, "EXPB")
    add_bom_item(
        auth_client,
        version["id"],
        part_id=part["id"],
        designators="R1, R2",
        quantity="2",
        unit="pcs",
        raw_name="=1+1",
        raw_mpn="MPN-EXP",
        raw_manufacturer="Maker",
        raw_package="0603",
    )
    add_bom_item(
        auth_client,
        version["id"],
        designators="U1",
        quantity="1",
        raw_mpn="UNKNOWN",
        raw_name="Unmatched",
    )
    release_version(auth_client, version["id"])

    missing = auth_client.get("/api/v1/exports/bom")
    assert missing.status_code == 422
    assert missing.json()["code"] == "export_filter_required"
    bom_csv = auth_client.get("/api/v1/exports/bom", params={"bom_version_id": version["id"]})
    assert bom_csv.status_code == 200, bom_csv.text
    assert "attachment" in bom_csv.headers["content-disposition"]
    bom_rows = read_csv(bom_csv)
    assert len(bom_rows) == 2
    matched = next(row for row in bom_rows if row["designators"] == "R1, R2")
    assert matched["version"] == "A"
    assert matched["state"] == "released"
    assert matched["quantity"] == "2"
    assert matched["unit"] == "pcs"
    assert matched["part_internal_code"] == "EXP-BOM-1"
    assert matched["raw_name"] == "'=1+1"
    assert matched["snapshot_json"]
    assert "Exported Part" in matched["snapshot_json"]
    pending = next(row for row in bom_rows if row["designators"] == "U1")
    assert pending["part_id"] == ""
    assert pending["raw_mpn"] == "UNKNOWN"

    bom_xlsx = auth_client.get(
        "/api/v1/exports/bom",
        params={"bom_version_id": version["id"], "format": "xlsx"},
    )
    assert bom_xlsx.status_code == 200, bom_xlsx.text
    workbook = load_workbook(io.BytesIO(bom_xlsx.content), read_only=True)
    rows = list(workbook.active.iter_rows(values_only=True))
    workbook.close()
    headers = list(rows[0])
    raw_name_index = headers.index("raw_name")
    formula_values = [row[raw_name_index] for row in rows[1:] if row[raw_name_index]]
    assert "'=1+1" in formula_values

    missing_planned = auth_client.get(
        "/api/v1/exports/shortage", params={"bom_version_id": version["id"]}
    )
    assert missing_planned.status_code == 422
    assert missing_planned.json()["code"] == "export_filter_required"
    shortage_csv = auth_client.get(
        "/api/v1/exports/shortage",
        params={"bom_version_id": version["id"], "planned_quantity": 2},
    )
    assert shortage_csv.status_code == 200, shortage_csv.text
    shortage_rows = read_csv(shortage_csv)
    assert {row["row_type"] for row in shortage_rows} == {"part", "pending"}
    part_row = next(row for row in shortage_rows if row["row_type"] == "part")
    assert part_row["project_code"] == "EXPB"
    assert part_row["version"] == "A"
    assert part_row["requirement"] == "4"
    assert part_row["base_unit"] == "pcs"
    assert part_row["designators"] == "R1, R2"
    pending_row = next(row for row in shortage_rows if row["row_type"] == "pending")
    assert pending_row["designators"] == "U1"
    assert pending_row["line_quantity"] == "1"
    assert pending_row["reason"] == "unmatched_part"
    assert pending_row["message"]

    shortage_xlsx = auth_client.get(
        "/api/v1/exports/shortage",
        params={
            "bom_version_id": version["id"],
            "planned_quantity": 2,
            "format": "xlsx",
        },
    )
    assert shortage_xlsx.status_code == 200, shortage_xlsx.text
    workbook = load_workbook(io.BytesIO(shortage_xlsx.content), read_only=True)
    rows = list(workbook.active.iter_rows(values_only=True))
    workbook.close()
    assert rows[0][0] == "project_code"
    assert len(rows) == 3


def test_purchase_exports_include_sources_status_and_formula_safety(
    auth_client: TestClient,
):
    env = purchase_setup(auth_client, suffix="EXPP", stock="")
    project, _bom, version = create_bom_bundle(auth_client, "EXPP")
    add_bom_item(
        auth_client,
        version["id"],
        part_id=env["part_id"],
        designators="Q1",
        quantity="5",
        unit="pcs",
        raw_mpn="EXPP-MPN",
    )
    release_version(auth_client, version["id"])
    converted = auth_client.post(
        f"/api/v1/bom-versions/{version['id']}/purchase-requests",
        json={"planned_quantity": 1, "basis": "projected"},
    )
    assert converted.status_code == 201, converted.text
    request_id = converted.json()["created"][0]["purchase_request_id"]
    confirmed = auth_client.post(f"/api/v1/purchase-requests/{request_id}/confirm")
    assert confirmed.status_code == 200, confirmed.text
    ordered = auth_client.post(
        "/api/v1/purchase-orders/from-requests",
        json={
            "supplier_id": env["supplier"]["id"],
            "order_no": "PO-EXPP-1",
            "notes": "=1+1",
            "request_ids": [request_id],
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
    order_id = ordered.json()["id"]

    requests_csv = auth_client.get(
        "/api/v1/exports/purchase-requests",
        params={"project_id": project["id"], "state": "confirmed"},
    )
    assert requests_csv.status_code == 200, requests_csv.text
    request_rows = read_csv(requests_csv)
    assert len(request_rows) == 1
    request_row = request_rows[0]
    assert request_row["request_id"] == request_id
    assert request_row["source_type"] == "shortage"
    assert request_row["state"] == "confirmed"
    assert request_row["project_code"] == "EXPP"
    assert request_row["bom_version"] == "A"
    assert request_row["requested_qty"] == "5"
    assert request_row["planned_quantity"] == "1"
    assert '"bom_items"' in request_row["source_ref_json"]
    assert '"Q1"' in request_row["source_ref_json"]

    orders_csv = auth_client.get(
        "/api/v1/exports/purchase-orders",
        params={"supplier_id": env["supplier"]["id"], "state": "ordered"},
    )
    assert orders_csv.status_code == 200, orders_csv.text
    order_rows = read_csv(orders_csv)
    assert len(order_rows) == 1
    order_row = order_rows[0]
    assert order_row["order_id"] == order_id
    assert order_row["order_no"] == "PO-EXPP-1"
    assert order_row["order_state"] == "ordered"
    assert order_row["qty_ordered"] == "5"
    assert order_row["qty_pending"] == "5"
    assert order_row["part_internal_code"] == "INV-PART-EXPP"
    assert order_row["supplier_sku"] == "SKU-EXPP"
    assert order_row["request_ids"] == request_id
    assert '"source_type": "shortage"' in order_row["allocation_sources"]
    assert '"project_code": "EXPP"' in order_row["allocation_sources"]
    assert order_row["notes"] == "'=1+1"

    orders_xlsx = auth_client.get(
        "/api/v1/exports/purchase-orders",
        params={
            "supplier_id": env["supplier"]["id"],
            "format": "xlsx",
        },
    )
    assert orders_xlsx.status_code == 200, orders_xlsx.text
    workbook = load_workbook(io.BytesIO(orders_xlsx.content), read_only=True)
    rows = list(workbook.active.iter_rows(values_only=True))
    workbook.close()
    headers = list(rows[0])
    assert headers[0] == "order_id"
    assert rows[1][headers.index("order_no")] == "PO-EXPP-1"
    assert rows[1][headers.index("notes")] == "'=1+1"
