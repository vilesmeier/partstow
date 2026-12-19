from __future__ import annotations

from fastapi.testclient import TestClient

from tests.test_auth_rbac import create_local_user, logged_in_client
from tests.test_material import (
    create_category,
    create_definition,
    create_manufacturer,
    create_part,
)


def create_project(client: TestClient, **payload) -> dict:
    body = {"code": "PRJ-1", "name": "Test Project", **payload}
    response = client.post("/api/v1/projects", json=body)
    assert response.status_code == 201, response.text
    return response.json()


def test_projects_links_owner_archive_permissions_and_audit(auth_client: TestClient, app):
    admin_id = auth_client.get("/api/v1/auth/me").json()["user"]["id"]
    editor = create_local_user(auth_client, "project-editor", "Editor")
    viewer = create_local_user(auth_client, "project-viewer", "Viewer")
    operator = create_local_user(auth_client, "project-operator", "Operator")

    options = auth_client.get("/api/v1/projects/owner-options")
    assert options.status_code == 200, options.text
    option_ids = {item["id"] for item in options.json()}
    assert {admin_id, editor["id"], viewer["id"], operator["id"]} <= option_ids
    assert all(set(item) == {"id", "username", "display_name"} for item in options.json())

    with logged_in_client(app, "project-viewer", "User-password-123") as viewer_client:
        assert viewer_client.get("/api/v1/projects").status_code == 200
        forbidden = viewer_client.post(
            "/api/v1/projects", json={"code": "DENY-1", "name": "Denied"}
        )
        assert forbidden.status_code == 403
        assert forbidden.json()["code"] == "permission_denied"
        assert viewer_client.get("/api/v1/projects/owner-options").status_code == 403

    with logged_in_client(app, "project-editor", "User-password-123") as editor_client:
        me = editor_client.get("/api/v1/auth/me").json()["user"]
        assert {"bom.write", "purchase.write"} <= set(me["permissions"])
        created = editor_client.post(
            "/api/v1/projects",
            json={
                "code": "prj-alpha",
                "name": "Alpha Board",
                "description": "Main controller",
                "owner_id": admin_id,
                "external_url": "https://docs.example.com/alpha",
                "code_url": "https://git.example.com/alpha",
                "eda_url": "https://eda.example.com/alpha",
            },
        )
        assert created.status_code == 201, created.text
        project = created.json()
        assert project["code"] == "PRJ-ALPHA"
        assert project["status"] == "active"
        assert project["owner_id"] == admin_id
        assert project["owner_username"] == "admin"
        assert project["external_url"] == "https://docs.example.com/alpha"
        assert project["code_url"] == "https://git.example.com/alpha"
        assert project["eda_url"] == "https://eda.example.com/alpha"
        assert project["bom_count"] == 0
        assert project["boms"] == []

        owner_options = editor_client.get("/api/v1/projects/owner-options")
        assert owner_options.status_code == 200
        assert {item["id"] for item in owner_options.json()} >= {
            admin_id,
            editor["id"],
            viewer["id"],
            operator["id"],
        }

    duplicate = auth_client.post(
        "/api/v1/projects", json={"code": "PRJ-ALPHA", "name": "Duplicate"}
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["code"] == "project_code_exists"
    invalid_url = auth_client.post(
        "/api/v1/projects",
        json={"code": "BAD-URL", "name": "Bad URL", "code_url": "javascript:alert(1)"},
    )
    assert invalid_url.status_code == 422
    assert invalid_url.json()["code"] == "invalid_url"
    missing_owner = auth_client.post(
        "/api/v1/projects",
        json={"code": "BAD-OWNER", "name": "Bad owner", "owner_id": "missing"},
    )
    assert missing_owner.status_code == 422

    project_id = project["id"]
    updated = auth_client.patch(
        f"/api/v1/projects/{project_id}",
        json={
            "name": "Alpha Board Rev B",
            "description": None,
            "external_url": None,
            "owner_id": editor["id"],
        },
    )
    assert updated.status_code == 200, updated.text
    updated_body = updated.json()
    assert updated_body["name"] == "Alpha Board Rev B"
    assert updated_body["description"] is None
    assert updated_body["external_url"] is None
    assert updated_body["owner_id"] == editor["id"]
    assert updated_body["owner_username"] == "project-editor"

    listed = auth_client.get(
        "/api/v1/projects",
        params={"q": "alpha", "status": "active", "owner_id": editor["id"]},
    )
    assert listed.status_code == 200
    assert [item["id"] for item in listed.json()["items"]] == [project_id]
    sorted_projects = auth_client.get("/api/v1/projects", params={"sort": "-code", "page_size": 10})
    assert sorted_projects.status_code == 200
    codes = [item["code"] for item in sorted_projects.json()["items"]]
    assert codes == sorted(codes, reverse=True)

    with logged_in_client(app, "project-operator", "User-password-123") as operator_client:
        assert operator_client.get(f"/api/v1/projects/{project_id}").status_code == 200
        denied = operator_client.patch(
            f"/api/v1/projects/{project_id}", json={"name": "Not allowed"}
        )
        assert denied.status_code == 403
        assert operator_client.get("/api/v1/projects/owner-options").status_code == 403

    archived = auth_client.post(f"/api/v1/projects/{project_id}/archive")
    assert archived.status_code == 200, archived.text
    assert archived.json()["status"] == "archived"
    assert auth_client.get(f"/api/v1/projects/{project_id}").json()["status"] == "archived"
    blocked_edit = auth_client.patch(
        f"/api/v1/projects/{project_id}", json={"name": "Archived edit"}
    )
    assert blocked_edit.status_code == 409
    assert blocked_edit.json()["code"] == "project_archived"
    blocked_create = auth_client.post(
        f"/api/v1/projects/{project_id}/boms",
        json={"code": "B1", "name": "Blocked"},
    )
    assert blocked_create.status_code == 409
    assert blocked_create.json()["code"] == "project_archived"
    already_archived = auth_client.post(f"/api/v1/projects/{project_id}/archive")
    assert already_archived.status_code == 409

    restored = auth_client.post(f"/api/v1/projects/{project_id}/unarchive")
    assert restored.status_code == 200
    assert restored.json()["status"] == "active"

    audits = auth_client.get(
        "/api/v1/audit-logs",
        params={"action": "project.create", "target_id": project_id, "page_size": 100},
    )
    assert audits.status_code == 200
    assert audits.json()["items"], audits.text
    actions = {
        item["action"]
        for item in auth_client.get(
            "/api/v1/audit-logs",
            params={"target_type": "project", "target_id": project_id, "page_size": 100},
        ).json()["items"]
    }
    assert {
        "project.create",
        "project.update",
        "project.archive",
        "project.unarchive",
    } <= actions


def test_bom_versions_items_release_snapshot_and_immutability(auth_client: TestClient):
    category = create_category(auth_client, "BOM", "BOM Parts")
    vds = create_definition(
        auth_client,
        category["id"],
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
    manufacturer = create_manufacturer(auth_client, "Acme Semi")
    part = create_part(
        auth_client,
        internal_code="BOM-MOS",
        name="Acme MOSFET",
        category_id=category["id"],
        manufacturer_id=manufacturer["id"],
        mpn="ACME-100",
        package="TO-220",
        base_unit="pcs",
        quantity_scale=0,
        parameters=[{"definition_id": vds["id"], "value": "650.2"}],
    )
    project = create_project(auth_client, code="PRJ-BOM", name="BOM Project")
    project_id = project["id"]

    bom_response = auth_client.post(
        f"/api/v1/projects/{project_id}/boms",
        json={"code": "main", "name": "Main Board"},
    )
    assert bom_response.status_code == 201, bom_response.text
    bom = bom_response.json()
    assert bom["code"] == "MAIN"
    assert bom["project_code"] == "PRJ-BOM"
    assert bom["versions"] == []
    bom_id = bom["id"]
    duplicate_bom = auth_client.post(
        f"/api/v1/projects/{project_id}/boms",
        json={"code": "MAIN", "name": "Duplicate"},
    )
    assert duplicate_bom.status_code == 409
    assert duplicate_bom.json()["code"] == "bom_code_exists"

    bom_detail = auth_client.get(f"/api/v1/boms/{bom_id}")
    assert bom_detail.status_code == 200
    assert bom_detail.json()["project_name"] == "BOM Project"
    boms_for_project = auth_client.get(f"/api/v1/projects/{project_id}/boms")
    assert boms_for_project.status_code == 200
    assert [item["id"] for item in boms_for_project.json()] == [bom_id]

    version_response = auth_client.post(f"/api/v1/boms/{bom_id}/versions", json={"version": "A"})
    assert version_response.status_code == 201, version_response.text
    version = version_response.json()
    assert version["state"] == "draft"
    assert version["version"] == "A"
    assert version["items"] == []
    version_id = version["id"]
    duplicate_version = auth_client.post(f"/api/v1/boms/{bom_id}/versions", json={"version": "A"})
    assert duplicate_version.status_code == 409
    assert duplicate_version.json()["code"] == "bom_version_exists"

    item_response = auth_client.post(
        f"/api/v1/bom-versions/{version_id}/items",
        json={
            "part_id": part["id"],
            "designators": "R1, R2",
            "quantity": "2.50",
            "unit": "pcs",
            "raw_manufacturer": "Acme Semi",
            "raw_mpn": "ACME-100",
            "raw_name": "From BOM",
            "raw_package": "TO-220",
            "sort_order": 0,
        },
    )
    assert item_response.status_code == 201, item_response.text
    item = item_response.json()
    assert item["quantity"] == "2.50"
    assert item["quantity_scale"] == 2
    assert item["unit"] == "pcs"
    assert item["part"]["internal_code"] == "BOM-MOS"
    assert item["part"]["manufacturer_name"] == "Acme Semi"
    assert item["snapshot"] is None
    assert item["raw_name"] == "From BOM"

    duplicate_designator = auth_client.post(
        f"/api/v1/bom-versions/{version_id}/items",
        json={"part_id": part["id"], "designators": "r2", "quantity": "1", "unit": "pcs"},
    )
    assert duplicate_designator.status_code == 422
    assert duplicate_designator.json()["code"] == "duplicate_bom_designator"
    duplicate_inline = auth_client.patch(
        f"/api/v1/bom-versions/{version_id}/items/{item['id']}",
        json={"designators": "R1,R1"},
    )
    assert duplicate_inline.status_code == 422
    assert duplicate_inline.json()["code"] == "duplicate_bom_designator"

    unmatched_response = auth_client.post(
        f"/api/v1/bom-versions/{version_id}/items",
        json={
            "designators": "C1",
            "quantity": "1",
            "raw_manufacturer": "Acme Semi",
            "raw_mpn": "ACME-100",
            "raw_name": "Unconfirmed capacitor",
            "sort_order": 1,
        },
    )
    assert unmatched_response.status_code == 201, unmatched_response.text
    unmatched = unmatched_response.json()
    assert unmatched["part"] is None
    assert unmatched["unit"] == "pcs"
    assert [candidate["id"] for candidate in unmatched["candidates"]] == [part["id"]]

    version_detail = auth_client.get(f"/api/v1/bom-versions/{version_id}")
    assert version_detail.status_code == 200, version_detail.text
    detail = version_detail.json()
    assert detail["project_code"] == "PRJ-BOM"
    assert detail["bom_code"] == "MAIN"
    assert len(detail["items"]) == 2
    assert detail["items"][1]["candidates"][0]["id"] == part["id"]

    matched = auth_client.patch(
        f"/api/v1/bom-versions/{version_id}/items/{unmatched['id']}",
        json={"part_id": part["id"], "quantity": "2.5"},
    )
    assert matched.status_code == 200, matched.text
    assert matched.json()["part"]["id"] == part["id"]
    assert matched.json()["quantity"] == "2.5"
    assert matched.json()["quantity_scale"] == 1
    assert matched.json()["designators"] == "C1"
    assert matched.json()["candidates"] == []

    empty_version = auth_client.post(f"/api/v1/boms/{bom_id}/versions", json={"version": "EMPTY"})
    assert empty_version.status_code == 201
    empty_release = auth_client.post(f"/api/v1/bom-versions/{empty_version.json()['id']}/release")
    assert empty_release.status_code == 422
    assert empty_release.json()["code"] == "bom_version_empty"

    released = auth_client.post(f"/api/v1/bom-versions/{version_id}/release")
    assert released.status_code == 200, released.text
    released_body = released.json()
    assert released_body["state"] == "released"
    assert released_body["released_at"] is not None
    assert released_body["released_by"] is not None
    assert released_body["released_by_username"] == "admin"
    snapshots = [item["snapshot"] for item in released_body["items"]]
    assert all(snapshot is not None for snapshot in snapshots)
    first_snapshot = snapshots[0]
    assert first_snapshot["part"]["internal_code"] == "BOM-MOS"
    assert first_snapshot["part"]["name"] == "Acme MOSFET"
    snapshot_parameters = {item["key"]: item for item in first_snapshot["parameters"]}
    assert snapshot_parameters["vds"]["value"] == "650.20"
    assert snapshot_parameters["vds"]["value_unit"] == "V"

    release_again = auth_client.post(f"/api/v1/bom-versions/{version_id}/release")
    assert release_again.status_code == 409
    assert release_again.json()["code"] == "bom_version_not_draft"
    blocked_add = auth_client.post(
        f"/api/v1/bom-versions/{version_id}/items",
        json={"designators": "X1", "quantity": "1", "unit": "pcs"},
    )
    assert blocked_add.status_code == 409
    assert blocked_add.json()["code"] == "bom_version_locked"
    blocked_update = auth_client.patch(
        f"/api/v1/bom-versions/{version_id}/items/{item['id']}",
        json={"quantity": "1"},
    )
    assert blocked_update.status_code == 409
    assert blocked_update.json()["code"] == "bom_version_locked"
    blocked_delete = auth_client.delete(f"/api/v1/bom-versions/{version_id}/items/{item['id']}")
    assert blocked_delete.status_code == 409
    assert blocked_delete.json()["code"] == "bom_version_locked"

    copied = auth_client.post(
        f"/api/v1/boms/{bom_id}/versions",
        json={"version": "B", "copy_from_version_id": version_id},
    )
    assert copied.status_code == 201, copied.text
    copied_body = copied.json()
    assert copied_body["state"] == "draft"
    assert len(copied_body["items"]) == 2
    # Copying preserves the historical source snapshots; they are immutable
    # evidence and are not regenerated for the new draft.
    assert all(item["snapshot"] is not None for item in copied_body["items"])
    assert {item["snapshot"]["captured_at"] for item in copied_body["items"]} == {
        item["snapshot"]["captured_at"] for item in released_body["items"]
    }
    copied_item = copied_body["items"][0]
    assert copied_item["designators"] == "R1, R2"
    assert copied_item["part"]["id"] == part["id"]

    revision = part["revision"]
    part_updated = auth_client.patch(
        f"/api/v1/parts/{part['id']}",
        json={
            "revision": revision,
            "name": "Acme MOSFET v2",
            "parameters": [{"definition_id": vds["id"], "value": "700"}],
        },
    )
    assert part_updated.status_code == 200, part_updated.text
    after_part_change = auth_client.get(f"/api/v1/bom-versions/{version_id}").json()
    after_snapshot = after_part_change["items"][0]["snapshot"]
    assert after_snapshot["part"]["name"] == "Acme MOSFET"
    after_parameters = {item["key"]: item for item in after_snapshot["parameters"]}
    assert after_parameters["vds"]["value"] == "650.20"
    assert after_part_change["items"][0]["part"]["name"] == "Acme MOSFET v2"

    copied_item_update = auth_client.patch(
        f"/api/v1/bom-versions/{copied_body['id']}/items/{copied_item['id']}",
        json={"quantity_scale": 3},
    )
    assert copied_item_update.status_code == 200, copied_item_update.text
    assert copied_item_update.json()["quantity"] == "2.500"
    deleted = auth_client.delete(
        f"/api/v1/bom-versions/{copied_body['id']}/items/{copied_item['id']}"
    )
    assert deleted.status_code == 204
    remaining = auth_client.get(f"/api/v1/bom-versions/{copied_body['id']}").json()
    assert len(remaining["items"]) == 1

    archived = auth_client.post(f"/api/v1/bom-versions/{version_id}/archive")
    assert archived.status_code == 200, archived.text
    assert archived.json()["state"] == "archived"
    assert archived.json()["archived_at"] is not None
    blocked_after_archive = auth_client.post(f"/api/v1/bom-versions/{version_id}/release")
    assert blocked_after_archive.status_code == 409


def test_bom_write_permissions_and_project_archive_lock(auth_client: TestClient, app):
    editor = create_local_user(auth_client, "bom-editor", "Editor")
    viewer = create_local_user(auth_client, "bom-viewer", "Viewer")
    operator = create_local_user(auth_client, "bom-operator", "Operator")

    project = create_project(auth_client, code="PRJ-PERM", name="Permission Project")
    project_id = project["id"]
    bom = auth_client.post(
        f"/api/v1/projects/{project_id}/boms",
        json={"code": "PERM", "name": "Permission BOM"},
    ).json()
    version = auth_client.post(f"/api/v1/boms/{bom['id']}/versions", json={"version": "A"}).json()
    version_id = version["id"]

    with logged_in_client(app, viewer["username"], "User-password-123") as viewer_client:
        assert viewer_client.get(f"/api/v1/bom-versions/{version_id}").status_code == 200
        assert (
            viewer_client.post(
                f"/api/v1/bom-versions/{version_id}/items",
                json={"quantity": "1", "unit": "pcs"},
            ).status_code
            == 403
        )
        assert viewer_client.post(f"/api/v1/bom-versions/{version_id}/release").status_code == 403

    with logged_in_client(app, operator["username"], "User-password-123") as operator_client:
        assert operator_client.get(f"/api/v1/projects/{project_id}").status_code == 200
        assert (
            operator_client.post(
                f"/api/v1/boms/{bom['id']}/versions", json={"version": "B"}
            ).status_code
            == 403
        )
        assert (
            operator_client.patch(f"/api/v1/projects/{project_id}", json={"name": "X"}).status_code
            == 403
        )

    with logged_in_client(app, editor["username"], "User-password-123") as editor_client:
        created = editor_client.post(
            f"/api/v1/bom-versions/{version_id}/items",
            json={
                "designators": "R1",
                "quantity": "1",
                "unit": "pcs",
                "raw_mpn": "PERM-1",
            },
        )
        assert created.status_code == 201, created.text
        released = editor_client.post(f"/api/v1/bom-versions/{version_id}/release")
        assert released.status_code == 200, released.text

    archived_project = auth_client.post(f"/api/v1/projects/{project_id}/archive")
    assert archived_project.status_code == 200
    assert (
        auth_client.post(
            f"/api/v1/boms/{bom['id']}/versions", json={"version": "BLOCKED"}
        ).status_code
        == 409
    )
    assert (
        auth_client.patch(f"/api/v1/boms/{bom['id']}", json={"name": "Blocked"}).status_code == 409
    )
    assert auth_client.post(f"/api/v1/bom-versions/{version_id}/archive").status_code == 409
