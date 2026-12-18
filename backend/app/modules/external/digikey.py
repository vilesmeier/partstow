"""DigiKey product search adapter (official API v4, OAuth2 client credentials).

Only the product search endpoints are used. Pricing, currency, stock and order
data returned by the provider are deliberately ignored and never mapped into
candidates or persisted. The adapter is implemented against the publicly
documented DigiKey API; a live credential verification is required before the
provider can be marked as operationally validated.
"""

from __future__ import annotations

import threading
import time
from datetime import UTC, datetime
from urllib.parse import urlsplit

from app.modules.external.normalize import (
    normalize_label,
    normalize_mpn,
    parameter_key_for,
    parse_quantity,
)
from app.modules.external.providers import (
    ExternalProvider,
    ProviderError,
    ProviderQuery,
    ProviderSearchResult,
)
from app.modules.external.schemas import CandidateParameter, ExternalCandidate

DIGIKEY_API_BASE = "https://api.digikey.com"
_LOCALE_HEADERS = {
    "X-DIGIKEY-Locale-Site": "US",
    "X-DIGIKEY-Locale-Language": "en",
    "X-DIGIKEY-Locale-Currency": "USD",
}


def _safe_url(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    cleaned = value.strip()
    if not cleaned or len(cleaned) > 2048:
        return None
    parsed = urlsplit(cleaned)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return None
    if parsed.username or parsed.password:
        return None
    return cleaned


def _text(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    cleaned = " ".join(value.split())
    if not cleaned:
        return None
    return cleaned[:10000]


def _named(value: object) -> str | None:
    if isinstance(value, str):
        return _text(value)
    if isinstance(value, dict):
        return _text(value.get("Name"))
    return None


class DigiKeyProvider(ExternalProvider):
    key = "digikey"
    display_name = "DigiKey"
    description = "Official DigiKey product search API (OAuth2 client credentials)"
    capabilities = ("mpn", "sku", "keyword", "manufacturer", "pagination")
    required_configuration = (
        "PARTSTOW_DIGIKEY_CLIENT_ID",
        "PARTSTOW_DIGIKEY_CLIENT_SECRET or PARTSTOW_DIGIKEY_CLIENT_SECRET_FILE",
    )

    def __init__(self, settings, *, transport=None) -> None:  # type: ignore[no-untyped-def]
        super().__init__(settings, transport=transport)
        self._token: str | None = None
        self._token_expires_at: float = 0.0
        self._token_lock = threading.Lock()

    def credentials_configured(self) -> bool:
        return bool(self.settings.digikey_configured)

    def _uses_secret_file(self) -> bool:
        return self.settings.digikey_client_secret_file is not None

    # ------------------------------------------------------------------ auth
    def _invalidate_token(self) -> None:
        with self._token_lock:
            self._token = None
            self._token_expires_at = 0.0

    def _get_token(self, timeout_seconds: float) -> str:
        with self._token_lock:
            if self._token and time.monotonic() < self._token_expires_at:
                return self._token
        if not self.credentials_configured():
            raise ProviderError("not_configured", "Provider credentials are not configured")
        payload = self._request_json(
            "POST",
            f"{DIGIKEY_API_BASE}/v1/oauth2/token",
            timeout_seconds=timeout_seconds,
            headers={"Accept": "application/json"},
            data={
                "grant_type": "client_credentials",
                "client_id": self.settings.digikey_client_id or "",
                "client_secret": self.settings.digikey_client_secret or "",
            },
            auth_request=True,
        )
        token = payload.get("access_token")
        if not isinstance(token, str) or not token:
            raise ProviderError("auth_failed", "Provider did not issue an access token")
        expires_in = payload.get("expires_in")
        lifetime = 300
        if isinstance(expires_in, int) and 30 <= expires_in <= 86400:
            lifetime = expires_in
        with self._token_lock:
            self._token = token
            self._token_expires_at = time.monotonic() + max(30, lifetime - 60)
        return token

    def _api_get(self, path: str, params: dict[str, object], timeout_seconds: float) -> dict:
        for attempt in range(2):
            had_token = self._token is not None
            try:
                token = self._get_token(timeout_seconds)
                return self._request_json(
                    "GET",
                    f"{DIGIKEY_API_BASE}{path}",
                    timeout_seconds=timeout_seconds,
                    params=params,
                    headers={
                        "Authorization": f"Bearer {token}",
                        "X-DIGIKEY-Client-Id": self.settings.digikey_client_id or "",
                        "Accept": "application/json",
                        **_LOCALE_HEADERS,
                    },
                )
            except ProviderError as exc:
                if exc.code == "auth_failed" and attempt == 0 and had_token:
                    self._invalidate_token()
                    continue
                raise
        raise ProviderError("auth_failed", "Provider rejected the configured credentials")

    # ------------------------------------------------------------------ search
    def search(self, query: ProviderQuery, *, timeout_seconds: float) -> ProviderSearchResult:
        if not self.credentials_configured():
            raise ProviderError("not_configured", "Provider credentials are not configured")
        keywords = query.mpn or query.sku or query.keyword
        if not keywords:
            raise ProviderError("invalid_query", "A search term is required")
        payload = self._api_get(
            "/products/v4/search/keyword",
            {
                "keywords": keywords,
                "limit": query.page_size,
                "offset": (query.page - 1) * query.page_size,
            },
            timeout_seconds,
        )
        raw_products = payload.get("Products")
        if raw_products is None:
            if payload.get("ProductsCount") in (0, None) and "ProductsCount" in payload:
                raw_products = []
            else:
                raise ProviderError(
                    "invalid_response", "Provider response did not include a product list"
                )
        if not isinstance(raw_products, list):
            raise ProviderError("invalid_response", "Provider product list has an invalid shape")
        queried_at = datetime.now(UTC)
        requested_mpn = normalize_mpn(query.mpn)
        requested_sku = normalize_mpn(query.sku)
        requested_manufacturer = normalize_label(query.manufacturer or "")
        filtered = bool(requested_mpn or requested_sku or requested_manufacturer)
        items: list[ExternalCandidate] = []
        for raw in raw_products:
            if not isinstance(raw, dict):
                continue
            candidate = self.normalize(raw, queried_at=queried_at)
            if candidate is None:
                continue
            if requested_mpn and normalize_mpn(candidate.mpn) != requested_mpn:
                continue
            if requested_sku:
                if not any(normalize_mpn(sku) == requested_sku for sku in candidate.supplier_skus):
                    continue
                matched = next(
                    sku for sku in candidate.supplier_skus if normalize_mpn(sku) == requested_sku
                )
                candidate.supplier_sku = matched
            if requested_manufacturer:
                if normalize_label(candidate.manufacturer or "") != requested_manufacturer:
                    continue
            items.append(candidate)
        total: int | None = None
        if not filtered and isinstance(payload.get("ProductsCount"), int):
            total = payload["ProductsCount"]
        return ProviderSearchResult(items=items, total=total)

    def detail(self, external_id: str, *, timeout_seconds: float) -> ExternalCandidate:
        if not self.credentials_configured():
            raise ProviderError("not_configured", "Provider credentials are not configured")
        payload = self._api_get(
            "/products/v4/search/keyword",
            {"keywords": external_id, "limit": 20, "offset": 0},
            timeout_seconds,
        )
        raw_products = payload.get("Products")
        if not isinstance(raw_products, list):
            raise ProviderError("not_found", "External material was not found", status_code=404)
        queried_at = datetime.now(UTC)
        target = normalize_mpn(external_id)
        for raw in raw_products:
            if not isinstance(raw, dict):
                continue
            candidate = self.normalize(raw, queried_at=queried_at)
            if candidate is None:
                continue
            if normalize_mpn(candidate.external_id) == target or any(
                normalize_mpn(sku) == target for sku in candidate.supplier_skus
            ):
                return candidate
        raise ProviderError("not_found", "External material was not found", status_code=404)

    # ------------------------------------------------------------------ normalize
    def normalize(self, raw: dict, *, queried_at: datetime) -> ExternalCandidate | None:
        mpn = _text(raw.get("ManufacturerProductNumber"))
        variations = raw.get("ProductVariations")
        supplier_skus: list[str] = []
        if isinstance(variations, list):
            for variation in variations:
                if not isinstance(variation, dict):
                    continue
                sku = _text(variation.get("DigiKeyProductNumber"))
                if sku and sku not in supplier_skus:
                    supplier_skus.append(sku)
        primary_sku = supplier_skus[0] if supplier_skus else _text(raw.get("DigiKeyProductNumber"))
        if primary_sku and primary_sku not in supplier_skus:
            supplier_skus.insert(0, primary_sku)
        external_id = primary_sku or mpn
        if not external_id:
            return None

        description_obj = raw.get("Description")
        if isinstance(description_obj, dict):
            name = _text(description_obj.get("ProductDescription"))
            description = _text(description_obj.get("DetailedDescription"))
        else:
            name = _text(description_obj)
            description = _text(raw.get("DetailedDescription"))

        manufacturer = _named(raw.get("Manufacturer"))
        category = _named(raw.get("Category"))

        package: str | None = None
        parameters: list[CandidateParameter] = []
        raw_parameters = raw.get("Parameters")
        if isinstance(raw_parameters, list):
            for entry in raw_parameters:
                if not isinstance(entry, dict):
                    continue
                label = _text(entry.get("ParameterText")) or _text(entry.get("ParameterName"))
                value = _text(entry.get("ValueText")) or _text(entry.get("ParameterValue"))
                if not label or not value:
                    continue
                if (
                    label.casefold()
                    in {
                        "package / case",
                        "package",
                        "supplier device package",
                    }
                    and package is None
                ):
                    package = value[:100]
                parsed = parse_quantity(value)
                parameters.append(
                    CandidateParameter(
                        key=parameter_key_for(label)[:64],
                        label=label[:200],
                        raw_value=value[:1000],
                        value=parsed[0] if parsed is not None else None,
                        unit=parsed[1] if parsed is not None else None,
                        data_type="number" if parsed is not None else "text",
                    )
                )

        datasheet_url = _safe_url(raw.get("DatasheetUrl"))
        if datasheet_url is None:
            for entry in parameters:
                if entry.label.casefold() == "datasheet":
                    datasheet_url = _safe_url(entry.raw_value)
                    break

        warnings: list[str] = []
        if not mpn:
            warnings.append("mpn_missing")
        if not manufacturer:
            warnings.append("manufacturer_missing")
        if not parameters:
            warnings.append("parameters_missing")
        if datasheet_url is None:
            warnings.append("datasheet_missing")

        return ExternalCandidate(
            provider=self.key,
            external_id=external_id[:200],
            mpn=mpn[:200] if mpn else None,
            name=name[:200] if name else None,
            manufacturer=manufacturer[:160] if manufacturer else None,
            description=description,
            package=package,
            category=category[:200] if category else None,
            parameters=parameters,
            datasheet_url=datasheet_url,
            product_url=_safe_url(raw.get("ProductUrl")),
            image_url=_safe_url(raw.get("PhotoUrl") or raw.get("ImageUrl")),
            supplier_sku=primary_sku[:128] if primary_sku else None,
            supplier_skus=supplier_skus[:20],
            source="DigiKey Product Search API v4",
            queried_at=queried_at,
            warnings=warnings,
        )
