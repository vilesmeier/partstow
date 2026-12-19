from __future__ import annotations

import csv
import io

from fastapi.testclient import TestClient
from openpyxl import Workbook

from tests.test_inventory import api_receive
from tests.test_material import (
    create_category,
    create_location,
    create_manufacturer,
    create_part,
    create_supplier,
)
from tests.test_shortage import add_bom_item, create_bom_bundle, release_version


def _read_csv(response) -> list[dict[str, str]]:
    reader = csv.reader(io.StringIO(response.content.decode("utf-8-sig")))
    rows = list(reader)
    header = rows[0]
    return [dict(zip(header, row, strict=True)) for row in rows[1:]]


def _new_bom_version(client: TestClient, bom_id: str, payload: dict) -> dict:
    response = client.post(f"/api/v1/boms/{bom_id}/versions", json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def test_bom_metadata_validation_tree_subusage_upgrade_copy_archive(auth_client: TestClient, db):
    client = auth_client
    category = create_category(client, "META12", "BOM Metadata v1.2")
    leaf = create_part(
        client,
        internal_code="META12-LEAF",
        name="Metadata Leaf",
        category_id=category["id"],
        base_unit="pcs",
        quantity_scale=0,
    )
    me = client.get("/api/v1/auth/me").json()["user"]
    project = client.post(
        "/api/v1/projects", json={"code": "META12", "name": "Metadata Project"}
    ).json()
    main = client.post(
        f"/api/v1/projects/{project['id']}/boms",
        json={
            "code": "MAIN",
            "name": "Main Board",
            "description": "Main engineering board",
            "bom_type": "pcb",
            "design_revision": "REV-A",
            "pcb_revision": "PCB-01",
            "git_url": "https://example.com/repo",
            "eda_url": "https://example.com/eda",
            "doc_url": "https://example.com/doc",
            "maintainer_id": me["id"],
        },
    )
    assert main.status_code == 201, main.text
    main_bom = main.json()
    assert main_bom["bom_type"] == "pcb"
    assert main_bom["maintainer_id"] == me["id"]
    assert main_bom["status"] == "active"
    listed = client.get(
        "/api/v1/boms", params={"q": "META12", "bom_type": "pcb", "status": "active"}
    )
    assert listed.status_code == 200, listed.text
    assert [item["code"] for item in listed.json()["items"]] == ["MAIN"]

    child = client.post(
        f"/api/v1/projects/{project['id']}/boms",
        json={"code": "CHILD", "name": "Child Board", "bom_type": "board"},
    ).json()
    child_v1 = _new_bom_version(client, child["id"], {"version": "1"})
    add_bom_item(
        client,
        child_v1["id"],
        part_id=leaf["id"],
        designators="R1",
        quantity="1",
        unit="pcs",
    )
    child_v1_released = release_version(client, child_v1["id"])
    child_v2 = _new_bom_version(
        client,
        child["id"],
        {
            "version": "2",
            "copy_from_version_id": child_v1["id"],
            "previous_version_id": child_v1["id"],
            "note": "second revision",
        },
    )
    assert child_v2["previous_version_id"] == child_v1["id"]
    assert child_v2["previous_version"] == "1"
    add_bom_item(
        client,
        child_v2["id"],
        part_id=leaf["id"],
        designators="R2",
        quantity="2",
        unit="pcs",
    )
    child_v2_detail = client.get(f"/api/v1/bom-versions/{child_v2['id']}").json()
    assert child_v2_detail["revision"] == 2
    child_v2_released = release_version(client, child_v2["id"])

    main_version = _new_bom_version(
        client,
        main_bom["id"],
        {
            "version": "A",
            "note": "initial",
            "design_revision": "REV-A",
            "doc_url": "https://example.com/version-a",
        },
    )
    add_bom_item(
        client,
        main_version["id"],
        child_bom_version_id=child_v1["id"],
        designators="A1",
        quantity="2",
        unit="pcs",
    )
    add_bom_item(
        client,
        main_version["id"],
        part_id=leaf["id"],
        designators="R1",
        quantity="1",
        unit="pcs",
    )
    tree = client.get(
        f"/api/v1/bom-versions/{main_version['id']}/tree",
        params={"planned_quantity": 2},
    )
    assert tree.status_code == 200, tree.text
    tree_body = tree.json()
    assert tree_body["planned_quantity"] == 2
    assert tree_body["max_depth"] == 1
    assert tree_body["issues"] == []
    root_node = tree_body["root"]
    child_item = next(item for item in root_node["items"] if item["child"])
    assert child_item["child_version"]["version"] == "1"
    assert child_item["child"]["items"][0]["per_root_quantity"] == "2"
    assert child_item["root_multiplier"] == "1"

    draft_bom = client.post(
        f"/api/v1/projects/{project['id']}/boms",
        json={"code": "EMPTY", "name": "Empty Board"},
    ).json()
    empty_version = _new_bom_version(client, draft_bom["id"], {"version": "1"})
    validation = client.get(f"/api/v1/bom-versions/{empty_version['id']}/validation")
    assert validation.status_code == 200, validation.text
    assert validation.json()["ok"] is False
    assert validation.json()["errors"][0]["code"] == "bom_version_empty"
    main_validation = client.get(f"/api/v1/bom-versions/{main_version['id']}/validation")
    assert main_validation.status_code == 200, main_validation.text
    assert main_validation.json()["ok"] is True

    main_released = release_version(client, main_version["id"])
    assert main_released["design_revision"] == "REV-A"
    assert main_released["doc_url"] == "https://example.com/version-a"

    top = client.post(
        f"/api/v1/projects/{project['id']}/boms",
        json={"code": "TOP", "name": "Top Assembly", "bom_type": "system"},
    ).json()
    top_version = _new_bom_version(client, top["id"], {"version": "1"})
    add_bom_item(
        client,
        top_version["id"],
        child_bom_version_id=main_version["id"],
        designators="T1",
        quantity="1",
        unit="pcs",
    )

    usage = client.get(
        f"/api/v1/boms/{child['id']}/where-used",
        params={"version_id": child_v1["id"]},
    )
    assert usage.status_code == 200, usage.text
    usage_body = usage.json()
    assert usage_body["total"] == 2
    direct_entry = next(entry for entry in usage_body["items"] if entry["direct"])
    assert direct_entry["bom_code"] == "MAIN"
    assert direct_entry["referenced_version"] == "1"
    assert direct_entry["latest_version"] == "2"
    assert direct_entry["outdated"] is True
    indirect_entry = next(entry for entry in usage_body["items"] if not entry["direct"])
    assert indirect_entry["level"] == 2
    assert indirect_entry["bom_code"] == "TOP"
    outdated_only = client.get(
        f"/api/v1/boms/{child['id']}/where-used",
        params={"version_id": child_v1["id"], "outdated_only": "true"},
    )
    assert outdated_only.json()["total"] == 2

    upgrades = client.get(f"/api/v1/bom-versions/{main_version['id']}/subassembly-upgrades")
    assert upgrades.status_code == 200, upgrades.text
    upgrade_rows = upgrades.json()
    assert len(upgrade_rows) == 1
    assert upgrade_rows[0]["current_child"]["bom_version_id"] == child_v1["id"]
    candidates = upgrade_rows[0]["candidates"]
    assert [candidate["version"] for candidate in candidates] == ["2"]
    assert candidates[0]["diff_summary"]["added"] == 1

    assert child_v1_released["state"] == "released"
    assert child_v2_released["state"] == "released"

    copied = client.post(
        f"/api/v1/boms/{child['id']}/copy",
        json={
            "project_id": project["id"],
            "code": "CHILD-COPY",
            "name": "Child Copy",
            "version": "COPY",
        },
    )
    assert copied.status_code == 201, copied.text
    copied_body = copied.json()
    assert copied_body["versions"][0]["state"] == "draft"
    copied_detail = client.get(f"/api/v1/bom-versions/{copied_body['versions'][0]['id']}")
    assert copied_detail.status_code == 200, copied_detail.text
    copied_items = copied_detail.json()["items"]
    assert len(copied_items) == 2
    assert all(item["snapshot"] is not None for item in copied_items)
    assert all(item["origin_item_id"] for item in copied_items)

    archived = client.post(f"/api/v1/boms/{copied_body['id']}/archive")
    assert archived.status_code == 200, archived.text
    assert archived.json()["status"] == "archived"
    blocked = client.post(f"/api/v1/boms/{copied_body['id']}/versions", json={"version": "2"})
    assert blocked.status_code == 409
    assert blocked.json()["code"] == "bom_archived"
    restored = client.post(f"/api/v1/boms/{copied_body['id']}/unarchive")
    assert restored.status_code == 200
    assert restored.json()["status"] == "active"


def test_multi_root_plan_dnp_disabled_overlap_and_purchase_conversion(
    auth_client: TestClient,
):
    client = auth_client
    category = create_category(client, "PLAN12", "Plan v1.2")
    dnp_part = create_part(
        client,
        internal_code="PLAN12-DNP",
        name="DNP Part",
        category_id=category["id"],
        base_unit="pcs",
        quantity_scale=0,
    )
    disabled_part = create_part(
        client,
        internal_code="PLAN12-OFF",
        name="Disabled Part",
        category_id=category["id"],
        base_unit="pcs",
        quantity_scale=0,
    )
    project_a, bom_a, version_a = create_bom_bundle(client, "PLANA")
    leaf = create_part(
        client,
        internal_code="PLAN12-LEAF",
        name="Shared Leaf",
        category_id=category["id"],
        base_unit="pcs",
        quantity_scale=0,
    )
    location = create_location(client, "PLAN-LOC", "Plan Stock", availability="normal")
    api_receive(
        client,
        part_id=leaf["id"],
        location_id=location["id"],
        lot_code="PLAN-LOT",
        quantity="3",
    )
    add_bom_item(
        client,
        version_a["id"],
        part_id=leaf["id"],
        designators="R1",
        quantity="1",
        unit="pcs",
    )
    add_bom_item(
        client,
        version_a["id"],
        part_id=dnp_part["id"],
        designators="C1",
        quantity="1",
        unit="pcs",
        dnp=True,
    )
    disabled_item = add_bom_item(
        client,
        version_a["id"],
        part_id=disabled_part["id"],
        designators="U1",
        quantity="1",
        unit="pcs",
    )
    update = client.patch(
        f"/api/v1/bom-versions/{version_a['id']}/items/{disabled_item['id']}",
        json={"enabled": False},
    )
    assert update.status_code == 200, update.text
    release_version(client, version_a["id"])

    project_b, bom_b, version_b = create_bom_bundle(client, "PLANB")
    add_bom_item(
        client,
        version_b["id"],
        part_id=leaf["id"],
        designators="R1",
        quantity="1",
        unit="pcs",
    )
    release_version(client, version_b["id"])

    payload = {
        "roots": [
            {"bom_version_id": version_a["id"], "planned_quantity": 2},
            {"bom_version_id": version_b["id"], "planned_quantity": 3},
        ]
    }
    analysis = client.post("/api/v1/shortage-plans/analyze", json=payload)
    assert analysis.status_code == 200, analysis.text
    body = analysis.json()
    assert len(body["roots"]) == 2
    leaf_row = next(part for part in body["parts"] if part["part_id"] == leaf["id"])
    assert leaf_row["requirement"] == "5"
    assert leaf_row["available_stock"] == "3"
    assert leaf_row["in_transit"] == "0"
    assert leaf_row["realtime_shortage"] == "2"
    assert leaf_row["projected_shortage"] == "2"
    assert len(leaf_row["sources"]) == 2
    assert {source["path"][0]["bom_version_id"] for source in leaf_row["sources"]} == {
        version_a["id"],
        version_b["id"],
    }
    assert leaf_row["stock_lots"][0]["quantity"] == "3"
    assert body["ready_now"] is False
    assert {item["reason"] for item in body["excluded"]} == {"dnp", "disabled"}
    assert body["pending"] == []

    top_bom = client.post(
        f"/api/v1/projects/{project_a['id']}/boms",
        json={"code": "TOP", "name": "Outer Assembly"},
    ).json()
    top_version = _new_bom_version(client, top_bom["id"], {"version": "1"})
    add_bom_item(
        client,
        top_version["id"],
        child_bom_version_id=version_a["id"],
        designators="T1",
        quantity="1",
        unit="pcs",
    )
    overlap = client.post(
        "/api/v1/shortage-plans/analyze",
        json={
            "roots": [
                {"bom_version_id": top_version["id"], "planned_quantity": 1},
                {"bom_version_id": version_a["id"], "planned_quantity": 1},
            ]
        },
    )
    assert overlap.status_code == 409, overlap.text
    assert overlap.json()["code"] == "bom_plan_overlap"
    confirmed = client.post(
        "/api/v1/shortage-plans/analyze",
        json={
            "roots": [
                {"bom_version_id": top_version["id"], "planned_quantity": 1},
                {"bom_version_id": version_a["id"], "planned_quantity": 1},
            ],
            "confirm_overlap": True,
        },
    )
    assert confirmed.status_code == 200, confirmed.text
    confirmed_body = confirmed.json()
    assert confirmed_body["overlap_warnings"][0]["relationship"] == "ancestor"
    confirmed_leaf = next(part for part in confirmed_body["parts"] if part["part_id"] == leaf["id"])
    assert confirmed_leaf["requirement"] == "2"

    conversion = client.post(
        "/api/v1/purchase-requests/from-shortage-plan",
        json={**payload, "basis": "realtime"},
    )
    assert conversion.status_code == 201, conversion.text
    conversion_body = conversion.json()
    assert len(conversion_body["created"]) == 1
    request_id = conversion_body["created"][0]["purchase_request_id"]
    request_detail = client.get(f"/api/v1/purchase-requests/{request_id}")
    assert request_detail.status_code == 200, request_detail.text
    request = request_detail.json()
    assert request["project_id"] is None
    assert request["bom_version_id"] is None
    assert request["requested_qty"] == "2"
    source_ref = request["source_ref"]
    assert len(source_ref["roots"]) == 2
    assert len(source_ref["bom_items"]) == 2
    duplicate = client.post(
        "/api/v1/purchase-requests/from-shortage-plan",
        json={**payload, "basis": "realtime"},
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["code"] == "purchase_request_exists"


def test_bom_import_templates_sheets_strategies_and_concurrency(auth_client: TestClient):
    from tests.test_bom_import import preview_bom

    client = auth_client
    category = create_category(client, "IMPV12", "Import v1.2")
    manufacturer = create_manufacturer(client, "Import Maker v12")
    supplier = create_supplier(client, "Import Supplier v12")
    part = create_part(
        client,
        internal_code="IMPV12-P",
        name="Import Part",
        category_id=category["id"],
        manufacturer_id=manufacturer["id"],
        mpn="IMPV12-MPN",
        package="0603",
        base_unit="pcs",
        quantity_scale=0,
    )
    channel = client.post(
        f"/api/v1/parts/{part['id']}/supplier-parts",
        json={"supplier_id": supplier["id"], "sku": "IMPV12-SKU"},
    )
    assert channel.status_code == 201, channel.text
    _project, bom, version = create_bom_bundle(client, "IMPV12")
    version_id = version["id"]

    templates = client.get("/api/v1/import-templates")
    assert templates.status_code == 200, templates.text
    assert {"builtin:altium", "builtin:kicad", "builtin:partstow"} <= {
        item["id"] for item in templates.json()
    }
    custom = client.post(
        "/api/v1/import-templates",
        json={
            "name": "IMPV12 custom",
            "description": "test template",
            "field_mapping": {
                "Designator": "designators",
                "Qty": "quantity",
                "Supplier": "supplier",
                "Supplier Part Number": "supplier_sku",
                "Internal Code": "internal_code",
                "Description": "raw_description",
            },
        },
    )
    assert custom.status_code == 201, custom.text
    custom_id = custom.json()["id"]
    builtin_delete = client.delete("/api/v1/import-templates/builtin:altium")
    assert builtin_delete.status_code == 422
    assert builtin_delete.json()["code"] == "builtin_template_locked"

    first_csv = (
        "Designator,Qty,Supplier,Supplier Part Number,Internal Code\n"
        "R1,1,,,IMPV12-P\n"
        "R2,2,Import Supplier v12,IMPV12-SKU,\n"
    )
    preview = preview_bom(
        client,
        first_csv,
        version_id=version_id,
        options={"template_id": custom_id, "bom_strategy": "append"},
    )
    assert preview.status_code == 200, preview.text
    body = preview.json()
    assert body["template_id"] == custom_id
    assert body["template_name"] == "IMPV12 custom"
    assert body["field_mapping"]["Supplier Part Number"] == "supplier_sku"
    assert body["matched_rows"] == 2
    assert body["bom_diff"]["creates"] == 2
    assert body["rows"][1]["data"]["part_id"] == part["id"]
    assert body["rows"][1]["data"]["raw_description"] is None
    committed = client.post(f"/api/v1/imports/{body['job_id']}/commit", json={})
    assert committed.status_code == 200, committed.text
    assert committed.json()["applied_rows"] == 2
    detail = client.get(f"/api/v1/bom-versions/{version_id}").json()
    assert detail["revision"] == 2
    by_designator = {item["designators"]: item for item in detail["items"]}
    assert by_designator["R2"]["raw_supplier"] == "Import Supplier v12"
    assert by_designator["R2"]["raw_supplier_sku"] == "IMPV12-SKU"
    assert by_designator["R1"]["origin_item_id"] == by_designator["R1"]["id"]

    update_csv = (
        "Designator,Qty,Internal Code,Supplier Part Number,Description\n"
        "R1,5,IMPV12-P,,\n"
        "R2,3,,IMPV12-SKU,\n"
    )
    update_preview = preview_bom(
        client,
        update_csv,
        version_id=version_id,
        options={"bom_strategy": "update"},
        filename="update.csv",
    )
    assert update_preview.status_code == 200, update_preview.text
    update_body = update_preview.json()
    assert update_body["bom_diff"]["updates"] == 2
    assert all(row["action"] == "update" for row in update_body["rows"])
    assert all(row["data"]["existing_item_id"] for row in update_body["rows"])
    assert "quantity" in update_body["rows"][0]["data"]["changed_fields"]
    assert update_body["rows"][1]["data"]["part_id"] == part["id"]
    update_commit = client.post(f"/api/v1/imports/{update_body['job_id']}/commit", json={})
    assert update_commit.status_code == 200, update_commit.text
    updated = client.get(f"/api/v1/bom-versions/{version_id}").json()
    quantities = {item["designators"]: item["quantity"] for item in updated["items"]}
    assert quantities == {"R1": "5", "R2": "3"}

    replace_csv = "Designator,Qty,Internal Code\nR2,4,IMPV12-P\n"
    replace_preview = preview_bom(
        client,
        replace_csv,
        version_id=version_id,
        options={"bom_strategy": "replace"},
        filename="replace.csv",
    )
    assert replace_preview.status_code == 200, replace_preview.text
    replace_body = replace_preview.json()
    assert replace_body["bom_diff"]["deletes"] == 2
    assert replace_body["bom_diff"]["removed_items"]
    replace_commit = client.post(f"/api/v1/imports/{replace_body['job_id']}/commit", json={})
    assert replace_commit.status_code == 200, replace_commit.text
    assert replace_commit.json()["deleted_rows"] == 2
    replaced = client.get(f"/api/v1/bom-versions/{version_id}").json()
    assert [item["designators"] for item in replaced["items"]] == ["R2"]

    deleted_template = client.delete(f"/api/v1/import-templates/{custom_id}")
    assert deleted_template.status_code == 204
    missing_template = preview_bom(
        client,
        "Designator,Qty\nR1,1\n",
        version_id=version_id,
        options={"template_id": custom_id},
        filename="missing-template.csv",
    )
    assert missing_template.status_code == 422
    assert missing_template.json()["code"] == "import_template_not_found"

    # XLSX sheet selection.
    sheet_bom = client.post(
        f"/api/v1/projects/{_project['id']}/boms",
        json={"code": "SHEET", "name": "Sheet Import"},
    ).json()
    sheet_version = _new_bom_version(client, sheet_bom["id"], {"version": "1"})
    workbook = Workbook()
    cover = workbook.active
    cover.title = "Cover"
    cover.append(["Not", "a", "BOM"])
    data_sheet = workbook.create_sheet("BOM")
    data_sheet.append(["Designator", "Qty", "Internal Code"])
    data_sheet.append(["R1", "1", "IMPV12-P"])
    buffer = io.BytesIO()
    workbook.save(buffer)
    sheet_preview = preview_bom(
        client,
        buffer.getvalue(),
        version_id=sheet_version["id"],
        filename="sheets.xlsx",
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        options={"sheet_name": "BOM"},
    )
    assert sheet_preview.status_code == 200, sheet_preview.text
    sheet_body = sheet_preview.json()
    assert sheet_body["available_sheets"] == ["Cover", "BOM"]
    assert sheet_body["selected_sheet"] == "BOM"
    assert sheet_body["valid_rows"] == 1
    wrong_sheet = preview_bom(
        client,
        buffer.getvalue(),
        version_id=sheet_version["id"],
        filename="sheets.xlsx",
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        options={"sheet_name": "Missing"},
    )
    assert wrong_sheet.status_code == 422
    assert wrong_sheet.json()["code"] == "sheet_not_found"

    # GB18030 CSV decoding.
    encoding_preview = preview_bom(
        client,
        "内部编号,位号,数量,单位\nIMPV12-P,R9,1,pcs\n".encode("gb18030"),
        version_id=sheet_version["id"],
        filename="gb.csv",
        options={"encoding": "gb18030"},
    )
    assert encoding_preview.status_code == 200, encoding_preview.text
    encoding_body = encoding_preview.json()
    assert encoding_body["rows"][0]["data"]["part_id"] == part["id"]
    assert encoding_body["rows"][0]["data"]["designators"] == "R9"

    # Package mismatch is a conflict, not an automatic match.
    mismatch_preview = preview_bom(
        client,
        "Designator,Qty,Manufacturer,MPN,Package\nR8,1,Import Maker v12,IMPV12-MPN,0805\n",
        version_id=sheet_version["id"],
        filename="mismatch.csv",
    )
    assert mismatch_preview.status_code == 200, mismatch_preview.text
    mismatch_body = mismatch_preview.json()
    assert mismatch_body["rows"][0]["data"]["part_id"] is None
    assert "package_mismatch" in mismatch_body["rows"][0]["warnings"]
    assert mismatch_body["conflict_rows"] >= 1

    # Concurrency: modifying the draft after preview rejects the stale commit.
    concurrency_bom = client.post(
        f"/api/v1/projects/{_project['id']}/boms",
        json={"code": "CONC", "name": "Concurrency"},
    ).json()
    concurrency_version = _new_bom_version(client, concurrency_bom["id"], {"version": "1"})
    concurrency_item = add_bom_item(
        client,
        concurrency_version["id"],
        part_id=part["id"],
        designators="R1",
        quantity="1",
        unit="pcs",
    )
    stale_preview = preview_bom(
        client,
        "Designator,Qty\nR1,2\n",
        version_id=concurrency_version["id"],
        options={"bom_strategy": "update"},
        filename="stale.csv",
    )
    assert stale_preview.status_code == 200, stale_preview.text
    edited = client.patch(
        f"/api/v1/bom-versions/{concurrency_version['id']}/items/{concurrency_item['id']}",
        json={"quantity": "3"},
    )
    assert edited.status_code == 200, edited.text
    stale_commit = client.post(f"/api/v1/imports/{stale_preview.json()['job_id']}/commit", json={})
    assert stale_commit.status_code == 409, stale_commit.text
    assert stale_commit.json()["code"] == "bom_version_conflict"


def test_bom_exports_ai_summaries_and_mcp_tools(auth_client: TestClient):
    from tests.test_ai import configure_ai
    from tests.test_api_tokens import create_token
    from tests.test_bom_import import preview_bom
    from tests.test_mcp import _enable, _initialize, _tool

    client = auth_client
    category = create_category(client, "OUT12", "Outputs v1.2")
    leaf = create_part(
        client,
        internal_code="OUT12-LEAF",
        name="Output Leaf",
        category_id=category["id"],
        base_unit="pcs",
        quantity_scale=0,
    )
    project, main_bom, main_version = create_bom_bundle(client, "OUT12")
    child_bom = client.post(
        f"/api/v1/projects/{project['id']}/boms",
        json={"code": "SUB", "name": "Sub Board"},
    ).json()
    child_version = _new_bom_version(client, child_bom["id"], {"version": "1"})
    add_bom_item(
        client,
        child_version["id"],
        part_id=leaf["id"],
        designators="R1-R2",
        quantity="2",
        unit="pcs",
    )
    release_version(client, child_version["id"])
    add_bom_item(
        client,
        main_version["id"],
        child_bom_version_id=child_version["id"],
        designators="A1",
        quantity="2",
        unit="pcs",
    )
    add_bom_item(
        client,
        main_version["id"],
        part_id=leaf["id"],
        designators="R10",
        quantity="1",
        unit="pcs",
        dnp=True,
    )
    add_bom_item(
        client,
        main_version["id"],
        designators="U1",
        quantity="1",
        raw_mpn="UNKNOWN-12",
        raw_name="Pending Line",
    )
    release_version(client, main_version["id"])

    leaves = client.get(
        "/api/v1/exports/bom-exploded",
        params={"bom_version_id": main_version["id"], "planned_quantity": 3},
    )
    assert leaves.status_code == 200, leaves.text
    leaf_rows = _read_csv(leaves)
    part_rows = [row for row in leaf_rows if row["row_type"] == "part"]
    assert len(part_rows) == 1
    assert part_rows[0]["designators"] == "R1-R2"
    assert part_rows[0]["source_requirement"] == "12"
    assert part_rows[0]["part_requirement"] == "12"
    assert part_rows[0]["path_designators"] == "A1 > R1-R2"
    pending_rows = [row for row in leaf_rows if row["row_type"] == "pending"]
    assert pending_rows[0]["reason"] == "unmatched_part"
    assert all(row.get("row_type") != "excluded" for row in leaf_rows)

    aggregate = client.get(
        "/api/v1/exports/bom-aggregate",
        params={"bom_version_id": main_version["id"], "planned_quantity": 3},
    )
    assert aggregate.status_code == 200, aggregate.text
    aggregate_rows = _read_csv(aggregate)
    assert {row["row_type"] for row in aggregate_rows} == {"part", "pending"}
    part_row = next(row for row in aggregate_rows if row["row_type"] == "part")
    assert part_row["requirement"] == "12"
    custom_csv = client.get(
        "/api/v1/exports/bom",
        params={"bom_version_id": main_version["id"]},
    )
    assert custom_csv.status_code == 200
    raw_rows = _read_csv(custom_csv)
    assert {row["designators"] for row in raw_rows} == {"A1", "R10", "U1"}
    assert all("bom_type" in row for row in raw_rows)

    new_version = _new_bom_version(
        client,
        main_bom["id"],
        {"version": "B", "copy_from_version_id": main_version["id"]},
    )
    copied_items = {item["designators"]: item for item in new_version["items"]}
    client.post(
        f"/api/v1/bom-versions/{new_version['id']}/items/batch",
        json={
            "updates": [
                {
                    "item_id": copied_items["A1"]["id"],
                    "quantity": "3",
                }
            ],
            "creates": [
                {
                    "part_id": leaf["id"],
                    "designators": "R20",
                    "quantity": "1",
                    "unit": "pcs",
                }
            ],
        },
    )
    diff_export = client.get(
        "/api/v1/exports/bom-diff",
        params={
            "bom_version_id": main_version["id"],
            "other_version_id": new_version["id"],
            "planned_quantity": 2,
        },
    )
    assert diff_export.status_code == 200, diff_export.text
    diff_rows = _read_csv(diff_export)
    row_types = {row["row_type"] for row in diff_rows}
    assert {"line", "requirement"} <= row_types
    assert any(row["change_type"] in {"changed", "added"} for row in diff_rows)

    configure_ai(
        client,
        {
            "summary": "BOM change summary",
            "key_changes": ["quantity changed"],
            "risks": ["new shortage"],
            "caveats": ["pending lines exist"],
            "missing_information": ["supplier lead time"],
        },
    )
    diff_ai = client.post(
        "/api/v1/ai/bom-diff-summary",
        json={
            "base_version_id": main_version["id"],
            "other_version_id": new_version["id"],
            "planned_quantity": 2,
            "confirm_send": True,
        },
    )
    assert diff_ai.status_code == 200, diff_ai.text
    assert diff_ai.json()["summary"] == "BOM change summary"
    shortage_ai = client.post(
        "/api/v1/ai/bom-shortage-summary",
        json={
            "bom_version_id": main_version["id"],
            "planned_quantity": 2,
            "confirm_send": True,
        },
    )
    assert shortage_ai.status_code == 200, shortage_ai.text
    assert shortage_ai.json()["key_changes"] == ["quantity changed"]

    import_preview = preview_bom(
        client,
        "Designator,Qty\nX1,abc\n",
        version_id=new_version["id"],
        filename="ai-import.csv",
    )
    assert import_preview.status_code == 200, import_preview.text
    import_ai = client.post(
        "/api/v1/ai/import-summary",
        json={"import_job_id": import_preview.json()["job_id"], "confirm_send": True},
    )
    assert import_ai.status_code == 200, import_ai.text
    assert import_ai.json()["summary"] == "BOM change summary"

    _enable(client)
    token = create_token(
        client,
        scopes=["materials:read", "projects:read"],
        name="bom-v12-mcp",
    )["token"]
    _initialize(client, token)
    tree_tool = _tool(client, token, "get_bom_tree", {"bom_version_id": main_version["id"]})
    assert tree_tool["max_depth"] == 1
    usage_tool = _tool(client, token, "get_bom_usage", {"bom_id": child_bom["id"]})
    assert usage_tool["total"] == 2
    explode_tool = _tool(
        client, token, "explode_bom", {"bom_version_id": main_version["id"], "planned_quantity": 1}
    )
    assert explode_tool["is_multi_level"] is True
    compare_tool = _tool(
        client,
        token,
        "compare_bom_versions",
        {
            "version_id": main_version["id"],
            "other_version_id": new_version["id"],
            "planned_quantity": 2,
        },
    )
    assert compare_tool["summary"]["changed"] == 1
    plan_tool = _tool(
        client,
        token,
        "analyze_bom_plan",
        {
            "roots": [
                {"bom_version_id": main_version["id"], "planned_quantity": 1},
                {"bom_version_id": new_version["id"], "planned_quantity": 1},
            ]
        },
    )
    assert len(plan_tool["roots"]) == 2
