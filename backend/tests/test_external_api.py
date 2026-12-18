from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field

import httpx
import pytest
from fastapi.testclient import TestClient

PRODUCTS: list[dict] = [
    {
        "ManufacturerProductNumber": "RC0603FR-0710KL",
        "Manufacturer": {"Name": "Yageo"},
        "Description": {
            "ProductDescription": "RES 10K OHM 1% 1/10W 0603",
            "DetailedDescription": "Thick film resistor",
        },
        "ProductVariations": [{"DigiKeyProductNumber": "311-10.0KHRCT-ND"}],
        "DatasheetUrl": "https://www.yageo.com/RC0603.pdf",
        "ProductUrl": "https://www.digikey.com/en/products/detail/yageo/RC0603FR-0710KL/1",
        "PhotoUrl": "https://mm.digikey.com/photo.jpg",
        "Parameters": [
            {"ParameterText": "Resistance", "ValueText": "10 kOhms"},
            {"ParameterText": "Tolerance", "ValueText": "±1%"},
            {"ParameterText": "Power (Watts)", "ValueText": "0.1W"},
            {"ParameterText": "Package / Case", "ValueText": "0603 (1608 Metric)"},
            {"ParameterText": "Capacitance", "ValueText": "10 V"},
            {"ParameterText": "Operating Temperature", "ValueText": "-55°C ~ 155°C"},
            {"ParameterText": "Voltage - Rated", "ValueText": "50 V"},
            {"ParameterText": "Drain Source Voltage (Vdss)", "ValueText": "50 V"},
        ],
        "StandardPricing": [{"Price": "0.0123", "Currency": "USD"}],
        "Category": {"Name": "Chip Resistor - Surface Mount"},
    },
    {
        "ManufacturerProductNumber": "STM32F103C8T6",
        "Manufacturer": {"Name": "STMicroelectronics"},
        "Description": {"ProductDescription": "MCU 32BIT 64KB FLASH 48LQFP"},
        "ProductVariations": [{"DigiKeyProductNumber": "497-6063-ND"}],
        "DatasheetUrl": None,
        "Parameters": [
            {"ParameterText": "Speed", "ValueText": "72MHz"},
            {"ParameterText": "Program Memory Size", "ValueText": "64KB"},
        ],
    },
]


@dataclass
class DigiKeyMock:
    token_fail: bool = False
    search_mode: str = "ok"
    products: list[dict] = field(default_factory=lambda: PRODUCTS)
    products_count: int = 2
    token_calls: int = 0
    search_calls: int = 0
    last_headers: dict[str, str] = field(default_factory=dict)
    last_params: dict[str, str] = field(default_factory=dict)
    retry_after: str = "0"

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v1/oauth2/token":
            self.token_calls += 1
            if self.token_fail:
                return httpx.Response(401, json={"error": "invalid_client"})
            return httpx.Response(
                200, json={"access_token": "test-access-token", "expires_in": 3600}
            )
        if request.url.path == "/products/v4/search/keyword":
            self.search_calls += 1
            self.last_headers = {key.lower(): value for key, value in request.headers.items()}
            self.last_params = dict(request.url.params)
            if self.search_mode == "timeout":
                raise httpx.ReadTimeout("timed out", request=request)
            if self.search_mode == "dns":
                raise httpx.ConnectError("Name or service not known", request=request)
            if self.search_mode == "connect":
                raise httpx.ConnectError("Connection refused", request=request)
            if self.search_mode == "429":
                return httpx.Response(
                    429,
                    headers={"Retry-After": self.retry_after},
                    json={"error": "rate"},
                )
            if self.search_mode == "500":
                return httpx.Response(503, json={"error": "unavailable"})
            if self.search_mode == "bad_json":
                return httpx.Response(200, text="<html>not json</html>")
            if self.search_mode == "bad_shape":
                return httpx.Response(200, json=[])
            if self.search_mode == "empty":
                return httpx.Response(200, json={"Products": [], "ProductsCount": 0})
            return httpx.Response(
                200,
                json={"Products": self.products, "ProductsCount": self.products_count},
            )
        return httpx.Response(404, json={"error": "not found"})


def configure_provider(auth_client: TestClient, app, settings, mock: DigiKeyMock) -> None:
    settings.digikey_client_id = "test-client-id"
    settings.digikey_client_secret = "test-client-secret-xyz"
    settings.external_api_retry_backoff_seconds = 0.0
    app.state.external_service.transport = httpx.MockTransport(mock)


def enable_provider(auth_client: TestClient, **extra) -> dict:
    payload = {"enabled": True, **extra}
    response = auth_client.patch("/api/v1/external/providers/digikey", json=payload)
    assert response.status_code == 200, response.text
    return response.json()


def create_category_with_parameters(
    auth_client: TestClient, code: str = "RES"
) -> tuple[str, dict[str, str]]:
    category = auth_client.post("/api/v1/categories", json={"code": code, "name": "Resistors"})
    assert category.status_code == 201, category.text
    category_id = category.json()["id"]
    definitions = [
        {
            "key": "resistance",
            "label": "Resistance",
            "data_type": "number",
            "unit_family": "resistance",
            "base_unit": "ohm",
            "scale": 2,
        },
        {
            "key": "tolerance",
            "label": "Tolerance",
            "data_type": "number",
            "unit_family": "ratio",
            "base_unit": "%",
            "scale": 2,
        },
        {
            "key": "capacitance",
            "label": "Capacitance",
            "data_type": "number",
            "unit_family": "capacitance",
            "base_unit": "pF",
            "scale": 2,
        },
        {
            "key": "voltage_rating",
            "label": "Voltage - Rated",
            "data_type": "number",
            "unit_family": "voltage",
            "base_unit": "V",
            "scale": 2,
        },
        {
            "key": "vds",
            "label": "Drain Source Voltage (Vdss)",
            "data_type": "number",
            "unit_family": "voltage",
            "base_unit": "V",
            "scale": 2,
        },
        {"key": "notes", "label": "Notes", "data_type": "text"},
    ]
    ids: dict[str, str] = {}
    for definition in definitions:
        response = auth_client.post(f"/api/v1/categories/{category_id}/parameters", json=definition)
        assert response.status_code == 201, response.text
        ids[definition["key"]] = response.json()["id"]
    return category_id, ids


def create_manufacturer(auth_client: TestClient, name: str = "Yageo") -> str:
    response = auth_client.post("/api/v1/manufacturers", json={"name": name})
    assert response.status_code == 201, response.text
    return response.json()["id"]


def create_part(
    auth_client: TestClient,
    category_id: str,
    manufacturer_id: str | None = None,
    *,
    code: str = "P-TEST",
    name: str = "Old resistor",
    mpn: str = "OLD-MPN",
    package: str = "0805",
    description: str = "old description",
    parameters: list[dict] | None = None,
):
    payload = {
        "internal_code": code,
        "name": name,
        "category_id": category_id,
        "manufacturer_id": manufacturer_id,
        "mpn": mpn,
        "package": package,
        "description": description,
        "base_unit": "pcs",
        "quantity_scale": 0,
        "parameters": parameters or [],
    }
    response = auth_client.post("/api/v1/parts", json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def search_snapshot(
    auth_client: TestClient, *, mpn: str = "RC0603FR-0710KL", keyword: str | None = None
) -> tuple[dict, dict]:
    params = {"provider": "digikey"}
    if keyword is not None:
        params["keyword"] = keyword
    else:
        params["mpn"] = mpn
    response = auth_client.get("/api/v1/external/search", params=params)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["items"], body
    return body, body["items"][0]


def test_provider_configuration_requires_credentials_and_never_exposes_secrets(
    auth_client: TestClient, app, settings
):
    providers = auth_client.get("/api/v1/external/providers")
    assert providers.status_code == 200
    info = providers.json()[0]
    assert info["key"] == "digikey"
    assert info["configured"] is False
    assert info["enabled"] is False
    assert info["available"] is False
    assert "PARTSTOW_DIGIKEY_CLIENT_ID" in info["required_configuration"]
    assert "test-client-secret" not in providers.text

    denied = auth_client.patch("/api/v1/external/providers/digikey", json={"enabled": True})
    assert denied.status_code == 422
    assert denied.json()["code"] == "provider_credentials_missing"

    mock = DigiKeyMock()
    configure_provider(auth_client, app, settings, mock)
    enabled = enable_provider(
        auth_client,
        timeout_seconds=5,
        rate_limit_per_minute=30,
        cache_ttl_seconds=60,
    )
    assert enabled["configured"] is True
    assert enabled["enabled"] is True
    assert enabled["available"] is True
    assert enabled["credential_source"] == "environment"
    assert enabled["timeout_seconds"] == 5
    assert enabled["rate_limit_per_minute"] == 30
    assert "test-client-secret" not in json.dumps(enabled)
    assert "test-client-id" not in json.dumps(enabled)

    extra_field = auth_client.patch("/api/v1/external/providers/digikey", json={"api_key": "oops"})
    assert extra_field.status_code == 422

    # Non-admin users can see provider availability but cannot change config.
    viewer = auth_client.post(
        "/api/v1/users",
        json={
            "username": "viewer",
            "display_name": "Viewer",
            "password": "Viewer-password-123",
            "role": "Viewer",
        },
    )
    assert viewer.status_code == 201
    viewer_client = TestClient(auth_client.app)
    login = viewer_client.post(
        "/api/v1/auth/local/login",
        json={"username": "viewer", "password": "Viewer-password-123"},
    )
    assert login.status_code == 200
    viewer_client.headers["X-CSRF-Token"] = login.json()["csrf_token"]
    assert viewer_client.get("/api/v1/external/providers").status_code == 200
    denied_patch = viewer_client.patch(
        "/api/v1/external/providers/digikey", json={"enabled": False}
    )
    assert denied_patch.status_code == 403
    assert viewer_client.post("/api/v1/external/providers/digikey/test").status_code == 403

    audit = auth_client.get(
        "/api/v1/audit-logs", params={"action": "external_provider.update"}
    ).json()
    assert audit["total"] == 1
    assert "test-client-secret" not in json.dumps(audit)


def test_search_normalizes_candidates_filters_and_never_returns_prices(
    auth_client: TestClient, app, settings
):
    mock = DigiKeyMock()
    configure_provider(auth_client, app, settings, mock)
    enable_provider(auth_client, cache_ttl_seconds=60)

    body, candidate = search_snapshot(auth_client)
    assert body["provider"] == "digikey"
    assert body["cached"] is False
    assert body["total"] is None
    assert candidate["provider"] == "digikey"
    assert candidate["external_id"] == "311-10.0KHRCT-ND"
    assert candidate["mpn"] == "RC0603FR-0710KL"
    assert candidate["manufacturer"] == "Yageo"
    assert candidate["name"] == "RES 10K OHM 1% 1/10W 0603"
    assert candidate["package"] == "0603 (1608 Metric)"
    assert candidate["supplier_sku"] == "311-10.0KHRCT-ND"
    assert candidate["supplier_skus"] == ["311-10.0KHRCT-ND"]
    assert candidate["datasheet_url"] == "https://www.yageo.com/RC0603.pdf"
    assert candidate["product_url"].startswith("https://www.digikey.com/")
    assert candidate["image_url"].startswith("https://mm.digikey.com/")
    assert candidate["category"] == "Chip Resistor - Surface Mount"
    assert candidate["source"] == "DigiKey Product Search API v4"
    assert candidate["queried_at"]
    assert candidate["snapshot_id"]
    parameters = {param["key"]: param for param in candidate["parameters"]}
    assert parameters["resistance"]["value"] == "10"
    assert parameters["resistance"]["unit"] == "kohm"
    assert parameters["tolerance"]["value"] == "1"
    assert parameters["tolerance"]["unit"] == "%"
    assert parameters["power_rating"]["value"] == "0.1"
    assert parameters["power_rating"]["unit"] == "W"
    assert parameters["vds"]["unit"] == "V"
    assert "0.0123" not in body_text(body)
    assert "StandardPricing" not in body_text(body)
    assert "currency" not in body_text(body).casefold()
    assert mock.last_headers["authorization"] == "Bearer test-access-token"
    assert mock.last_headers["x-digikey-client-id"] == "test-client-id"
    assert mock.last_params["keywords"] == "RC0603FR-0710KL"

    # Exact MPN and SKU queries filter fuzzy provider results.
    sku_response = auth_client.get(
        "/api/v1/external/search",
        params={"provider": "digikey", "sku": "311-10.0KHRCT-ND"},
    )
    assert sku_response.status_code == 200, sku_response.text
    assert len(sku_response.json()["items"]) == 1
    assert sku_response.json()["items"][0]["supplier_sku"] == "311-10.0KHRCT-ND"

    # Keyword search returns both products and a total.
    calls_before = mock.search_calls
    keyword = auth_client.get(
        "/api/v1/external/search",
        params={"provider": "digikey", "keyword": "resistor"},
    )
    assert keyword.status_code == 200, keyword.text
    assert keyword.json()["total"] == 2
    assert len(keyword.json()["items"]) == 2
    assert mock.search_calls == calls_before + 1

    # Cached repeat does not call the provider again.
    cached = auth_client.get(
        "/api/v1/external/search",
        params={"provider": "digikey", "keyword": "resistor"},
    )
    assert cached.status_code == 200
    assert cached.json()["cached"] is True
    assert mock.search_calls == calls_before + 1
    assert cached.json()["items"][0]["snapshot_id"] == keyword.json()["items"][0]["snapshot_id"]

    # Manufacturer filter is applied locally to the candidate list.
    filtered = auth_client.get(
        "/api/v1/external/search",
        params={
            "provider": "digikey",
            "keyword": "resistor",
            "manufacturer": "STMicroelectronics",
        },
    )
    assert filtered.status_code == 200
    assert [item["mpn"] for item in filtered.json()["items"]] == ["STM32F103C8T6"]

    # Missing fields are represented as null with warnings, never fabricated.
    missing = auth_client.get(
        "/api/v1/external/search",
        params={"provider": "digikey", "mpn": "STM32F103C8T6"},
    )
    assert missing.status_code == 200
    missing_candidate = missing.json()["items"][0]
    assert missing_candidate["datasheet_url"] is None
    assert missing_candidate["product_url"] is None
    assert missing_candidate["image_url"] is None
    assert "datasheet_missing" in missing_candidate["warnings"]
    assert missing_candidate["description"] is None

    mock.search_mode = "empty"
    empty = auth_client.get(
        "/api/v1/external/search",
        params={"provider": "digikey", "keyword": "nothing-else"},
    )
    assert empty.status_code == 200
    assert empty.json()["items"] == []
    assert empty.json()["total"] == 0

    no_query = auth_client.get("/api/v1/external/search", params={"provider": "digikey"})
    assert no_query.status_code == 422
    assert no_query.json()["code"] == "external_query_required"


def body_text(body: dict) -> str:
    return json.dumps(body)


def test_detail_lookup_by_external_id(auth_client: TestClient, app, settings):
    mock = DigiKeyMock()
    configure_provider(auth_client, app, settings, mock)
    enable_provider(auth_client)
    detail = auth_client.get("/api/v1/external/digikey/items/311-10.0KHRCT-ND")
    assert detail.status_code == 200, detail.text
    body = detail.json()
    assert body["mpn"] == "RC0603FR-0710KL"
    assert body["snapshot_id"]
    missing = auth_client.get("/api/v1/external/digikey/items/DOES-NOT-EXIST")
    assert missing.status_code == 404
    assert missing.json()["code"] == "provider_not_found"
    unknown_provider = auth_client.get("/api/v1/external/unknown/items/X")
    assert unknown_provider.status_code == 404
    assert unknown_provider.json()["code"] == "provider_not_found"


def test_provider_disabled_and_unconfigured_do_not_block_local_business(
    auth_client: TestClient, app, settings
):
    unconfigured = auth_client.get(
        "/api/v1/external/search",
        params={"provider": "digikey", "mpn": "RC0603FR-0710KL"},
    )
    assert unconfigured.status_code == 503
    assert unconfigured.json()["code"] == "provider_not_configured"

    mock = DigiKeyMock()
    configure_provider(auth_client, app, settings, mock)
    enable_provider(auth_client)
    disabled = auth_client.patch("/api/v1/external/providers/digikey", json={"enabled": False})
    assert disabled.status_code == 200
    assert disabled.json()["enabled"] is False
    search = auth_client.get(
        "/api/v1/external/search",
        params={"provider": "digikey", "mpn": "RC0603FR-0710KL"},
    )
    assert search.status_code == 503
    assert search.json()["code"] == "provider_disabled"

    # Local business operations continue while the provider is unavailable.
    category = auth_client.post("/api/v1/categories", json={"code": "LOC", "name": "Local"})
    assert category.status_code == 201
    part = auth_client.post(
        "/api/v1/parts",
        json={
            "name": "Manual part",
            "category_id": category.json()["id"],
            "base_unit": "pcs",
            "quantity_scale": 0,
        },
    )
    assert part.status_code == 201
    location = auth_client.post("/api/v1/locations", json={"code": "LOC-A", "name": "Shelf A"})
    assert location.status_code == 201
    receive = auth_client.post(
        "/api/v1/inventory/receive",
        json={
            "part_id": part.json()["id"],
            "location_id": location.json()["id"],
            "lot_code": "LOC-LOT",
            "quantity": "3",
        },
    )
    assert receive.status_code == 200
    assert auth_client.get("/api/v1/parts", params={"q": "Manual"}).json()["total"] == 1


@pytest.mark.parametrize(
    ("mode", "status", "code", "expected_calls", "error_type"),
    [
        ("timeout", 504, "provider_timeout", 3, "timeout"),
        ("dns", 502, "provider_unreachable", 3, "dns_error"),
        ("connect", 502, "provider_unreachable", 3, "network_error"),
        ("500", 502, "provider_upstream_error", 3, "upstream_error"),
        ("bad_json", 502, "provider_invalid_response", 1, "invalid_response"),
        ("bad_shape", 502, "provider_invalid_response", 1, "invalid_response"),
    ],
)
def test_provider_transport_failures_are_sanitized(
    auth_client: TestClient,
    app,
    settings,
    caplog,
    mode: str,
    status: int,
    code: str,
    expected_calls: int,
    error_type: str,
):
    mock = DigiKeyMock(search_mode=mode)
    configure_provider(auth_client, app, settings, mock)
    enable_provider(auth_client)
    with caplog.at_level(logging.WARNING, logger="partstow.external"):
        response = auth_client.get(
            "/api/v1/external/search",
            params={"provider": "digikey", "mpn": "RC0603FR-0710KL"},
        )
    assert response.status_code == status, response.text
    assert response.json()["code"] == code
    assert "error_type" in response.json()["details"]
    assert response.json()["details"]["provider"] == "digikey"
    assert response.json()["request_id"]
    assert mock.search_calls == expected_calls
    assert "test-client-secret" not in response.text
    assert "test-access-token" not in response.text
    assert "test-client-secret" not in caplog.text
    assert "test-access-token" not in caplog.text
    error_records = [
        record for record in caplog.records if record.getMessage() == "external_provider_error"
    ]
    assert error_records
    record = error_records[-1]
    assert getattr(record, "provider", None) == "digikey"
    assert getattr(record, "error_type", None) == error_type
    assert getattr(record, "request_id", None)


def test_invalid_credentials_and_rate_limiting(auth_client: TestClient, app, settings, caplog):
    bad = DigiKeyMock(token_fail=True)
    configure_provider(auth_client, app, settings, bad)
    enable_provider(auth_client)
    with caplog.at_level(logging.WARNING, logger="partstow.external"):
        response = auth_client.get(
            "/api/v1/external/search",
            params={"provider": "digikey", "mpn": "RC0603FR-0710KL"},
        )
    assert response.status_code == 502
    assert response.json()["code"] == "provider_auth_failed"
    assert response.json()["details"]["error_type"] == "auth_failed"
    assert bad.token_calls == 1
    assert "test-client-secret" not in caplog.text

    mock = DigiKeyMock(search_mode="429", retry_after="60")
    configure_provider(auth_client, app, settings, mock)
    limited = auth_client.get(
        "/api/v1/external/search",
        params={"provider": "digikey", "mpn": "LIMITED"},
    )
    assert limited.status_code == 429
    assert limited.json()["code"] == "provider_rate_limited"
    assert limited.headers["Retry-After"] == "60"
    assert mock.search_calls == 1

    # Local rate limit prevents further provider calls.
    mock2 = DigiKeyMock()
    configure_provider(auth_client, app, settings, mock2)
    # Two earlier provider calls in this test already consumed the in-process
    # rate window, so a limit of 3 allows one more call before blocking.
    enabled = enable_provider(auth_client, rate_limit_per_minute=3)
    assert enabled["rate_limit_per_minute"] == 3
    first = auth_client.get(
        "/api/v1/external/search",
        params={"provider": "digikey", "keyword": "first"},
    )
    assert first.status_code == 200
    second = auth_client.get(
        "/api/v1/external/search",
        params={"provider": "digikey", "keyword": "second"},
    )
    assert second.status_code == 429
    assert second.json()["code"] == "provider_rate_limited"
    assert second.json()["details"]["error_type"] == "local_rate_limit"
    assert mock2.search_calls == 1


def test_connection_test_endpoint(auth_client: TestClient, app, settings):
    mock = DigiKeyMock()
    configure_provider(auth_client, app, settings, mock)
    result = auth_client.post("/api/v1/external/providers/digikey/test")
    assert result.status_code == 200, result.text
    body = result.json()
    assert body["ok"] is True
    assert body["provider"] == "digikey"
    assert body["candidates_found"] == 2
    audit = auth_client.get(
        "/api/v1/audit-logs", params={"action": "external_provider.test"}
    ).json()
    assert audit["total"] == 1
    assert audit["items"][0]["result"] == "success"

    mock.search_mode = "timeout"
    failure = auth_client.post("/api/v1/external/providers/digikey/test")
    assert failure.status_code == 200
    assert failure.json()["ok"] is False
    assert failure.json()["code"] == "timeout"
    assert "test-client-secret" not in failure.text


def setup_comparison_fixture(auth_client: TestClient, app, settings) -> dict[str, object]:
    mock = DigiKeyMock()
    configure_provider(auth_client, app, settings, mock)
    enable_provider(auth_client, cache_ttl_seconds=60)
    category_id, parameter_ids = create_category_with_parameters(auth_client)
    manufacturer_id = create_manufacturer(auth_client)
    part = create_part(
        auth_client,
        category_id,
        manufacturer_id,
        parameters=[
            {
                "definition_id": parameter_ids["resistance"],
                "value": "4.7",
                "unit": "kohm",
            },
            {
                "definition_id": parameter_ids["notes"],
                "value": "existing note",
            },
        ],
    )
    duplicate = create_part(
        auth_client,
        category_id,
        manufacturer_id,
        code="P-DUP",
        name="Duplicate resistor",
        mpn="RC0603FR-0710KL",
    )
    body, _candidate = search_snapshot(auth_client)
    return {
        "mock": mock,
        "category_id": category_id,
        "parameter_ids": parameter_ids,
        "manufacturer_id": manufacturer_id,
        "part": part,
        "duplicate": duplicate,
        "search": body,
    }


def test_compare_requires_explicit_selection_and_applies_with_provenance(
    auth_client: TestClient, app, settings
):
    fixture = setup_comparison_fixture(auth_client, app, settings)
    part_id = fixture["part"]["id"]
    snapshot_id = fixture["search"]["items"][0]["snapshot_id"]

    compare = auth_client.post(
        "/api/v1/external/compare",
        json={"part_id": part_id, "snapshot_id": snapshot_id},
    )
    assert compare.status_code == 200, compare.text
    body = compare.json()
    assert body["revision"] == 1
    assert body["provider"] == "digikey"
    assert body["source_url"].startswith("https://www.digikey.com/")
    assert body["suggested_manufacturer_id"] == fixture["manufacturer_id"]
    fields = {item["field"]: item for item in body["fields"]}
    assert fields["mpn"]["different"] is True
    assert fields["mpn"]["external_value"] == "RC0603FR-0710KL"
    assert fields["mpn"]["requires_explicit_confirmation"] is True
    assert fields["mpn"]["selectable"] is True
    assert fields["manufacturer"]["different"] is False
    assert fields["package"]["external_value"] == "0603 (1608 Metric)"
    assert fields["package"]["requires_explicit_confirmation"] is True
    assert fields["name"]["external_value"] == "RES 10K OHM 1% 1/10W 0603"
    # Default selection is never performed by the server.
    assert all("selected" not in item for item in body["fields"])
    parameters = {item["candidate_key"]: item for item in body["parameters"]}
    resistance = parameters["resistance"]
    assert resistance["status"] == "ready"
    assert resistance["selectable"] is True
    assert resistance["definition_id"] == fixture["parameter_ids"]["resistance"]
    assert resistance["converted_value"] == "10000.00"
    assert resistance["unit"] == "ohm"
    assert resistance["local_value"] == "4700.00"
    assert resistance["equal"] is False
    assert parameters["capacitance"]["status"] == "unit_incompatible"
    assert parameters["capacitance"]["selectable"] is False
    assert parameters["operating_temperature"]["status"] == "not_mapped"
    assert parameters["operating_temperature"]["selectable"] is False
    assert parameters["voltage_rating"]["status"] == "ready"
    assert parameters["vds"]["status"] == "ready"
    assert [item["internal_code"] for item in body["duplicate_candidates"]] == ["P-DUP"]

    nothing = auth_client.post(
        "/api/v1/external/apply",
        json={
            "part_id": part_id,
            "snapshot_id": snapshot_id,
            "revision": 1,
            "fields": [],
            "parameter_indexes": [],
        },
    )
    assert nothing.status_code == 422
    assert nothing.json()["code"] == "external_nothing_selected"

    # Applying only MPN leaves every other field untouched.
    apply_one = auth_client.post(
        "/api/v1/external/apply",
        json={
            "part_id": part_id,
            "snapshot_id": snapshot_id,
            "revision": 1,
            "fields": ["mpn"],
            "parameter_indexes": [],
        },
    )
    assert apply_one.status_code == 200, apply_one.text
    updated = apply_one.json()["part"]
    assert updated["mpn"] == "RC0603FR-0710KL"
    assert updated["name"] == "Old resistor"
    assert updated["package"] == "0805"
    assert updated["description"] == "old description"
    assert updated["revision"] == 2
    source = apply_one.json()["source"]
    assert source["provider"] == "digikey"
    assert source["external_id"] == "311-10.0KHRCT-ND"
    assert source["source_url"].startswith("https://www.digikey.com/")
    assert source["action"] == "update"
    assert source["applied_fields"] == ["mpn"]
    assert source["applied_by"]
    assert source["applied_by_username"] == "admin"
    assert source["queried_at"]
    assert source["applied_at"]

    # Stale revision is rejected without modifying the part.
    stale = auth_client.post(
        "/api/v1/external/apply",
        json={
            "part_id": part_id,
            "snapshot_id": snapshot_id,
            "revision": 1,
            "fields": ["name"],
            "parameter_indexes": [],
        },
    )
    assert stale.status_code == 409
    assert stale.json()["code"] == "part_revision_conflict"

    # Apply multiple fields and parameters; existing unrelated parameter values remain.
    parameter_by_key = {item["candidate_key"]: item for item in body["parameters"]}
    selected_indexes = [
        parameter_by_key["resistance"]["candidate_index"],
        parameter_by_key["tolerance"]["candidate_index"],
        parameter_by_key["voltage_rating"]["candidate_index"],
        parameter_by_key["vds"]["candidate_index"],
    ]
    apply_many = auth_client.post(
        "/api/v1/external/apply",
        json={
            "part_id": part_id,
            "snapshot_id": snapshot_id,
            "revision": 2,
            "fields": ["name", "package", "description", "manufacturer"],
            "parameter_indexes": selected_indexes,
            "manufacturer_id": fixture["manufacturer_id"],
        },
    )
    assert apply_many.status_code == 200, apply_many.text
    detail = apply_many.json()["part"]
    assert detail["name"] == "RES 10K OHM 1% 1/10W 0603"
    assert detail["package"] == "0603 (1608 Metric)"
    assert detail["description"] == "Thick film resistor"
    assert detail["revision"] == 3
    params = {item["key"]: item for item in detail["parameters"]}
    assert params["resistance"]["value"] == "10000.00"
    assert params["resistance"]["value_unit"] == "ohm"
    assert params["tolerance"]["value"] == "1.00"
    assert params["tolerance"]["value_unit"] == "%"
    assert params["voltage_rating"]["value"] == "50.00"
    assert params["vds"]["value"] == "50.00"
    assert params["notes"]["value"] == "existing note"
    assert params["capacitance"]["value"] is None
    applied_fields = apply_many.json()["source"]["applied_fields"]
    assert "name" in applied_fields and "mpn" not in applied_fields
    assert "parameters:resistance" in applied_fields
    assert len(detail["external_sources"]) == 2
    assert detail["external_sources"][0]["provider"] == "digikey"

    # Unit conflicts and unmapped parameters are rejected without partial updates.
    bad_index = parameter_by_key["capacitance"]["candidate_index"]
    rejected = auth_client.post(
        "/api/v1/external/apply",
        json={
            "part_id": part_id,
            "snapshot_id": snapshot_id,
            "revision": 3,
            "fields": ["mpn"],
            "parameter_indexes": [bad_index],
        },
    )
    assert rejected.status_code == 422
    assert rejected.json()["code"] == "external_parameter_not_applicable"
    unchanged = auth_client.get(f"/api/v1/parts/{part_id}").json()
    assert unchanged["revision"] == 3
    assert unchanged["mpn"] == "RC0603FR-0710KL"
    unmapped_index = parameter_by_key["operating_temperature"]["candidate_index"]
    unmapped = auth_client.post(
        "/api/v1/external/apply",
        json={
            "part_id": part_id,
            "snapshot_id": snapshot_id,
            "revision": 3,
            "fields": [],
            "parameter_indexes": [unmapped_index],
        },
    )
    assert unmapped.status_code == 422
    assert unmapped.json()["code"] == "external_parameter_not_mapped"

    audit = auth_client.get("/api/v1/audit-logs", params={"action": "external_data.update"}).json()
    assert audit["total"] == 2
    assert "test-client-secret" not in json.dumps(audit)


def test_apply_rejects_blank_external_values_and_unresolved_manufacturer(
    auth_client: TestClient, app, settings
):
    mock = DigiKeyMock()
    configure_provider(auth_client, app, settings, mock)
    enable_provider(auth_client)
    category_id, _ = create_category_with_parameters(auth_client, "MCU")
    manufacturer_id = create_manufacturer(auth_client, "Other Maker")
    part = create_part(
        auth_client,
        category_id,
        manufacturer_id,
        code="P-MCU",
        name="Old MCU",
        mpn="OLD-MCU",
        package="LQFP-48",
    )
    search = auth_client.get(
        "/api/v1/external/search",
        params={"provider": "digikey", "mpn": "STM32F103C8T6"},
    )
    assert search.status_code == 200, search.text
    snapshot_id = search.json()["items"][0]["snapshot_id"]
    compare = auth_client.post(
        "/api/v1/external/compare",
        json={"part_id": part["id"], "snapshot_id": snapshot_id},
    )
    assert compare.status_code == 200
    fields = {item["field"]: item for item in compare.json()["fields"]}
    assert fields["description"]["external_blank"] is True
    assert fields["description"]["selectable"] is False
    assert fields["manufacturer"]["external_value"] == "STMicroelectronics"

    blank = auth_client.post(
        "/api/v1/external/apply",
        json={
            "part_id": part["id"],
            "snapshot_id": snapshot_id,
            "revision": 1,
            "fields": ["description"],
        },
    )
    assert blank.status_code == 422
    assert blank.json()["code"] == "external_field_empty"

    unresolved = auth_client.post(
        "/api/v1/external/apply",
        json={
            "part_id": part["id"],
            "snapshot_id": snapshot_id,
            "revision": 1,
            "fields": ["manufacturer"],
        },
    )
    assert unresolved.status_code == 422
    assert unresolved.json()["code"] == "manufacturer_required"
    assert (
        auth_client.get(f"/api/v1/parts/{part['id']}").json()["manufacturer_id"] == manufacturer_id
    )

    new_manufacturer = create_manufacturer(auth_client, "STMicroelectronics")
    resolved = auth_client.post(
        "/api/v1/external/apply",
        json={
            "part_id": part["id"],
            "snapshot_id": snapshot_id,
            "revision": 1,
            "fields": ["manufacturer"],
            "manufacturer_id": new_manufacturer,
        },
    )
    assert resolved.status_code == 200, resolved.text
    assert resolved.json()["part"]["manufacturer_id"] == new_manufacturer


def test_map_parameters_and_create_part_from_candidate_with_provenance(
    auth_client: TestClient, app, settings
):
    mock = DigiKeyMock()
    configure_provider(auth_client, app, settings, mock)
    enable_provider(auth_client)
    category_id, parameter_ids = create_category_with_parameters(auth_client, "NEW")
    manufacturer_id = create_manufacturer(auth_client)
    body, candidate = search_snapshot(auth_client)
    snapshot_id = candidate["snapshot_id"]

    mapped = auth_client.post(
        "/api/v1/external/map",
        json={"snapshot_id": snapshot_id, "category_id": category_id},
    )
    assert mapped.status_code == 200, mapped.text
    mapping = {item["candidate_key"]: item for item in mapped.json()["parameters"]}
    assert mapping["resistance"]["status"] == "ready"
    assert mapping["resistance"]["definition_id"] == parameter_ids["resistance"]
    assert mapping["resistance"]["converted_value"] == "10000.00"
    assert mapping["capacitance"]["status"] == "unit_incompatible"
    assert mapping["operating_temperature"]["status"] == "not_mapped"

    created = auth_client.post(
        "/api/v1/external/parts",
        json={
            "snapshot_id": snapshot_id,
            "applied_fields": [
                "name",
                "mpn",
                "package",
                "description",
                "manufacturer",
                "parameters:resistance",
            ],
            "part": {
                "internal_code": "P-EXT-1",
                "name": candidate["name"],
                "category_id": category_id,
                "manufacturer_id": manufacturer_id,
                "mpn": candidate["mpn"],
                "package": candidate["package"],
                "description": candidate["description"],
                "base_unit": "pcs",
                "quantity_scale": 0,
                "parameters": [
                    {
                        "definition_id": parameter_ids["resistance"],
                        "value": mapping["resistance"]["converted_value"],
                        "unit": "ohm",
                    }
                ],
            },
        },
    )
    assert created.status_code == 200, created.text
    part = created.json()["part"]
    assert part["internal_code"] == "P-EXT-1"
    assert part["mpn"] == "RC0603FR-0710KL"
    assert part["external_sources"][0]["action"] == "create"
    assert part["external_sources"][0]["applied_fields"][0] == "name"
    assert created.json()["source"]["applied_fields"] == [
        "name",
        "mpn",
        "package",
        "description",
        "manufacturer",
        "parameters:resistance",
    ]
    audit = auth_client.get("/api/v1/audit-logs", params={"action": "external_data.create"}).json()
    assert audit["total"] == 1

    # Duplicate candidates are surfaced through the ordinary part detail.
    duplicate = auth_client.post(
        "/api/v1/parts",
        json={
            "internal_code": "P-EXT-2",
            "name": "Duplicate",
            "category_id": category_id,
            "manufacturer_id": manufacturer_id,
            "mpn": "RC0603FR-0710KL",
            "base_unit": "pcs",
            "quantity_scale": 0,
        },
    )
    assert duplicate.status_code == 201
    refreshed = auth_client.get(f"/api/v1/parts/{part['id']}").json()
    assert [item["internal_code"] for item in refreshed["duplicate_candidates"]] == ["P-EXT-2"]

    expired = auth_client.post(
        "/api/v1/external/parts",
        json={
            "snapshot_id": "missing-snapshot",
            "applied_fields": [],
            "part": {
                "name": "X",
                "category_id": category_id,
                "base_unit": "pcs",
                "quantity_scale": 0,
            },
        },
    )
    assert expired.status_code == 404
    assert expired.json()["code"] == "external_snapshot_expired"

    bad_fields = auth_client.post(
        "/api/v1/external/parts",
        json={
            "snapshot_id": snapshot_id,
            "applied_fields": ["\x00bad"],
            "part": {
                "name": "Y",
                "category_id": category_id,
                "base_unit": "pcs",
                "quantity_scale": 0,
            },
        },
    )
    assert bad_fields.status_code == 422
    assert bad_fields.json()["code"] == "invalid_applied_fields"


def test_external_endpoints_require_material_scopes_for_api_tokens(auth_client: TestClient):
    token = auth_client.post(
        "/api/v1/api-tokens",
        json={"name": "reader", "scopes": ["materials:read"]},
    )
    assert token.status_code == 200
    raw = token.json()["token"]
    headers = {"Authorization": f"Bearer {raw}"}
    anonymous = TestClient(auth_client.app)
    search = anonymous.get("/api/v1/external/providers", headers=headers)
    assert search.status_code == 200
    apply = anonymous.post(
        "/api/v1/external/apply",
        headers=headers,
        json={
            "part_id": "00000000-0000-0000-0000-000000000000",
            "snapshot_id": "x",
            "revision": 1,
            "fields": [],
        },
    )
    assert apply.status_code == 403
    assert apply.json()["code"] == "insufficient_scope"
    config = anonymous.patch(
        "/api/v1/external/providers/digikey",
        headers=headers,
        json={"enabled": False},
    )
    assert config.status_code == 403
    assert config.json()["code"] == "token_scope_not_allowed"
