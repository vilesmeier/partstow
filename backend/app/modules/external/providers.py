"""External material data provider interface and registry."""

from __future__ import annotations

import time
from abc import ABC, abstractmethod
from dataclasses import dataclass

import httpx

from app.core.config import Settings
from app.modules.external.schemas import ExternalCandidate


@dataclass(frozen=True)
class ProviderQuery:
    mpn: str | None = None
    sku: str | None = None
    keyword: str | None = None
    manufacturer: str | None = None
    page: int = 1
    page_size: int = 20

    def has_search_term(self) -> bool:
        return bool(self.mpn or self.sku or self.keyword)


@dataclass(frozen=True)
class ProviderSearchResult:
    items: list[ExternalCandidate]
    total: int | None


class ProviderError(Exception):
    """Safe provider failure. The message never contains credentials or raw bodies."""

    def __init__(
        self,
        code: str,
        message: str,
        *,
        status_code: int | None = None,
        retry_after: int | None = None,
        retryable: bool = False,
        upstream_request_id: str | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.retry_after = retry_after
        self.retryable = retryable
        self.upstream_request_id = upstream_request_id


class ExternalProvider(ABC):
    key: str
    display_name: str
    description: str
    capabilities: tuple[str, ...]
    required_configuration: tuple[str, ...]

    def __init__(
        self,
        settings: Settings,
        *,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.settings = settings
        self.transport = transport

    @abstractmethod
    def credentials_configured(self) -> bool: ...

    def credential_source(self) -> str | None:
        if not self.credentials_configured():
            return None
        return "file" if self._uses_secret_file() else "environment"

    def _uses_secret_file(self) -> bool:
        return False

    @abstractmethod
    def search(self, query: ProviderQuery, *, timeout_seconds: float) -> ProviderSearchResult: ...

    @abstractmethod
    def detail(self, external_id: str, *, timeout_seconds: float) -> ExternalCandidate: ...

    @abstractmethod
    def normalize(self, raw: dict, *, queried_at) -> ExternalCandidate | None: ...

    def test_query(self) -> ProviderQuery:
        return ProviderQuery(keyword="resistor", page=1, page_size=1)

    # ------------------------------------------------------------------ http
    def _client(self, timeout_seconds: float) -> httpx.Client:
        timeout = httpx.Timeout(
            timeout_seconds,
            connect=min(timeout_seconds, self.settings.external_api_connect_timeout_seconds),
        )
        return httpx.Client(
            timeout=timeout,
            follow_redirects=False,
            transport=self.transport,
        )

    def _request_json(
        self,
        method: str,
        url: str,
        *,
        timeout_seconds: float,
        params: dict[str, object] | None = None,
        headers: dict[str, str] | None = None,
        data: dict[str, str] | None = None,
        auth_request: bool = False,
    ) -> dict:
        attempts = self.settings.external_api_max_retries + 1
        last_error: ProviderError | None = None
        for attempt in range(attempts):
            error: ProviderError | None = None
            try:
                with self._client(timeout_seconds) as client:
                    response = client.request(
                        method,
                        url,
                        params=params,
                        headers=headers,
                        data=data,
                    )
            except httpx.TimeoutException:
                error = ProviderError("timeout", "Provider request timed out", retryable=True)
            except httpx.ConnectError as exc:
                message = str(exc).casefold()
                if any(
                    fragment in message
                    for fragment in (
                        "name or service not known",
                        "nodename nor servname",
                        "getaddrinfo",
                        "temporary failure in name resolution",
                    )
                ):
                    error = ProviderError(
                        "dns_error", "Provider host could not be resolved", retryable=True
                    )
                else:
                    error = ProviderError(
                        "network_error", "Could not connect to provider", retryable=True
                    )
            except httpx.HTTPError:
                error = ProviderError("network_error", "Provider request failed", retryable=True)
            else:
                status = response.status_code
                upstream_request_id = (
                    response.headers.get("x-request-id")
                    or response.headers.get("x-digikey-request-id")
                    or response.headers.get("x-correlation-id")
                )
                if 200 <= status < 300:
                    try:
                        payload = response.json()
                    except ValueError:
                        error = ProviderError(
                            "invalid_response",
                            "Provider returned a non-JSON response",
                            status_code=status,
                            upstream_request_id=upstream_request_id,
                        )
                    else:
                        if not isinstance(payload, dict):
                            error = ProviderError(
                                "invalid_response",
                                "Provider returned an unexpected response shape",
                                status_code=status,
                                upstream_request_id=upstream_request_id,
                            )
                        else:
                            return payload
                elif status in {401, 403} or (auth_request and status in {400, 401, 403}):
                    error = ProviderError(
                        "auth_failed",
                        "Provider rejected the configured credentials or authorization",
                        status_code=status,
                        upstream_request_id=upstream_request_id,
                    )
                elif status == 404:
                    error = ProviderError(
                        "not_found",
                        "External material was not found",
                        status_code=status,
                        upstream_request_id=upstream_request_id,
                    )
                elif status == 429:
                    retry_after = _parse_retry_after(response.headers.get("retry-after"))
                    error = ProviderError(
                        "rate_limited",
                        "Provider rate limit reached",
                        status_code=status,
                        retry_after=retry_after,
                        retryable=True,
                        upstream_request_id=upstream_request_id,
                    )
                elif status >= 500:
                    error = ProviderError(
                        "upstream_error",
                        "Provider service is unavailable",
                        status_code=status,
                        retryable=True,
                        upstream_request_id=upstream_request_id,
                    )
                else:
                    error = ProviderError(
                        "request_error",
                        "Provider rejected the request",
                        status_code=status,
                        upstream_request_id=upstream_request_id,
                    )
            last_error = error
            if error is None or not error.retryable or attempt >= attempts - 1:
                raise error
            wait_seconds = (
                float(error.retry_after)
                if error.retry_after is not None
                else self.settings.external_api_retry_backoff_seconds * (2**attempt)
            )
            if wait_seconds > self.settings.external_api_max_retry_wait_seconds:
                raise error
            if wait_seconds > 0:
                time.sleep(wait_seconds)
        raise last_error or ProviderError("network_error", "Provider request failed")


def _parse_retry_after(value: str | None) -> int | None:
    if not value:
        return None
    try:
        parsed = int(value.strip())
    except ValueError:
        return None
    if parsed < 0:
        return None
    return min(parsed, 86400)


def build_providers(settings: Settings) -> dict[str, ExternalProvider]:
    from app.modules.external.digikey import DigiKeyProvider

    providers: dict[str, ExternalProvider] = {
        "digikey": DigiKeyProvider(settings),
    }
    return providers
