from __future__ import annotations

import json
import time

import httpx
from fastapi.testclient import TestClient

from app.core.db import Database
from app.models import AiExtractionCandidate, AiJob
from app.modules.ai.datasheet import extract_pdf_text
from tests.test_material import (
    create_category,
    create_definition,
    create_location,
    create_manufacturer,
    create_part,
)


def _ai_http_handler(content: object):
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/chat/completions"):
            if callable(content):
                body = request.read().decode()
                payload = json.loads(body)
                value = content(payload.get("messages", []))
            else:
                value = content
            text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
            return httpx.Response(
                200,
                json={
                    "model": "test-model",
                    "choices": [{"message": {"content": text}, "finish_reason": "stop"}],
                    "usage": {"prompt_tokens": 11, "completion_tokens": 7, "total_tokens": 18},
                },
            )
        return httpx.Response(404)

    return handler


def configure_ai(client: TestClient, content: object) -> None:
    app = client.app
    settings = app.state.settings
    settings.ai_api_base = "https://ai.example.test/v1"
    settings.ai_model = "test-model"
    settings.ai_enabled = True
    settings.ai_api_key = "test-ai-key"
    settings.ai_max_retries = 0
    app.state.ai_service.transport = httpx.MockTransport(_ai_http_handler(content))
    app.state.ai_worker.start()


def wait_job(client: TestClient, job_id: str, timeout: float = 8.0) -> dict:
    deadline = time.monotonic() + timeout
    last = None
    while time.monotonic() < deadline:
        response = client.get(f"/api/v1/ai/jobs/{job_id}")
        assert response.status_code == 200, response.text
        last = response.json()
        if last["status"] in {"completed", "failed"}:
            return last
        time.sleep(0.05)
    raise AssertionError(f"AI job did not finish: {last}")


def _category_with_definitions(client: TestClient, code: str):
    category = create_category(client, code, f"AI {code}")
    vds = create_definition(
        client,
        category["id"],
        key="vds",
        label="Vds",
        data_type="number",
        unit_family="voltage",
        base_unit="V",
        scale=2,
    )
    rds = create_definition(
        client,
        category["id"],
        key="rds_on",
        label="Rds(on)",
        data_type="number",
        unit_family="resistance",
        base_unit="ohm",
        scale=3,
    )
    return category, vds, rds


def _pdf(text: str) -> bytes:
    escaped = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    stream = f"BT /F1 12 Tf 72 720 Td ({escaped}) Tj ET".encode()
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream",
    ]
    data = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for number, obj in enumerate(objects, start=1):
        offsets.append(len(data))
        data += f"{number} 0 obj\n".encode() + obj + b"\nendobj\n"
    xref_offset = len(data)
    data += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    for offset in offsets[1:]:
        data += f"{offset:010d} 00000 n \n".encode()
    data += (
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_offset}\n%%EOF\n"
    ).encode()
    return bytes(data)


def test_ai_provider_config_connection_test_and_global_disable(
    auth_client: TestClient, db: Database
):
    client = auth_client
    initial = client.get("/api/v1/ai/config")
    assert initial.status_code == 200, initial.text
    assert initial.json()["configured"] is False
    assert initial.json()["enabled"] is False

    configure_ai(client, "OK")
    configured = client.get("/api/v1/ai/config")
    assert configured.status_code == 200
    body = configured.json()
    assert body["configured"] is True
    assert body["enabled"] is True
    assert body["available"] is True
    assert "test-ai-key" not in json.dumps(body)
    public_info = client.get("/api/v1/ai/info")
    assert public_info.status_code == 200
    assert public_info.json()["data_policy"]
    assert "api_base" not in public_info.json()
    assert "test-ai-key" not in public_info.text

    updated = client.patch(
        "/api/v1/ai/config",
        json={
            "enabled": True,
            "task_models": {"search": "search-model"},
            "data_policy": "Only confirmed text is processed by the test provider.",
        },
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["task_models"]["search"] == "search-model"
    assert updated.json()["data_policy"].startswith("Only confirmed")
    bad_task = client.patch("/api/v1/ai/config", json={"task_models": {"bogus": "x"}})
    assert bad_task.status_code == 422
    assert bad_task.json()["code"] == "invalid_ai_task"

    tested = client.post("/api/v1/ai/config/test")
    assert tested.status_code == 200, tested.text
    result = tested.json()
    assert result["ok"] is True
    assert result["job_id"]
    with db.session() as session:
        job = session.get(AiJob, result["job_id"])
        assert job is not None
        assert job.kind == "connection_test"
        assert job.status == "completed"
        assert job.usage_json["total_tokens"] == 18

    disabled = client.patch("/api/v1/ai/config", json={"enabled": False})
    assert disabled.status_code == 200
    assert disabled.json()["enabled"] is False
    rejected = client.post(
        "/api/v1/ai/datasheets/parse",
        json={
            "part_id": "missing",
            "attachment_id": "missing",
            "confirm_send": True,
        },
    )
    assert rejected.status_code == 409
    assert rejected.json()["code"] == "ai_disabled"


def test_ai_part_candidate_preview_duplicate_warning_and_apply_with_provenance(
    auth_client: TestClient, db: Database
):
    client = auth_client
    category, _vds, _rds = _category_with_definitions(client, "AIPART")
    manufacturer = create_manufacturer(client, "Yageo")
    existing = create_part(
        client,
        name="Existing resistor",
        mpn="RC0603FR-0710KL",
        category_id=category["id"],
        manufacturer_id=manufacturer["id"],
        base_unit="pcs",
    )
    output = {
        "category_id": category["id"],
        "name": "AI Resistor 10K",
        "mpn": "RC0603FR-0710KL",
        "manufacturer_name": "Yageo",
        "package": "0603",
        "description": "AI-generated preview",
        "base_unit": "pcs",
        "tags": ["resistor"],
        "parameters": [
            {"key": "vds", "value": "1200", "unit": "V", "confidence": 0.9, "evidence": "vendor"}
        ],
        "warnings": [],
    }
    configure_ai(client, output)
    created = client.post(
        "/api/v1/ai/part-candidates",
        json={
            "mpn": "RC0603FR-0710KL",
            "description": "10K 0603 resistor",
            "category_id": category["id"],
            "confirm_send": True,
        },
    )
    assert created.status_code == 202, created.text
    job = wait_job(client, created.json()["id"])
    assert job["status"] == "completed", job
    result = job["result"]
    assert result["mode"] == "create"
    assert result["category_id"] == category["id"]
    assert result["manufacturer_id"] == manufacturer["id"]
    assert result["duplicates"], result
    assert any(item["id"] == existing["id"] for item in result["duplicates"])
    assert "duplicate_candidates_found" in result["warnings"]
    assert result["missing_fields"] == []
    vds_entry = next(item for item in result["parameters"] if item["key"] == "vds")
    assert vds_entry["matched"] is True
    assert vds_entry["value"] == "1200"
    assert vds_entry["unit"] == "V"
    field_map = {item["field"]: item for item in result["fields"]}
    assert field_map["mpn"]["candidate_value"] == "RC0603FR-0710KL"
    assert field_map["name"]["status"] == "new"

    apply_payload = {
        "name": "AI Resistor 10K",
        "mpn": "RC0603FR-0710KL",
        "category_id": category["id"],
        "manufacturer_id": manufacturer["id"],
        "package": "0603",
        "description": "AI-generated preview",
        "base_unit": "pcs",
        "tags": ["resistor"],
        "parameters": [
            {
                "definition_id": vds_entry["definition_id"],
                "value": vds_entry["value"],
                "unit": vds_entry["unit"],
            }
        ],
        "ai_source": {
            "job_id": job["id"],
            "applied_fields": ["name", "mpn", "manufacturer", "package", "description"],
        },
    }
    applied = client.post("/api/v1/parts", json=apply_payload)
    assert applied.status_code == 201, applied.text
    part = applied.json()
    assert any(
        source["provider"] == "ai" and source["external_id"] == job["id"]
        for source in part["external_sources"]
    )
    assert {item["key"]: item["value"] for item in part["parameters"]}["vds"] == "1200.00"

    forged = client.post(
        "/api/v1/parts",
        json={**apply_payload, "ai_source": {"job_id": "not-a-job", "applied_fields": []}},
    )
    assert forged.status_code == 422
    assert forged.json()["code"] == "ai_job_not_available"


def test_datasheet_parse_normalizes_units_and_requires_human_apply(
    auth_client: TestClient, db: Database
):
    client = auth_client
    category, vds, rds = _category_with_definitions(client, "AIDOC")
    part = create_part(
        client,
        name="Datasheet MOSFET",
        mpn="DOC-1200",
        category_id=category["id"],
        base_unit="pcs",
    )
    pdf = _pdf("VDS 1200 V RDS(on) 50 mOhm at Tj=25C")
    upload = client.post(
        f"/api/v1/parts/{part['id']}/attachments",
        data={"title": "Datasheet", "doc_type": "datasheet"},
        files={"file": ("datasheet.pdf", pdf, "application/pdf")},
    )
    assert upload.status_code == 201, upload.text
    attachment_id = upload.json()["id"]

    output = {
        "device_variants": ["DOC-1200"],
        "parameters": [
            {
                "key": "vds",
                "label": "Vds",
                "value": "1200",
                "unit": "V",
                "conditions": "Tj=25C",
                "qualification": "absolute_maximum",
                "page": 1,
                "evidence": "VDS 1200 V",
                "device_variant": "DOC-1200",
                "confidence": 0.95,
            },
            {
                "key": "rds_on",
                "label": "Rds(on)",
                "min": "40",
                "typ": "50",
                "max": "60",
                "unit": "mOhm",
                "conditions": "Tj=25C",
                "qualification": "electrical",
                "page": 1,
                "evidence": "RDS(on) 50 mOhm at Tj=25C",
                "device_variant": "DOC-1200",
                "confidence": 0.8,
            },
        ],
        "warnings": [],
    }
    configure_ai(client, output)
    created = client.post(
        "/api/v1/ai/datasheets/parse",
        json={
            "part_id": part["id"],
            "attachment_id": attachment_id,
            "confirm_send": True,
        },
    )
    assert created.status_code == 202, created.text
    job = wait_job(client, created.json()["id"])
    assert job["status"] == "completed", job
    assert job["result"]["candidate_count"] == 2
    listed = client.get("/api/v1/ai/extractions", params={"job_id": job["id"], "page_size": 50})
    assert listed.status_code == 200, listed.text
    candidates = listed.json()["items"]
    by_key = {candidate["parameter_key"]: candidate for candidate in candidates}
    assert by_key["vds"]["page"] == 1
    assert by_key["vds"]["evidence"] == "VDS 1200 V"
    assert by_key["vds"]["conditions"] == "Tj=25C"
    assert by_key["vds"]["parameter_definition_id"] == vds["id"]
    rds_candidate = by_key["rds_on"]
    assert rds_candidate["parameter_definition_id"] == rds["id"]
    assert rds_candidate["value_kind"] == "typ"
    assert rds_candidate["normalized_value"] == "0.05"
    assert rds_candidate["normalized_unit"] == "ohm"
    assert rds_candidate["qualification"] == "electrical"
    assert rds_candidate["min_value"] == "40"
    assert rds_candidate["typ_value"] == "50"
    assert rds_candidate["max_value"] == "60"
    assert rds_candidate["variant_conflict"] is False

    unapproved = client.post(
        "/api/v1/ai/extractions/apply",
        json={
            "part_id": part["id"],
            "candidate_ids": [candidate["id"] for candidate in candidates],
            "revision": part["revision"],
        },
    )
    assert unapproved.status_code == 409, unapproved.text
    assert unapproved.json()["code"] == "candidate_not_approved"

    for candidate in candidates:
        approved = client.patch(
            f"/api/v1/ai/extractions/{candidate['id']}",
            json={"status": "approved"},
        )
        assert approved.status_code == 200, approved.text
    applied = client.post(
        "/api/v1/ai/extractions/apply",
        json={
            "part_id": part["id"],
            "candidate_ids": [candidate["id"] for candidate in candidates],
            "revision": part["revision"],
        },
    )
    assert applied.status_code == 200, applied.text
    updated = applied.json()
    params = {item["key"]: item for item in updated["parameters"]}
    assert params["vds"]["value"] == "1200.00"
    assert params["rds_on"]["value"] == "0.050"
    assert params["rds_on"]["value_unit"] == "ohm"
    assert any(source["provider"] == "ai" for source in updated["external_sources"])
    after = client.get("/api/v1/ai/extractions", params={"part_id": part["id"], "page_size": 50})
    assert {item["status"] for item in after.json()["items"]} == {"applied"}

    # Re-applying the same candidates is rejected rather than duplicating writes.
    again = client.post(
        "/api/v1/ai/extractions/apply",
        json={
            "part_id": part["id"],
            "candidate_ids": [candidates[0]["id"]],
            "revision": updated["revision"],
        },
    )
    assert again.status_code == 409
    assert again.json()["code"] == "candidate_not_approved"


def test_datasheet_variant_conflict_and_missing_evidence_cannot_be_approved(
    auth_client: TestClient,
):
    client = auth_client
    category, _vds, _rds = _category_with_definitions(client, "AIVAR")
    part = create_part(
        client,
        name="Variant Device",
        mpn="VAR-1",
        category_id=category["id"],
        base_unit="pcs",
    )
    upload = client.post(
        f"/api/v1/parts/{part['id']}/attachments",
        data={"title": "Datasheet"},
        files={"file": ("variant.pdf", _pdf("VAR-1 1200 V; VAR-2 650 V"), "application/pdf")},
    )
    assert upload.status_code == 201
    configure_ai(
        client,
        {
            "device_variants": ["VAR-1", "VAR-2"],
            "parameters": [
                {
                    "key": "vds",
                    "label": "Vds",
                    "value": "1200",
                    "unit": "V",
                    "page": 1,
                    "evidence": "VAR-1 1200 V",
                    "device_variant": "VAR-1",
                    "qualification": "absolute_maximum",
                }
            ],
            "warnings": [],
        },
    )
    created = client.post(
        "/api/v1/ai/datasheets/parse",
        json={
            "part_id": part["id"],
            "attachment_id": upload.json()["id"],
            "confirm_send": True,
        },
    )
    assert created.status_code == 202
    job = wait_job(client, created.json()["id"])
    assert job["status"] == "completed", job
    assert job["result"]["variant_conflict"] is True
    candidates = client.get("/api/v1/ai/extractions", params={"job_id": job["id"]}).json()["items"]
    candidate = candidates[0]
    assert candidate["variant_conflict"] is True
    blocked = client.patch(
        f"/api/v1/ai/extractions/{candidate['id']}",
        json={"status": "approved"},
    )
    assert blocked.status_code == 422
    assert blocked.json()["code"] == "candidate_variant_conflict"
    confirmed = client.patch(
        f"/api/v1/ai/extractions/{candidate['id']}",
        json={"status": "approved", "variant_confirmed": True},
    )
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["variant_conflict"] is False


def test_natural_language_search_runs_real_parameter_filter_and_rejects_extra_sql(
    auth_client: TestClient,
):
    client = auth_client
    category, vds, rds = _category_with_definitions(client, "AINL")

    def make(name: str, vds_value: str, rds_value: str) -> dict:
        return create_part(
            client,
            name=name,
            mpn=name,
            category_id=category["id"],
            base_unit="pcs",
            parameters=[
                {"definition_id": vds["id"], "value": vds_value, "unit": "V"},
                {"definition_id": rds["id"], "value": rds_value, "unit": "ohm"},
            ],
        )

    match = make("NL-MATCH", "1200", "0.05")
    make("NL-LOW-V", "650", "0.02")
    make("NL-HIGH-RDS", "1200", "0.08")
    query = {
        "target": "parts",
        "explanation": "1200 V 且导通电阻不超过 50 mΩ",
        "parts": {
            "parameters": [
                {"key": "vds", "min": "1200", "max": "1200", "unit": "V"},
                {"key": "rds_on", "max": "50", "unit": "mΩ"},
            ]
        },
    }
    configure_ai(client, query)
    response = client.post(
        "/api/v1/ai/search",
        json={"query": "1200V、50mΩ 以内的 MOSFET", "confirm_send": True},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["target"] == "parts"
    assert body["results"]["total"] == 1
    assert body["results"]["items"][0]["id"] == match["id"]
    assert body["results"]["resolved"]["parameters"][1]["unit"] == "ohm"
    assert body["conditions"]["target"] == "parts"

    # AI output with an extra unapproved field is rejected by the schema.
    configure_ai(
        client,
        {
            "target": "parts",
            "explanation": "bad",
            "parts": {"q": "x"},
            "sql": "DROP TABLE parts",
        },
    )
    rejected = client.post(
        "/api/v1/ai/search",
        json={"query": "x", "confirm_send": True},
    )
    assert rejected.status_code == 422
    assert rejected.json()["code"] == "ai_schema_invalid"
    # The table and real records are intact; no SQL was executed.
    still_there = client.get("/api/v1/parts", params={"q": "NL-MATCH"})
    assert still_there.status_code == 200
    assert still_there.json()["total"] == 1


def test_deterministic_comparison_and_ai_summary(auth_client: TestClient, db: Database):
    client = auth_client
    category, vds, rds = _category_with_definitions(client, "AICMP")

    def make(name: str, vds_value: str, rds_value: str) -> dict:
        return create_part(
            client,
            name=name,
            mpn=name,
            category_id=category["id"],
            base_unit="pcs",
            package="TO-247",
            parameters=[
                {"definition_id": vds["id"], "value": vds_value, "unit": "V"},
                {"definition_id": rds["id"], "value": rds_value, "unit": "ohm"},
            ],
        )

    first = make("CMP-A", "1200", "0.05")
    second = make("CMP-B", "650", "0.02")
    location = create_location(client, "CMP-LOC", "CMP Location")
    received = client.post(
        "/api/v1/inventory/receive",
        json={
            "part_id": first["id"],
            "location_id": location["id"],
            "lot_code": "CMP-LOT",
            "quantity": "3",
        },
    )
    assert received.status_code == 200, received.text
    compared = client.post(
        "/api/v1/compare/parts",
        json={
            "part_ids": [first["id"], second["id"]],
            "criteria": [{"key": "vds", "min": "1000", "unit": "V"}],
            "package": "TO-247",
        },
    )
    assert compared.status_code == 200, compared.text
    data = compared.json()
    rows = {row["key"]: row for row in data["parameters"]}
    assert rows["vds"]["comparable"] is True
    assert rows["vds"]["values"][first["id"]]["value"] == "1200.00"
    assert rows["vds"]["values"][first["id"]]["criteria_met"] is True
    assert rows["vds"]["values"][second["id"]]["criteria_met"] is False
    parts = {part["id"]: part for part in data["parts"]}
    assert parts[first["id"]]["available_stock"] == "3"
    assert parts[first["id"]]["meets_all_criteria"] is True
    assert parts[second["id"]]["meets_all_criteria"] is False

    # Different approved test conditions make a numeric row non-comparable.
    with db.session() as session:
        job = AiJob(
            kind="datasheet_parse",
            status="completed",
            task="extraction",
            actor_id=None,
        )
        session.add(job)
        session.flush()
        for part_id, conditions in ((first["id"], "Tj=25C"), (second["id"], "Tj=150C")):
            session.add(
                AiExtractionCandidate(
                    job_id=job.id,
                    part_id=part_id,
                    parameter_key="vds",
                    parameter_label="Vds",
                    parameter_definition_id=vds["id"],
                    normalized_value="1200",
                    normalized_unit="V",
                    value_kind="single",
                    conditions=conditions,
                    qualification="absolute_maximum",
                    page=1,
                    evidence="test",
                    status="approved",
                    variant_conflict=False,
                )
            )
        session.commit()
    compared_conditions = client.post(
        "/api/v1/compare/parts",
        json={"part_ids": [first["id"], second["id"]]},
    )
    assert compared_conditions.status_code == 200
    condition_row = next(
        row for row in compared_conditions.json()["parameters"] if row["key"] == "vds"
    )
    assert condition_row["comparable"] is False
    assert condition_row["reason"] == "test_condition_mismatch"

    configure_ai(
        client,
        {
            "summary": "CMP-A has higher voltage but lower stock than CMP-B.",
            "key_differences": ["1200 V vs 650 V", "0.05 ohm vs 0.02 ohm"],
            "caveats": ["Inventory values are point-in-time."],
            "missing_information": ["Test conditions for the 1200 V value differ."],
        },
    )
    summary = client.post(
        "/api/v1/ai/compare-summary",
        json={"part_ids": [first["id"], second["id"]], "confirm_send": True},
    )
    assert summary.status_code == 200, summary.text
    result = summary.json()
    assert "higher voltage" in result["summary"]
    assert result["key_differences"]
    assert result["job_id"]
    with db.session() as session:
        job = session.get(AiJob, result["job_id"])
        assert job is not None and job.kind == "compare_summary"
        assert job.status == "completed"


def test_pdf_text_extraction_rejects_non_text_and_detects_text(tmp_path):
    from app.core.config import Settings

    settings = Settings(
        _env_file=None,
        secret_key="x" * 40,
        data_dir=tmp_path,
        database_url=f"sqlite:///{tmp_path / 'pdf.db'}",
        base_url="http://testserver",
    )
    good = tmp_path / "good.pdf"
    good.write_bytes(_pdf("VDS 1200 V at Tj=25C"))
    extracted = extract_pdf_text(good, settings)
    assert extracted.page_count == 1
    assert "VDS 1200 V at Tj=25C" in extracted.text()
    blank = tmp_path / "blank.pdf"
    blank.write_bytes(_pdf("   "))
    import pytest

    from app.core.errors import DomainValidationError

    with pytest.raises(DomainValidationError) as error:
        extract_pdf_text(blank, settings)
    assert error.value.code == "pdf_no_text_layer"
    not_pdf = tmp_path / "not.pdf"
    not_pdf.write_bytes(b"not a pdf")
    with pytest.raises(DomainValidationError) as error:
        extract_pdf_text(not_pdf, settings)
    assert error.value.code == "unsupported_attachment_type"


def test_natural_language_search_covers_project_shortage_purchase_and_usage_targets(
    auth_client: TestClient,
):
    client = auth_client
    category = create_category(client, "NLALL", "NL All")
    part = create_part(
        client,
        name="Natural Language Part",
        mpn="NLPART",
        category_id=category["id"],
        base_unit="pcs",
    )
    project = client.post("/api/v1/projects", json={"code": "NLPROJ", "name": "NL Project"})
    assert project.status_code == 201, project.text
    bom = client.post(
        f"/api/v1/projects/{project.json()['id']}/boms",
        json={"code": "MAIN", "name": "NL BOM"},
    )
    assert bom.status_code == 201, bom.text
    version = client.post(f"/api/v1/boms/{bom.json()['id']}/versions", json={"version": "A"})
    assert version.status_code == 201, version.text
    item = client.post(
        f"/api/v1/bom-versions/{version.json()['id']}/items",
        json={"part_id": part["id"], "quantity": "1", "unit": "pcs"},
    )
    assert item.status_code == 201, item.text
    released = client.post(f"/api/v1/bom-versions/{version.json()['id']}/release")
    assert released.status_code == 200, released.text
    supplier = client.post("/api/v1/suppliers", json={"name": "NL Supplier"})
    assert supplier.status_code == 201, supplier.text
    order = client.post(
        "/api/v1/purchase-orders",
        json={
            "supplier_id": supplier.json()["id"],
            "order_no": "NL-PO-1",
            "items": [{"part_id": part["id"], "quantity": "1"}],
        },
    )
    assert order.status_code == 201, order.text
    confirmed = client.post(f"/api/v1/purchase-orders/{order.json()['id']}/confirm", json={})
    assert confirmed.status_code == 200, confirmed.text

    configure_ai(
        client,
        {
            "target": "shortage",
            "explanation": "分析项目缺料",
            "shortage": {"project": "NLPROJ", "planned_quantity": 2},
        },
    )
    shortage = client.post(
        "/api/v1/ai/search",
        json={"query": "NLPROJ 按 2 套算缺料", "confirm_send": True},
    )
    assert shortage.status_code == 200, shortage.text
    shortage_body = shortage.json()
    assert shortage_body["target"] == "shortage"
    assert shortage_body["results"]["total"] >= 1
    assert shortage_body["results"]["resolved"]["project"]["code"] == "NLPROJ"
    assert shortage_body["results"]["items"][0]["part_id"] == part["id"]

    configure_ai(
        client,
        {
            "target": "projects",
            "explanation": "查找使用该物料的项目",
            "projects": {"part": "NLPART"},
        },
    )
    projects = client.post(
        "/api/v1/ai/search",
        json={"query": "哪些项目用了 NLPART", "confirm_send": True},
    )
    assert projects.status_code == 200, projects.text
    assert projects.json()["target"] == "projects"
    assert projects.json()["results"]["items"][0]["code"] == "NLPROJ"

    configure_ai(
        client,
        {
            "target": "purchase_orders",
            "explanation": "查找订单",
            "purchase_orders": {"part": "NLPART", "state": "ordered"},
        },
    )
    orders = client.post(
        "/api/v1/ai/search",
        json={"query": "NLPART 已下单的采购订单", "confirm_send": True},
    )
    assert orders.status_code == 200, orders.text
    assert orders.json()["target"] == "purchase_orders"
    assert orders.json()["results"]["items"][0]["order_no"] == "NL-PO-1"

    configure_ai(
        client,
        {
            "target": "part_usage",
            "explanation": "查找物料使用位置",
            "part_usage": {"part": "NLPART"},
        },
    )
    usage = client.post(
        "/api/v1/ai/search",
        json={"query": "NLPART 用在哪些项目", "confirm_send": True},
    )
    assert usage.status_code == 200, usage.text
    assert usage.json()["target"] == "part_usage"
    assert usage.json()["results"]["items"][0]["project_code"] == "NLPROJ"
