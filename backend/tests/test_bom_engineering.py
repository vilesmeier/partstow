from __future__ import annotations

from fastapi.testclient import TestClient

from tests.test_inventory import api_receive
from tests.test_material import create_category, create_location, create_part
from tests.test_shortage import add_bom_item, create_bom_bundle, release_version


def _bom_version(client: TestClient, bom_id: str, version: str) -> dict:
    response = client.post(f"/api/v1/boms/{bom_id}/versions", json={"version": version})
    assert response.status_code == 201, response.text
    return response.json()


def test_designator_ranges_dnp_batch_version_metadata_and_diff(auth_client: TestClient):
    category = create_category(auth_client, "BOMENG", "BOM Engineering")
    part_a = create_part(
        auth_client,
        internal_code="BE-A",
        name="BE Part A",
        category_id=category["id"],
        base_unit="pcs",
        quantity_scale=0,
    )
    part_b = create_part(
        auth_client,
        internal_code="BE-B",
        name="BE Part B",
        category_id=category["id"],
        base_unit="pcs",
        quantity_scale=0,
    )
    _project, bom, version = create_bom_bundle(auth_client, "BE1")
    version_id = version["id"]

    item_a = add_bom_item(
        auth_client,
        version_id,
        part_id=part_a["id"],
        designators="R1-R3",
        quantity="3",
        unit="pcs",
    )
    assert item_a["designator_list"] == ["R1", "R2", "R3"]
    assert item_a["designator_count"] == 3
    assert item_a["dnp"] is False
    item_b = add_bom_item(
        auth_client,
        version_id,
        part_id=part_b["id"],
        designators="C1",
        quantity="1",
        unit="pcs",
        dnp=True,
    )
    assert item_b["dnp"] is True
    item_c = add_bom_item(
        auth_client,
        version_id,
        part_id=part_b["id"],
        designators="U1",
        quantity="1",
        unit="pcs",
    )

    duplicate = auth_client.post(
        f"/api/v1/bom-versions/{version_id}/items",
        json={
            "part_id": part_a["id"],
            "designators": "R2",
            "quantity": "1",
            "unit": "pcs",
        },
    )
    assert duplicate.status_code == 422
    assert duplicate.json()["code"] == "duplicate_bom_designator"
    invalid_range = auth_client.post(
        f"/api/v1/bom-versions/{version_id}/items",
        json={
            "part_id": part_a["id"],
            "designators": "R9-R3",
            "quantity": "1",
            "unit": "pcs",
        },
    )
    assert invalid_range.status_code == 422
    assert invalid_range.json()["code"] == "invalid_designator_range"

    batch = auth_client.post(
        f"/api/v1/bom-versions/{version_id}/items/batch",
        json={
            "updates": [
                {"item_id": item_a["id"], "designators": "C1", "dnp": True},
                {"item_id": item_b["id"], "designators": "R1-R3", "dnp": False},
            ],
            "creates": [
                {
                    "part_id": part_a["id"],
                    "designators": "J1",
                    "quantity": "1",
                    "unit": "pcs",
                }
            ],
            "deletes": [item_c["id"]],
        },
    )
    assert batch.status_code == 200, batch.text
    batch_body = batch.json()
    assert batch_body["created"] == 1
    assert batch_body["updated"] == 2
    assert batch_body["deleted"] == 1
    by_designators = {item["designators"]: item for item in batch_body["version"]["items"]}
    assert set(by_designators) == {"C1", "R1-R3", "J1"}
    assert by_designators["C1"]["dnp"] is True
    assert by_designators["R1-R3"]["dnp"] is False
    assert by_designators["R1-R3"]["designator_list"] == ["R1", "R2", "R3"]

    before = auth_client.get(f"/api/v1/bom-versions/{version_id}").json()
    invalid_batch = auth_client.post(
        f"/api/v1/bom-versions/{version_id}/items/batch",
        json={
            "updates": [{"item_id": item_a["id"], "quantity": "9"}],
            "creates": [
                {
                    "part_id": part_a["id"],
                    "designators": "C1",
                    "quantity": "1",
                    "unit": "pcs",
                }
            ],
        },
    )
    assert invalid_batch.status_code == 422
    assert invalid_batch.json()["code"] == "duplicate_bom_designator"
    after = auth_client.get(f"/api/v1/bom-versions/{version_id}").json()
    assert [item["quantity"] for item in after["items"]] == [
        item["quantity"] for item in before["items"]
    ]

    empty_batch = auth_client.post(f"/api/v1/bom-versions/{version_id}/items/batch", json={})
    assert empty_batch.status_code == 422
    assert empty_batch.json()["code"] == "bom_batch_empty"

    updated_version = auth_client.patch(
        f"/api/v1/bom-versions/{version_id}",
        json={"note": "BOM engineering baseline"},
    )
    assert updated_version.status_code == 200, updated_version.text
    assert updated_version.json()["note"] == "BOM engineering baseline"
    released = release_version(auth_client, version_id)
    assert released["note"] == "BOM engineering baseline"
    locked_update = auth_client.patch(
        f"/api/v1/bom-versions/{version_id}", json={"note": "changed"}
    )
    assert locked_update.status_code == 409
    assert locked_update.json()["code"] == "bom_version_locked"

    copied = auth_client.post(
        f"/api/v1/boms/{bom['id']}/versions",
        json={
            "version": "B",
            "copy_from_version_id": version_id,
            "note": "copied B",
        },
    )
    assert copied.status_code == 201, copied.text
    copied_body = copied.json()
    assert copied_body["note"] == "copied B"
    copied_items = {item["designators"]: item for item in copied_body["items"]}
    assert set(copied_items) == {"C1", "R1-R3", "J1"}
    assert copied_items["C1"]["dnp"] is True
    assert all(item["snapshot"] is not None for item in copied_body["items"])
    assert all(item["snapshot"]["captured_at"] is not None for item in copied_body["items"])

    diff_batch = auth_client.post(
        f"/api/v1/bom-versions/{copied_body['id']}/items/batch",
        json={
            "updates": [
                {
                    "item_id": copied_items["C1"]["id"],
                    "quantity": "2",
                }
            ],
            "creates": [
                {
                    "part_id": part_b["id"],
                    "designators": "K1",
                    "quantity": "1",
                    "unit": "pcs",
                }
            ],
            "deletes": [copied_items["J1"]["id"]],
        },
    )
    assert diff_batch.status_code == 200, diff_batch.text
    diff = auth_client.get(
        f"/api/v1/bom-versions/{version_id}/diff",
        params={"other_version_id": copied_body["id"]},
    )
    assert diff.status_code == 200, diff.text
    diff_body = diff.json()
    assert diff_body["base_version"] == "A"
    assert diff_body["other_version"] == "B"
    assert diff_body["summary"] == {
        "added": 1,
        "removed": 1,
        "changed": 1,
        "unchanged": 1,
    }
    changed = next(change for change in diff_body["changes"] if change["change_type"] == "changed")
    assert changed["changed_fields"] == ["quantity"]
    assert changed["base"]["quantity"] == "3"
    assert changed["other"]["quantity"] == "2"
    added = next(change for change in diff_body["changes"] if change["change_type"] == "added")
    assert added["other"]["designators"] == "K1"
    removed = next(change for change in diff_body["changes"] if change["change_type"] == "removed")
    assert removed["base"]["designators"] == "J1"

    other_project, _other_bom, other_version = create_bom_bundle(auth_client, "BE2")
    assert other_project["id"]
    cross_bom = auth_client.get(
        f"/api/v1/bom-versions/{version_id}/diff",
        params={"other_version_id": other_version["id"]},
    )
    assert cross_bom.status_code == 200, cross_bom.text
    cross_body = cross_bom.json()
    assert cross_body["base_bom_id"] != cross_body["other_bom_id"]
    assert cross_body["base_version"] == "A"
    assert cross_body["other_version"] == "A"


def test_multilevel_bom_lock_shortage_dnp_purchase_trace_and_where_used(
    auth_client: TestClient,
):
    category = create_category(auth_client, "MLB", "Multi-level BOM")
    leaf = create_part(
        auth_client,
        internal_code="ML-LEAF",
        name="Leaf Resistor",
        category_id=category["id"],
        base_unit="pcs",
        quantity_scale=0,
    )
    dnp_part = create_part(
        auth_client,
        internal_code="ML-DNP",
        name="DNP Capacitor",
        category_id=category["id"],
        base_unit="pcs",
        quantity_scale=0,
    )
    location = create_location(auth_client, "ML-LOC", "ML Stock", availability="normal")
    api_receive(
        auth_client,
        part_id=leaf["id"],
        location_id=location["id"],
        lot_code="ML-LOT",
        quantity="4",
    )
    project, main_bom, main_version = create_bom_bundle(auth_client, "ML1")
    child_bom_response = auth_client.post(
        f"/api/v1/projects/{project['id']}/boms",
        json={"code": "SUB", "name": "Sub Board"},
    )
    assert child_bom_response.status_code == 201, child_bom_response.text
    child_bom = child_bom_response.json()
    child_version = _bom_version(auth_client, child_bom["id"], "1")
    add_bom_item(
        auth_client,
        child_version["id"],
        part_id=leaf["id"],
        designators="R1-R2",
        quantity="2",
        unit="pcs",
    )
    add_bom_item(
        auth_client,
        child_version["id"],
        part_id=dnp_part["id"],
        designators="C9",
        quantity="4",
        unit="pcs",
        dnp=True,
    )
    child_released = release_version(auth_client, child_version["id"])
    assert child_released["state"] == "released"
    options = auth_client.get(
        "/api/v1/bom-versions/options",
        params={"q": "SUB", "exclude_version_id": main_version["id"]},
    )
    assert options.status_code == 200, options.text
    assert [option["bom_version_id"] for option in options.json()] == [child_version["id"]]
    assert options.json()[0]["bom_code"] == "SUB"
    assert options.json()[0]["version"] == "1"

    draft_bom = auth_client.post(
        f"/api/v1/projects/{project['id']}/boms",
        json={"code": "DRAFT", "name": "Draft Board"},
    ).json()
    draft_version = _bom_version(auth_client, draft_bom["id"], "1")
    draft_link = auth_client.post(
        f"/api/v1/bom-versions/{main_version['id']}/items",
        json={
            "child_bom_version_id": draft_version["id"],
            "designators": "A0",
            "quantity": "1",
            "unit": "pcs",
        },
    )
    assert draft_link.status_code == 422
    assert draft_link.json()["code"] == "child_bom_version_not_locked"

    child_item = add_bom_item(
        auth_client,
        main_version["id"],
        child_bom_version_id=child_version["id"],
        designators="A1",
        quantity="2",
        unit="pcs",
    )
    assert child_item["child_bom_version_id"] == child_version["id"]
    assert child_item["child_version"]["bom_code"] == "SUB"
    assert child_item["child_version"]["version"] == "1"
    assert child_item["child_version"]["state"] == "released"
    assert child_item["part"] is None
    assert child_item["designator_list"] == ["A1"]
    add_bom_item(
        auth_client,
        main_version["id"],
        part_id=leaf["id"],
        designators="R1",
        quantity="1",
        unit="pcs",
    )
    add_bom_item(
        auth_client,
        main_version["id"],
        part_id=leaf["id"],
        designators="R2",
        quantity="2",
        unit="pcs",
        dnp=True,
    )
    self_link = auth_client.post(
        f"/api/v1/bom-versions/{main_version['id']}/items",
        json={
            "child_bom_version_id": main_version["id"],
            "designators": "A9",
            "quantity": "1",
            "unit": "pcs",
        },
    )
    assert self_link.status_code == 422
    assert self_link.json()["code"] == "child_bom_cycle"

    main_released = release_version(auth_client, main_version["id"])
    assert main_released["state"] == "released"
    released_child_item = next(
        item for item in main_released["items"] if item["child_bom_version_id"]
    )
    assert released_child_item["child_snapshot"]["child_bom_code"] == "SUB"
    assert released_child_item["child_snapshot"]["child_bom_version_id"] == child_version["id"]
    assert released_child_item["child_snapshot"]["item_count"] == 2
    assert released_child_item["child_snapshot"]["state"] == "released"

    child_edit = auth_client.post(
        f"/api/v1/bom-versions/{child_version['id']}/items",
        json={
            "part_id": leaf["id"],
            "designators": "R9",
            "quantity": "1",
            "unit": "pcs",
        },
    )
    assert child_edit.status_code == 409
    assert child_edit.json()["code"] == "bom_version_locked"

    shortage = auth_client.get(
        f"/api/v1/bom-versions/{main_version['id']}/shortage",
        params={"planned_quantity": 3},
    )
    assert shortage.status_code == 200, shortage.text
    shortage_body = shortage.json()
    assert shortage_body["is_multi_level"] is True
    assert shortage_body["pending"] == []
    leaf_row = next(item for item in shortage_body["parts"] if item["part_id"] == leaf["id"])
    assert leaf_row["per_unit_quantity"] == "5"
    assert leaf_row["requirement"] == "15"
    assert leaf_row["physical_stock"] == "4"
    assert leaf_row["available_stock"] == "4"
    assert leaf_row["realtime_shortage"] == "11"
    assert leaf_row["projected_shortage"] == "11"
    assert {source["level"] for source in leaf_row["sources"]} == {1, 2}
    child_source = next(source for source in leaf_row["sources"] if source["level"] == 2)
    assert child_source["path"][0]["designators"] == "A1"
    assert child_source["path"][0]["child_bom_version_id"] == child_version["id"]
    assert child_source["path"][1]["bom_version_id"] == child_version["id"]
    assert child_source["path"][1]["bom_code"] == "SUB"
    assert child_source["per_unit_quantity"] == "4"
    assert "R1-R2" in leaf_row["designators"]
    assert len(shortage_body["excluded"]) == 2
    assert {item["reason"] for item in shortage_body["excluded"]} == {"dnp"}
    assert {item["designators"] for item in shortage_body["excluded"]} == {"R2", "C9"}

    converted = auth_client.post(
        f"/api/v1/bom-versions/{main_version['id']}/purchase-requests",
        json={"planned_quantity": 3, "basis": "realtime"},
    )
    assert converted.status_code == 201, converted.text
    request_id = converted.json()["created"][0]["purchase_request_id"]
    request_detail = auth_client.get(f"/api/v1/purchase-requests/{request_id}")
    assert request_detail.status_code == 200, request_detail.text
    source_ref = request_detail.json()["source_ref"]
    assert source_ref["multi_level"] is True
    assert len(source_ref["bom_items"]) == 2
    child_line = next(line for line in source_ref["bom_items"] if line["level"] == 2)
    assert child_line["bom_code"] == "SUB"
    assert child_line["bom_version"] == "1"
    assert child_line["path"][0]["designators"] == "A1"
    assert child_line["path"][1]["designators"] == "R1-R2"
    assert child_line["per_unit_quantity"] == "4"

    where_used = auth_client.get(
        f"/api/v1/parts/{leaf['id']}/where-used",
        params={"project_id": project["id"], "state": "released"},
    )
    assert where_used.status_code == 200, where_used.text
    where_body = where_used.json()
    assert where_body["total"] == 4
    entries = where_body["items"]
    indirect = next(entry for entry in entries if entry["level"] == 2)
    assert indirect["direct"] is False
    assert indirect["bom_version_id"] == main_version["id"]
    assert indirect["designators"] == "R1-R2"
    assert indirect["per_root_quantity"] == "4"
    assert indirect["path"][0]["bom_code"] == "MAIN"
    assert indirect["path"][1]["bom_version_id"] == child_version["id"]
    assert indirect["dnp"] is False
    dnp_entry = next(entry for entry in entries if entry["direct"] and entry["dnp"])
    assert dnp_entry["bom_version_id"] == main_version["id"]
    assert dnp_entry["designators"] == "R2"
    direct_only = auth_client.get(
        f"/api/v1/parts/{leaf['id']}/where-used",
        params={"include_subassemblies": "false"},
    )
    assert direct_only.status_code == 200, direct_only.text
    assert direct_only.json()["total"] == 3
    assert all(entry["level"] == 1 for entry in direct_only.json()["items"])
    by_bom_filter = auth_client.get(
        f"/api/v1/parts/{leaf['id']}/where-used",
        params={"bom_id": child_bom["id"]},
    )
    assert by_bom_filter.status_code == 200
    assert by_bom_filter.json()["total"] == 1
    assert by_bom_filter.json()["items"][0]["bom_code"] == "SUB"


def _read_csv(response) -> list[dict[str, str]]:
    import csv
    import io

    reader = csv.reader(io.StringIO(response.content.decode("utf-8-sig")))
    rows = list(reader)
    header = rows[0]
    return [dict(zip(header, row, strict=True)) for row in rows[1:]]


def test_altium_kicad_import_dnp_designator_ranges_and_bom_exports(
    auth_client: TestClient,
):
    from tests.test_bom_import import preview_bom

    category = create_category(auth_client, "IMP12", "Import v1.2")
    manufacturer = auth_client.post("/api/v1/manufacturers", json={"name": "Acme Semi"})
    assert manufacturer.status_code == 201, manufacturer.text
    part = create_part(
        auth_client,
        internal_code="IMP12-RES",
        name="Imported Resistor",
        category_id=category["id"],
        manufacturer_id=manufacturer.json()["id"],
        mpn="RES-1",
        package="0603",
        base_unit="pcs",
        quantity_scale=0,
    )
    _project, bom, version = create_bom_bundle(auth_client, "IMP12")
    version_id = version["id"]
    altium = (
        "Designator,Comment,Footprint,Quantity,Manufacturer 1,"
        "Manufacturer Part Number 1,DNP\n"
        "R1-R3,Resistor,0603,3,Acme Semi,RES-1,No\n"
        "C1,Capacitor,0603,1,Acme Semi,RES-1,Yes\n"
        "U1,Bad DNP,SOIC,1,,,maybe\n"
        "R3,Dup Range,0603,1,Acme Semi,RES-1,No\n"
    )
    preview = preview_bom(auth_client, altium, version_id=version_id)
    assert preview.status_code == 200, preview.text
    body = preview.json()
    mapping = body["field_mapping"]
    assert mapping["Designator"] == "designators"
    assert mapping["Comment"] == "name"
    assert mapping["Footprint"] == "package"
    assert mapping["Quantity"] == "quantity"
    assert mapping["Manufacturer 1"] == "manufacturer"
    assert mapping["Manufacturer Part Number 1"] == "mpn"
    assert mapping["DNP"] == "dnp"
    assert body["valid_rows"] == 2
    assert body["invalid_rows"] == 2
    rows = body["rows"]
    assert rows[0]["data"]["part_id"] == part["id"]
    assert rows[0]["data"]["designators"] == "R1-R3"
    assert rows[0]["data"]["dnp"] is False
    assert "no_part_match" not in rows[0]["warnings"]
    assert rows[1]["data"]["dnp"] is True
    assert "dnp_invalid" in rows[2]["errors"]
    assert "duplicate_bom_designator" in rows[3]["errors"]
    committed = auth_client.post(f"/api/v1/imports/{body['job_id']}/commit", json={})
    assert committed.status_code == 200, committed.text
    assert committed.json()["applied_rows"] == 2
    detail = auth_client.get(f"/api/v1/bom-versions/{version_id}").json()
    by_designators = {item["designators"]: item for item in detail["items"]}
    assert by_designators["R1-R3"]["designator_list"] == ["R1", "R2", "R3"]
    assert by_designators["R1-R3"]["dnp"] is False
    assert by_designators["C1"]["dnp"] is True

    kicad_bom = auth_client.post(
        f"/api/v1/projects/{detail['project_id']}/boms",
        json={"code": "KICAD", "name": "KiCad Board"},
    )
    assert kicad_bom.status_code == 201, kicad_bom.text
    kicad_version = _bom_version(auth_client, kicad_bom.json()["id"], "1")
    kicad_csv = (
        "Reference,Value,Footprint,Qty,DNP,MPN,Manufacturer\n"
        "C1-C2,Ceramic,0603,2,false,KICAD-1,KiCad Co\n"
        "R10,Resistor,0603,1,true,KICAD-2,KiCad Co\n"
    )
    kicad_preview = preview_bom(
        auth_client, kicad_csv, version_id=kicad_version["id"], filename="kicad.csv"
    )
    assert kicad_preview.status_code == 200, kicad_preview.text
    kicad_body = kicad_preview.json()
    kicad_mapping = kicad_body["field_mapping"]
    assert kicad_mapping["Reference"] == "designators"
    assert kicad_mapping["Value"] == "name"
    assert kicad_mapping["Footprint"] == "package"
    assert kicad_mapping["Qty"] == "quantity"
    assert kicad_mapping["DNP"] == "dnp"
    assert kicad_mapping["MPN"] == "mpn"
    assert kicad_mapping["Manufacturer"] == "manufacturer"
    assert kicad_body["valid_rows"] == 2
    kicad_commit = auth_client.post(f"/api/v1/imports/{kicad_body['job_id']}/commit", json={})
    assert kicad_commit.status_code == 200, kicad_commit.text
    kicad_detail = auth_client.get(f"/api/v1/bom-versions/{kicad_version['id']}").json()
    kicad_items = {item["designators"]: item for item in kicad_detail["items"]}
    assert kicad_items["C1-C2"]["designator_list"] == ["C1", "C2"]
    assert kicad_items["C1-C2"]["dnp"] is False
    assert kicad_items["R10"]["dnp"] is True

    fitted_bom = auth_client.post(
        f"/api/v1/projects/{detail['project_id']}/boms",
        json={"code": "FITTED", "name": "Fitted Board"},
    ).json()
    fitted_version = _bom_version(auth_client, fitted_bom["id"], "1")
    fitted_csv = "Reference,Qty,Fitted\nR1,1,No\nR2,1,Yes\n"
    fitted_preview = preview_bom(
        auth_client, fitted_csv, version_id=fitted_version["id"], filename="fitted.csv"
    )
    assert fitted_preview.status_code == 200, fitted_preview.text
    fitted_body = fitted_preview.json()
    assert fitted_body["field_mapping"]["Fitted"] == "fitted"
    assert fitted_body["valid_rows"] == 2
    assert fitted_body["rows"][0]["data"]["dnp"] is True
    assert fitted_body["rows"][1]["data"]["dnp"] is False

    bom_csv = auth_client.get("/api/v1/exports/bom", params={"bom_version_id": version_id})
    assert bom_csv.status_code == 200, bom_csv.text
    bom_rows = _read_csv(bom_csv)
    exported = {row["designators"]: row for row in bom_rows}
    assert exported["R1-R3"]["designator_list"] == "R1; R2; R3"
    assert exported["R1-R3"]["dnp"].lower() == "false"
    assert exported["C1"]["dnp"].lower() == "true"
    assert exported["R1-R3"]["is_subassembly"].lower() == "false"
    assert exported["R1-R3"]["child_bom_version_id"] == ""

    shortage_csv = auth_client.get(
        "/api/v1/exports/shortage",
        params={"bom_version_id": version_id, "planned_quantity": 1},
    )
    assert shortage_csv.status_code == 200, shortage_csv.text
    shortage_rows = _read_csv(shortage_csv)
    assert {row["row_type"] for row in shortage_rows} == {"part", "excluded"}
    excluded = next(row for row in shortage_rows if row["row_type"] == "excluded")
    assert excluded["designators"] == "C1"
    assert excluded["reason"] == "dnp"
    part_row = next(row for row in shortage_rows if row["row_type"] == "part")
    assert part_row["requirement"] == "3"
    assert part_row["sources_json"]

    where_used_csv = auth_client.get(
        "/api/v1/exports/where-used",
        params={"part_id": part["id"], "project_id": detail["project_id"]},
    )
    assert where_used_csv.status_code == 200, where_used_csv.text
    where_rows = _read_csv(where_used_csv)
    assert len(where_rows) == 2
    assert {row["direct"].lower() for row in where_rows} == {"true"}
    assert {row["dnp"].lower() for row in where_rows} == {"false", "true"}
    missing_part = auth_client.get("/api/v1/exports/where-used")
    assert missing_part.status_code == 422
    assert missing_part.json()["code"] == "export_filter_required"


def test_exploded_bom_export_contains_subassembly_levels(auth_client: TestClient):
    category = create_category(auth_client, "EXML", "Exploded BOM")
    leaf = create_part(
        auth_client,
        internal_code="EXML-LEAF",
        name="Exploded Leaf",
        category_id=category["id"],
        base_unit="pcs",
        quantity_scale=0,
    )
    project, _main_bom, main_version = create_bom_bundle(auth_client, "EXML")
    child_bom = auth_client.post(
        f"/api/v1/projects/{project['id']}/boms",
        json={"code": "CHILD", "name": "Child Board"},
    ).json()
    child_version = _bom_version(auth_client, child_bom["id"], "1")
    add_bom_item(
        auth_client,
        child_version["id"],
        part_id=leaf["id"],
        designators="R1-R2",
        quantity="2",
        unit="pcs",
    )
    release_version(auth_client, child_version["id"])
    add_bom_item(
        auth_client,
        main_version["id"],
        child_bom_version_id=child_version["id"],
        designators="A1",
        quantity="2",
        unit="pcs",
    )
    add_bom_item(
        auth_client,
        main_version["id"],
        part_id=leaf["id"],
        designators="R1",
        quantity="1",
        unit="pcs",
        dnp=True,
    )
    release_version(auth_client, main_version["id"])
    exported = auth_client.get(
        "/api/v1/exports/bom-hierarchy",
        params={"bom_version_id": main_version["id"]},
    )
    assert exported.status_code == 200, exported.text
    rows = _read_csv(exported)
    assert len(rows) == 3
    child_rows = [row for row in rows if row["source_bom_code"] == "CHILD"]
    assert len(child_rows) == 1
    child_row = child_rows[0]
    assert child_row["level"] == "2"
    assert child_row["designators"] == "R1-R2"
    assert child_row["root_bom_version_id"] == main_version["id"]
    assert child_row["path_bom_versions"] == "MAIN@A > CHILD@1"
    assert child_row["per_root_quantity"] == "4"
    assert child_row["item_type"] == "part"
    parent_row = next(
        row
        for row in rows
        if row["source_bom_code"] == "MAIN" and row["item_type"] == "subassembly"
    )
    assert parent_row["child_bom_version_id"] == child_version["id"]
    assert parent_row["child_bom_code"] == "CHILD"
    main_part_row = next(
        row for row in rows if row["source_bom_code"] == "MAIN" and row["item_type"] == "part"
    )
    assert main_part_row["dnp"].lower() == "true"
    assert main_part_row["per_root_quantity"] == "1"

    direct_bom = auth_client.get(
        "/api/v1/exports/bom", params={"bom_version_id": main_version["id"]}
    )
    assert direct_bom.status_code == 200
    direct_rows = _read_csv(direct_bom)
    child = next(row for row in direct_rows if row["designators"] == "A1")
    assert child["is_subassembly"].lower() == "true"
    assert child["child_bom_version_id"] == child_version["id"]
    assert child["child_snapshot_json"]
    assert '"child_bom_code": "CHILD"' in child["child_snapshot_json"]


def test_bom_engineering_ai_mcp_and_webhook_integration(auth_client: TestClient, db):
    from sqlalchemy import select

    from app.models import AuditLog, WebhookEvent
    from tests.test_ai import configure_ai
    from tests.test_api_tokens import create_token
    from tests.test_mcp import _enable, _initialize, _tool

    client = auth_client
    client.app.state.webhook_worker.stop()
    client.app.state.settings.webhook_allowed_hosts = "hooks.example.test"
    category = create_category(client, "INT12", "Integration v1.2")
    part = create_part(
        client,
        internal_code="INT12-P",
        name="Integration Part",
        category_id=category["id"],
        base_unit="pcs",
        quantity_scale=0,
    )
    project = client.post("/api/v1/projects", json={"code": "INT12", "name": "Integration Project"})
    assert project.status_code == 201, project.text
    bom = client.post(
        f"/api/v1/projects/{project.json()['id']}/boms",
        json={"code": "MAIN", "name": "Integration BOM"},
    )
    assert bom.status_code == 201, bom.text
    subscription = client.post(
        "/api/v1/webhooks/subscriptions",
        json={
            "name": "bom-engineering",
            "url": "https://hooks.example.test/hook",
            "event_types": [
                "bom.version.created",
                "bom.version.archived",
                "bom.items.changed",
                "bom.published",
            ],
            "secret": "engineering-secret-123",
        },
    )
    assert subscription.status_code == 201, subscription.text
    event_types = client.get("/api/v1/webhooks/events")
    assert event_types.status_code == 200
    names = {item["name"] for item in event_types.json()}
    assert {
        "bom.version.created",
        "bom.version.archived",
        "bom.items.changed",
        "bom.published",
    } <= names

    version_a = _bom_version(client, bom.json()["id"], "A")
    add_bom_item(
        client,
        version_a["id"],
        part_id=part["id"],
        designators="R1",
        quantity="2",
        unit="pcs",
    )
    release_version(client, version_a["id"])
    version_b = client.post(
        f"/api/v1/boms/{bom.json()['id']}/versions",
        json={"version": "B", "copy_from_version_id": version_a["id"]},
    )
    assert version_b.status_code == 201, version_b.text
    version_b_id = version_b.json()["id"]
    batch = client.post(
        f"/api/v1/bom-versions/{version_b_id}/items/batch",
        json={
            "updates": [{"item_id": version_b.json()["items"][0]["id"], "quantity": "3"}],
            "creates": [
                {
                    "part_id": part["id"],
                    "designators": "R2",
                    "quantity": "1",
                    "unit": "pcs",
                    "dnp": True,
                }
            ],
        },
    )
    assert batch.status_code == 200, batch.text
    archived = client.post(f"/api/v1/bom-versions/{version_a['id']}/archive")
    assert archived.status_code == 200, archived.text

    with db.session() as session:
        events = list(
            session.scalars(
                select(WebhookEvent).where(
                    WebhookEvent.event_type.in_(
                        [
                            "bom.version.created",
                            "bom.version.archived",
                            "bom.items.changed",
                            "bom.published",
                        ]
                    )
                )
            ).all()
        )
        event_names = {event.event_type for event in events}
        assert event_names == {
            "bom.version.created",
            "bom.version.archived",
            "bom.items.changed",
            "bom.published",
        }
        batch_event = next(event for event in events if event.event_type == "bom.items.changed")
        assert batch_event.payload_json["data"]["created"] == 1
        assert batch_event.payload_json["data"]["updated"] == 1
        assert batch_event.payload_json["data"]["deleted"] == 0
        assert "secret" not in str(batch_event.payload_json).lower()

    configure_ai(
        client,
        {
            "target": "bom_diff",
            "explanation": "比较 BOM 版本",
            "bom_diff": {
                "project": "INT12",
                "bom": "MAIN",
                "base_version": "A",
                "other_version": "B",
            },
        },
    )
    ai_response = client.post(
        "/api/v1/ai/search",
        json={"query": "比较 INT12 项目 MAIN BOM 的 A 和 B 版本", "confirm_send": True},
    )
    assert ai_response.status_code == 200, ai_response.text
    ai_body = ai_response.json()
    assert ai_body["target"] == "bom_diff"
    assert ai_body["results"]["resolved"]["summary"] == {
        "added": 1,
        "removed": 0,
        "changed": 1,
        "unchanged": 0,
    }
    assert {item["change_type"] for item in ai_body["results"]["items"]} == {
        "added",
        "changed",
    }

    _enable(client)
    token = create_token(
        client,
        scopes=["materials:read", "projects:read"],
        name="bom-engineering-mcp",
    )["token"]
    _initialize(client, token)
    diff = _tool(
        client,
        token,
        "compare_bom_versions",
        {"version_id": version_a["id"], "other_version_id": version_b_id},
    )
    assert diff["summary"]["changed"] == 1
    assert diff["summary"]["added"] == 1
    usage = _tool(
        client,
        token,
        "get_part_usage",
        {"part_id": part["id"], "include_subassemblies": False},
    )
    assert usage["where_used_total"] == 3
    assert len(usage["where_used"]) == 3
    assert usage["include_subassemblies"] is False
    assert usage["project_references"]
    bom_tool = _tool(client, token, "get_bom", {"bom_id": bom.json()["id"], "version": "B"})
    assert len(bom_tool["items"]) == 2
    assert {entry["dnp"] for entry in bom_tool["items"]} == {False, True}
    with db.session() as session:
        actions = {
            audit.action
            for audit in session.scalars(
                select(AuditLog).where(AuditLog.action == "mcp.tool_call")
            ).all()
        }
        assert "mcp.tool_call" in actions


def test_v12_token_scopes_for_exports_where_used_and_batch(auth_client: TestClient):
    from fastapi.testclient import TestClient

    category = create_category(auth_client, "SCOPE12", "Scope v1.2")
    part = create_part(
        auth_client,
        internal_code="SCOPE12-P",
        name="Scope Part",
        category_id=category["id"],
        base_unit="pcs",
        quantity_scale=0,
    )
    _project, _bom, version = create_bom_bundle(auth_client, "SCOPE12")
    add_bom_item(
        auth_client,
        version["id"],
        part_id=part["id"],
        designators="R1",
        quantity="1",
        unit="pcs",
    )
    anonymous = TestClient(auth_client.app)

    def token(name: str, scopes: list[str]) -> dict[str, str]:
        response = auth_client.post("/api/v1/api-tokens", json={"name": name, "scopes": scopes})
        assert response.status_code == 200, response.text
        return {"Authorization": f"Bearer {response.json()['token']}"}

    project_export = token("v12-project-export", ["data:export", "projects:read"])
    allowed = anonymous.get(
        "/api/v1/exports/bom-hierarchy",
        params={"bom_version_id": version["id"]},
        headers=project_export,
    )
    assert allowed.status_code == 200, allowed.text
    denied = anonymous.get(
        "/api/v1/exports/where-used",
        params={"part_id": part["id"]},
        headers=project_export,
    )
    assert denied.status_code == 403
    assert denied.json()["code"] == "insufficient_scope"

    material_export = token("v12-material-export", ["data:export", "materials:read"])
    allowed_usage = anonymous.get(
        "/api/v1/exports/where-used",
        params={"part_id": part["id"]},
        headers=material_export,
    )
    assert allowed_usage.status_code == 200, allowed_usage.text
    denied_bom = anonymous.get(
        "/api/v1/exports/bom-hierarchy",
        params={"bom_version_id": version["id"]},
        headers=material_export,
    )
    assert denied_bom.status_code == 403

    material_only = token("v12-material-only", ["materials:read"])
    assert (
        anonymous.get(f"/api/v1/parts/{part['id']}/where-used", headers=material_only).status_code
        == 200
    )
    project_only = token("v12-project-only", ["projects:read"])
    assert (
        anonymous.get(f"/api/v1/parts/{part['id']}/where-used", headers=project_only).status_code
        == 403
    )
    denied_batch = anonymous.post(
        f"/api/v1/bom-versions/{version['id']}/items/batch",
        headers=project_only,
        json={"creates": [{"designators": "R2", "quantity": "1", "unit": "pcs"}]},
    )
    assert denied_batch.status_code == 403
    project_write = token("v12-project-write", ["projects:write"])
    allowed_batch = anonymous.post(
        f"/api/v1/bom-versions/{version['id']}/items/batch",
        headers=project_write,
        json={"creates": [{"designators": "R2", "quantity": "1", "unit": "pcs"}]},
    )
    assert allowed_batch.status_code == 200, allowed_batch.text
    allowed_plan = anonymous.post(
        "/api/v1/shortage-plans/analyze",
        headers=project_only,
        json={"roots": [{"bom_version_id": version["id"], "planned_quantity": 1}]},
    )
    assert allowed_plan.status_code == 200, allowed_plan.text
    denied_plan = anonymous.post(
        "/api/v1/shortage-plans/analyze",
        headers=material_only,
        json={"roots": [{"bom_version_id": version["id"], "planned_quantity": 1}]},
    )
    assert denied_plan.status_code == 403
    import_token = token("v12-import-read", ["data:import"])
    templates = anonymous.get("/api/v1/import-templates", headers=import_token)
    assert templates.status_code == 200, templates.text
