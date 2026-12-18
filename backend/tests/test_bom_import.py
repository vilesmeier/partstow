from __future__ import annotations

import io
import json

from fastapi.testclient import TestClient
from openpyxl import Workbook

from tests.test_auth_rbac import create_local_user, logged_in_client
from tests.test_material import create_category, create_manufacturer, create_part
from tests.test_shortage import create_bom_bundle


def preview_bom(
    client: TestClient,
    content: str | bytes,
    *,
    version_id: str | None,
    filename: str = "bom.csv",
    content_type: str = "text/csv",
    options: dict | None = None,
):
    body = {"bom_version_id": version_id, **(options or {})}
    data = {"import_type": "bom", "options": json.dumps(body)}
    return client.post(
        "/api/v1/imports/preview",
        data=data,
        files={"file": (filename, content, content_type)},
    )


def test_bom_csv_import_aliases_matching_candidates_commit_and_locking(
    auth_client: TestClient, app
):
    category = create_category(auth_client, "BIMP", "BOM Import")
    acme = create_manufacturer(auth_client, "Acme Semi")
    ambiguous = create_manufacturer(auth_client, "Ambiguous Co")
    unique = create_part(
        auth_client,
        internal_code="PAIR-UNIQUE",
        name="Unique Resistor",
        category_id=category["id"],
        manufacturer_id=acme["id"],
        mpn="UNIQ-1",
        package="0603",
        base_unit="pcs",
        quantity_scale=0,
    )
    internal = create_part(
        auth_client,
        internal_code="CAP-1",
        name="Capacitor",
        category_id=category["id"],
        base_unit="pcs",
        quantity_scale=0,
    )
    ambiguous_one = create_part(
        auth_client,
        internal_code="AMB-1",
        name="Ambiguous One",
        category_id=category["id"],
        manufacturer_id=ambiguous["id"],
        mpn="DUP-1",
        base_unit="pcs",
        quantity_scale=0,
    )
    ambiguous_two = create_part(
        auth_client,
        internal_code="AMB-2",
        name="Ambiguous Two",
        category_id=category["id"],
        manufacturer_id=ambiguous["id"],
        mpn="DUP-1",
        base_unit="pcs",
        quantity_scale=0,
    )
    _project, _bom, version = create_bom_bundle(auth_client, "BIMP")
    version_id = version["id"]
    csv_body = (
        "Designator,MPN,Comment,Footprint,Quantity,内部物料号,Manufacturer,Unit\n"
        "R1,UNIQ-1,Unique Resistor,0603,2,,Acme Semi,\n"
        "R2,OTHER,Capacitor,0603,1,CAP-1,,kg\n"
        "R3,DUP-1,Ambiguous,0603,1,,Ambiguous Co,\n"
        "R4,UNKNOWN,Unmatched,0603,1,,,\n"
        "R1,UNIQ-1,DupDesignator,0603,1,,Acme Semi,\n"
        "R5,UNIQ-1,BadQuantity,0603,abc,,Acme Semi,\n"
    )
    preview = preview_bom(auth_client, csv_body, version_id=version_id)
    assert preview.status_code == 200, preview.text
    body = preview.json()
    assert body["import_type"] == "bom"
    assert body["valid_rows"] == 4
    assert body["invalid_rows"] == 2
    mapping = body["field_mapping"]
    assert mapping["Designator"] == "designators"
    assert mapping["MPN"] == "mpn"
    assert mapping["Comment"] == "name"
    assert mapping["Footprint"] == "package"
    assert mapping["Quantity"] == "quantity"
    assert mapping["内部物料号"] == "internal_code"
    assert mapping["Manufacturer"] == "manufacturer"
    assert mapping["Unit"] == "unit"
    rows = body["rows"]

    assert rows[0]["data"]["part_id"] == unique["id"]
    assert rows[0]["data"]["unit"] == "pcs"
    assert rows[0]["data"]["quantity"] == "2"
    assert rows[0]["data"]["quantity_scale"] == 0
    assert rows[0]["warnings"] == []
    assert rows[1]["data"]["part_id"] == internal["id"]
    assert rows[1]["data"]["unit"] == "kg"
    assert "unit_incompatible" in rows[1]["warnings"]
    assert rows[2]["data"]["part_id"] is None
    assert len(rows[2]["data"]["candidates"]) == 2
    assert {item["part_id"] for item in rows[2]["data"]["candidates"]} == {
        ambiguous_one["id"],
        ambiguous_two["id"],
    }
    assert "ambiguous_manufacturer_mpn" in rows[2]["warnings"]
    assert "candidate_selection_required" in rows[2]["warnings"]
    assert rows[3]["data"]["part_id"] is None
    assert rows[3]["data"]["candidates"] == []
    assert "no_part_match" in rows[3]["warnings"]
    assert "duplicate_bom_designator" in rows[4]["errors"]
    assert "quantity_invalid" in rows[5]["errors"]

    commit = auth_client.post(f"/api/v1/imports/{body['job_id']}/commit", json={})
    assert commit.status_code == 200, commit.text
    assert commit.json()["import_type"] == "bom"
    assert commit.json()["applied_rows"] == 4
    assert [row["status"] for row in commit.json()["rows"]] == [
        "created",
        "created",
        "created",
        "created",
    ]

    detail = auth_client.get(f"/api/v1/bom-versions/{version_id}").json()
    assert len(detail["items"]) == 4
    assert [item["designators"] for item in detail["items"]] == ["R1", "R2", "R3", "R4"]
    assert detail["items"][0]["part"]["id"] == unique["id"]
    assert detail["items"][1]["part"]["id"] == internal["id"]
    assert detail["items"][2]["part"] is None
    assert len(detail["items"][2]["candidates"]) == 2
    assert detail["items"][3]["part"] is None
    assert detail["items"][3]["unit"] == "pcs"
    assert all(item["snapshot"] is None for item in detail["items"])

    repeat = preview_bom(auth_client, csv_body, version_id=version_id)
    assert repeat.status_code == 200, repeat.text
    repeat_body = repeat.json()
    assert repeat_body["valid_rows"] == 0
    assert all(not row["can_commit"] for row in repeat_body["rows"])

    create_local_user(auth_client, "bom-import-viewer", "Viewer")
    create_local_user(auth_client, "bom-import-editor", "Editor")
    with logged_in_client(app, "bom-import-viewer", "User-password-123") as viewer:
        denied = preview_bom(viewer, csv_body, version_id=version_id)
        assert denied.status_code == 403
    with logged_in_client(app, "bom-import-editor", "User-password-123") as editor:
        allowed = preview_bom(
            editor,
            "Designator,Quantity\nX1,1\n",
            version_id=version_id,
        )
        # The version already has all designators used above; this row is new and valid.
        assert allowed.status_code == 200, allowed.text

    released = auth_client.post(f"/api/v1/bom-versions/{version_id}/release")
    assert released.status_code == 200, released.text
    locked = preview_bom(auth_client, "Designator,Quantity\nZ1,1\n", version_id=version_id)
    assert locked.status_code == 409
    assert locked.json()["code"] == "bom_version_locked"
    missing_version = preview_bom(auth_client, "Designator,Quantity\nZ1,1\n", version_id=None)
    assert missing_version.status_code == 422
    assert missing_version.json()["code"] == "bom_version_id_required"


def test_bom_xlsx_import_and_unit_aliases(auth_client: TestClient):
    category = create_category(auth_client, "BXLS", "BOM XLSX")
    part = create_part(
        auth_client,
        internal_code="XLSX-1",
        name="XLSX Part",
        category_id=category["id"],
        base_unit="pcs",
        quantity_scale=0,
    )
    _project, _bom, version = create_bom_bundle(auth_client, "BXLS")
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(["Designator", "Quantity", "内部物料号", "Unit"])
    sheet.append(["X1", 2, "XLSX-1", "pcs"])
    buffer = io.BytesIO()
    workbook.save(buffer)
    content = buffer.getvalue()
    preview = preview_bom(
        auth_client,
        content,
        version_id=version["id"],
        filename="bom.xlsx",
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    assert preview.status_code == 200, preview.text
    body = preview.json()
    assert body["valid_rows"] == 1
    row = body["rows"][0]
    assert row["data"]["part_id"] == part["id"]
    assert row["data"]["quantity"] == "2"
    assert row["data"]["unit"] == "pcs"
    commit = auth_client.post(f"/api/v1/imports/{body['job_id']}/commit", json={})
    assert commit.status_code == 200, commit.text
    assert commit.json()["applied_rows"] == 1
