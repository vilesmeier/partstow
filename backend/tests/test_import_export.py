from __future__ import annotations

import io
import json

from fastapi.testclient import TestClient
from openpyxl import Workbook, load_workbook

from tests.test_auth_rbac import create_local_user, login


def create_setup(client: TestClient) -> dict:
    category = client.post("/api/v1/categories", json={"code": "IMP", "name": "Import"})
    assert category.status_code == 201, category.text
    manufacturer = client.post("/api/v1/manufacturers", json={"name": "ImportMaker"})
    assert manufacturer.status_code == 201, manufacturer.text
    location = client.post("/api/v1/locations", json={"code": "IMP-LOC", "name": "Import Location"})
    assert location.status_code == 201, location.text
    part = client.post(
        "/api/v1/parts",
        json={
            "internal_code": "IMP-BASE",
            "name": "Base import part",
            "category_id": category.json()["id"],
            "base_unit": "pcs",
            "quantity_scale": 0,
        },
    )
    assert part.status_code == 201, part.text
    return {
        "category_id": category.json()["id"],
        "manufacturer_id": manufacturer.json()["id"],
        "location_id": location.json()["id"],
        "part_id": part.json()["id"],
    }


def preview_parts(
    client: TestClient,
    content: str,
    *,
    options: dict | None = None,
    filename: str = "parts.csv",
):
    data = {"import_type": "parts"}
    if options is not None:
        data["options"] = json.dumps(options)
    return client.post(
        "/api/v1/imports/preview",
        data=data,
        files={"file": (filename, content.encode("utf-8"), "text/csv")},
    )


def test_parts_import_auto_mapping_create_duplicate_and_update(auth_client: TestClient):
    create_setup(auth_client)
    csv_body = (
        "内部编号,物料名称,分类编码,制造商,型号,单位,数量精度,最低库存,标签,封装\n"
        "IMP-1,Imported One,IMP,ImportMaker,IMPN-1,pcs,0,2,alpha;beta,TO-220\n"
        "IMP-1,Duplicate code,IMP,ImportMaker,IMPN-2,pcs,0,2,,TO-220\n"
    )
    preview = preview_parts(auth_client, csv_body)
    assert preview.status_code == 200, preview.text
    body = preview.json()
    assert body["valid_rows"] == 1
    assert body["invalid_rows"] == 1
    assert body["rows"][0]["action"] == "create"
    assert "duplicate_row" in body["rows"][1]["errors"]
    commit = auth_client.post(
        f"/api/v1/imports/{body['job_id']}/commit",
        json={"selected_rows": [2]},
    )
    assert commit.status_code == 200, commit.text
    assert commit.json()["applied_rows"] == 1
    assert commit.json()["rows"][0]["status"] == "created"
    imported = auth_client.get("/api/v1/parts", params={"q": "IMP-1"})
    assert imported.json()["total"] == 1
    part = imported.json()["items"][0]
    assert part["mpn"] == "IMPN-1"
    assert part["manufacturer_name"] == "ImportMaker"
    assert set(part["tags"]) == {"alpha", "beta"}

    update_csv = (
        "internal_code,name,package,manufacturer,mpn,status\n"
        "IMP-1,Updated One,DPAK,ImportMaker,IMPN-1-U,active\n"
    )
    update_preview = preview_parts(
        auth_client,
        update_csv,
        options={
            "mode": "update",
            "match_field": "internal_code",
            "update_fields": ["name", "package", "mpn", "status"],
        },
    )
    assert update_preview.status_code == 200, update_preview.text
    update_body = update_preview.json()
    assert update_body["rows"][0]["action"] == "update"
    assert update_body["valid_rows"] == 1
    update_commit = auth_client.post(f"/api/v1/imports/{update_body['job_id']}/commit", json={})
    assert update_commit.status_code == 200, update_commit.text
    assert update_commit.json()["rows"][0]["status"] == "updated"
    updated = auth_client.get(f"/api/v1/parts/{part['id']}").json()
    assert updated["name"] == "Updated One"
    assert updated["package"] == "DPAK"
    assert updated["mpn"] == "IMPN-1-U"
    assert updated["revision"] == 2

    duplicate_csv = (
        "internal_code,name,category_code,manufacturer,mpn,base_unit\n"
        "IMP-2,Duplicate candidate,IMP,ImportMaker,IMPN-1-U,pcs\n"
    )
    duplicate_preview = preview_parts(auth_client, duplicate_csv)
    assert duplicate_preview.status_code == 200
    assert "duplicate_candidate" in duplicate_preview.json()["rows"][0]["errors"]
    assert duplicate_preview.json()["valid_rows"] == 0


def test_import_mapping_xlsx_and_required_parameter_error(auth_client: TestClient):
    create_setup(auth_client)
    bad_mapping = preview_parts(auth_client, "foo,bar\n1,2\n")
    assert bad_mapping.status_code == 422
    error = bad_mapping.json()
    assert error["code"] == "missing_required_mapping"
    assert "missing_required_fields" in error["details"]

    required_category = auth_client.post(
        "/api/v1/categories", json={"code": "IMPR", "name": "Import Required"}
    )
    assert required_category.status_code == 201
    definition = auth_client.post(
        f"/api/v1/categories/{required_category.json()['id']}/parameters",
        json={
            "key": "voltage",
            "label": "Voltage",
            "data_type": "number",
            "unit_family": "voltage",
            "base_unit": "V",
            "scale": 2,
            "required": True,
        },
    )
    assert definition.status_code == 201
    csv_body = (
        "internal_code,name,category_code,base_unit\nIMPR-1,Required category part,IMPR,pcs\n"
    )
    required_preview = preview_parts(auth_client, csv_body)
    assert required_preview.status_code == 200
    assert "required_parameters_missing" in required_preview.json()["rows"][0]["errors"]

    parameter_csv = (
        "internal_code,name,category_code,base_unit,voltage\n"
        "IMPR-2,Imported with parameter,IMPR,pcs,0.65 kV\n"
    )
    parameter_preview = preview_parts(auth_client, parameter_csv)
    assert parameter_preview.status_code == 200, parameter_preview.text
    parameter_body = parameter_preview.json()
    assert parameter_body["field_mapping"]["voltage"] == "param:voltage"
    assert parameter_body["valid_rows"] == 1
    parameter_commit = auth_client.post(
        f"/api/v1/imports/{parameter_body['job_id']}/commit", json={}
    )
    assert parameter_commit.status_code == 200, parameter_commit.text
    imported = auth_client.get("/api/v1/parts", params={"q": "IMPR-2"}).json()
    assert imported["total"] == 1
    detail = auth_client.get(f"/api/v1/parts/{imported['items'][0]['id']}").json()
    voltage = next(item for item in detail["parameters"] if item["key"] == "voltage")
    assert voltage["value"] == "650.00"
    assert voltage["value_unit"] == "V"

    workbook = Workbook()
    sheet = workbook.active
    sheet.append(["internal_code", "name", "category_code", "base_unit"])
    sheet.append(["XLSX-1", "XLSX Part", "IMP", "pcs"])
    buffer = io.BytesIO()
    workbook.save(buffer)
    xlsx_preview = auth_client.post(
        "/api/v1/imports/preview",
        data={"import_type": "parts"},
        files={
            "file": (
                "parts.xlsx",
                buffer.getvalue(),
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
    )
    assert xlsx_preview.status_code == 200, xlsx_preview.text
    assert xlsx_preview.json()["valid_rows"] == 1


def test_opening_stock_import_commit_idempotency_and_duplicate_file(
    auth_client: TestClient,
):
    setup = create_setup(auth_client)
    csv_body = (
        "internal_code,location_code,lot_code,quantity,mfg_date,expiry_date,external_lot,source\n"
        "IMP-BASE,IMP-LOC,OPEN-1,2,2024-01-01,2030-01-01,EXT-1,starter\n"
        "IMP-BASE,IMP-LOC,OPEN-2,3,,,,starter\n"
    )
    preview = auth_client.post(
        "/api/v1/imports/preview",
        data={"import_type": "opening_stock"},
        files={"file": ("opening.csv", csv_body.encode("utf-8"), "text/csv")},
    )
    assert preview.status_code == 200, preview.text
    body = preview.json()
    assert body["valid_rows"] == 2
    job_id = body["job_id"]
    commit = auth_client.post(f"/api/v1/imports/{job_id}/commit", json={})
    assert commit.status_code == 200, commit.text
    assert commit.json()["applied_rows"] == 2
    assert commit.json()["rows"][0]["status"] == "created"
    detail = auth_client.get(f"/api/v1/parts/{setup['part_id']}").json()
    assert detail["available_stock"] == "5"
    movements = auth_client.get("/api/v1/movements", params={"part_id": setup["part_id"]}).json()
    assert movements["total"] == 2
    assert all(item["import_job_id"] == job_id for item in movements["items"])
    assert {item["import_row_number"] for item in movements["items"]} == {2, 3}

    replay = auth_client.post(f"/api/v1/imports/{job_id}/commit", json={})
    assert replay.status_code == 200
    assert replay.json() == commit.json()
    assert auth_client.get(f"/api/v1/parts/{setup['part_id']}").json()["available_stock"] == "5"

    second_preview = auth_client.post(
        "/api/v1/imports/preview",
        data={"import_type": "opening_stock"},
        files={"file": ("opening.csv", csv_body.encode("utf-8"), "text/csv")},
    )
    assert second_preview.status_code == 200
    second_body = second_preview.json()
    assert second_body["duplicate_file_warning"] is True
    assert second_body["valid_rows"] == 0
    assert all("duplicate_import_file" in row["errors"] for row in second_body["rows"])
    second_commit = auth_client.post(f"/api/v1/imports/{second_body['job_id']}/commit", json={})
    assert second_commit.status_code == 409
    assert second_commit.json()["code"] == "duplicate_import_file"
    jobs = auth_client.get("/api/v1/imports")
    assert jobs.status_code == 200
    assert jobs.json()["total"] == 2
    job = auth_client.get(f"/api/v1/imports/{job_id}")
    assert job.status_code == 200
    assert job.json()["status"] == "committed"


def test_import_permissions_by_type(auth_client: TestClient, app):
    create_setup(auth_client)
    create_local_user(auth_client, "operator-imp", "Operator")
    with TestClient(app) as operator:
        login(operator, "operator-imp", "User-password-123")
        parts_preview = preview_parts(
            operator,
            "internal_code,name,category_code,base_unit\nOP-1,No,IMP,pcs\n",
        )
        assert parts_preview.status_code == 403
        stock_preview = operator.post(
            "/api/v1/imports/preview",
            data={"import_type": "opening_stock"},
            files={
                "file": (
                    "opening.csv",
                    b"internal_code,location_code,lot_code,quantity\nIMP-BASE,IMP-LOC,OP-LOT,1\n",
                    "text/csv",
                )
            },
        )
        assert stock_preview.status_code == 200, stock_preview.text


def test_exports_csv_xlsx_filters_and_permissions(auth_client: TestClient, app):
    setup = create_setup(auth_client)
    add_parameter = auth_client.post(
        f"/api/v1/categories/{setup['category_id']}/parameters",
        json={
            "key": "voltage",
            "label": "Voltage",
            "data_type": "number",
            "unit_family": "voltage",
            "base_unit": "V",
            "scale": 2,
        },
    )
    assert add_parameter.status_code == 201
    part_update = auth_client.patch(
        f"/api/v1/parts/{setup['part_id']}",
        json={
            "revision": 1,
            "manufacturer_id": setup["manufacturer_id"],
            "mpn": "EXP-MPN",
            "package": "SOIC-8",
            "tags": ["export-tag"],
            "parameters": [
                {
                    "definition_id": add_parameter.json()["id"],
                    "value": "3.3",
                }
            ],
        },
    )
    assert part_update.status_code == 200, part_update.text
    receive = auth_client.post(
        "/api/v1/inventory/receive",
        json={
            "part_id": setup["part_id"],
            "location_id": setup["location_id"],
            "lot_code": "EXP-LOT",
            "quantity": "7",
        },
    )
    assert receive.status_code == 200, receive.text

    parts_csv = auth_client.get("/api/v1/exports/parts")
    assert parts_csv.status_code == 200, parts_csv.text
    assert "attachment" in parts_csv.headers["content-disposition"]
    decoded = parts_csv.content.decode("utf-8-sig")
    assert "internal_code" in decoded
    assert "IMP-BASE" in decoded
    assert "export-tag" in decoded
    assert "voltage" in decoded and "3.30 V" in decoded

    filtered_parts = auth_client.get("/api/v1/exports/parts", params={"q": "does-not-exist"})
    assert filtered_parts.status_code == 200
    assert "IMP-BASE" not in filtered_parts.content.decode("utf-8-sig")

    stock_xlsx = auth_client.get("/api/v1/exports/stock", params={"format": "xlsx"})
    assert stock_xlsx.status_code == 200, stock_xlsx.text
    workbook = load_workbook(io.BytesIO(stock_xlsx.content), read_only=True)
    rows = list(workbook.active.iter_rows(values_only=True))
    workbook.close()
    assert rows[0][0] == "internal_code"
    assert "IMP-BASE" in {row[0] for row in rows[1:]}
    assert "7" in {str(cell) for row in rows[1:] for cell in row}

    movements_csv = auth_client.get(
        "/api/v1/exports/movements",
        params={"type": "receive", "part_id": setup["part_id"]},
    )
    assert movements_csv.status_code == 200
    assert "EXP-LOT" in movements_csv.content.decode("utf-8-sig")
    assert "receive" in movements_csv.content.decode("utf-8-sig")

    invalid_format = auth_client.get("/api/v1/exports/parts", params={"format": "pdf"})
    assert invalid_format.status_code == 422
    unknown = auth_client.get("/api/v1/exports/unknown")
    assert unknown.status_code == 404

    create_local_user(auth_client, "viewer-exp", "Viewer")
    with TestClient(app) as viewer:
        login(viewer, "viewer-exp", "User-password-123")
        assert viewer.get("/api/v1/exports/parts").status_code == 200
