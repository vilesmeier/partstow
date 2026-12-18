"""Webhook target validation and HTTP delivery with HMAC signatures."""

from __future__ import annotations

import hashlib
import hmac
import ipaddress
import json
import socket
import time
from dataclasses import dataclass
from urllib.parse import urlsplit

import httpx

from app.core.config import Settings
from app.core.errors import DomainValidationError

SIGNATURE_HEADER = "X-PartStow-Signature"
TIMESTAMP_HEADER = "X-PartStow-Timestamp"
EVENT_ID_HEADER = "X-PartStow-Event-Id"
EVENT_TYPE_HEADER = "X-PartStow-Event-Type"
SIGNATURE_VERSION = "sha256"


@dataclass(frozen=True)
class DeliveryResult:
    ok: bool
    status_code: int | None
    error: str | None
    retryable: bool
    latency_ms: int


def _is_disallowed_ip(address: str) -> bool:
    try:
        ip = ipaddress.ip_address(address.split("%", 1)[0])
    except ValueError:
        return True
    return bool(
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
        or getattr(ip, "is_site_local", False)
    )


def validate_webhook_url(url: str, settings: Settings) -> str:
    cleaned = (url or "").strip()
    if not cleaned or len(cleaned) > 2048:
        raise DomainValidationError(
            "Webhook URL must be 1-2048 characters", code="invalid_webhook_url"
        )
    parsed = urlsplit(cleaned)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise DomainValidationError(
            "Webhook URL must use http or https with a host", code="invalid_webhook_url"
        )
    if parsed.username or parsed.password:
        raise DomainValidationError(
            "Webhook URL must not embed credentials", code="invalid_webhook_url"
        )
    if parsed.fragment:
        raise DomainValidationError(
            "Webhook URL must not contain a fragment", code="invalid_webhook_url"
        )
    try:
        port = parsed.port or (443 if parsed.scheme == "https" else 80)
    except ValueError as exc:
        raise DomainValidationError(
            "Webhook URL has an invalid port", code="invalid_webhook_url"
        ) from exc
    if port not in settings.webhook_allowed_ports_set:
        raise DomainValidationError(
            "Webhook URL port is not allowed by PARTSTOW_WEBHOOK_ALLOWED_PORTS",
            code="webhook_target_not_allowed",
            details={"port": port},
        )
    host = parsed.hostname.lower().rstrip(".")
    if host in settings.webhook_allowed_hosts_list:
        return cleaned
    try:
        addresses = {info[4][0] for info in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)}
    except OSError as exc:
        raise DomainValidationError(
            "Webhook target host could not be resolved",
            code="webhook_target_unresolved",
        ) from exc
    if not addresses:
        raise DomainValidationError(
            "Webhook target host could not be resolved", code="webhook_target_unresolved"
        )
    if any(_is_disallowed_ip(address) for address in addresses):
        raise DomainValidationError(
            "Webhook target resolves to a private or reserved network address; "
            "configure PARTSTOW_WEBHOOK_ALLOWED_HOSTS only for explicitly trusted internal targets",
            code="webhook_target_not_allowed",
        )
    return cleaned


def _signature(secret: str, timestamp: str, body: bytes) -> str:
    digest = hmac.new(
        secret.encode("utf-8"),
        timestamp.encode("ascii") + b"." + body,
        hashlib.sha256,
    ).hexdigest()
    return f"{SIGNATURE_VERSION}={digest}"


def send_webhook(
    settings: Settings,
    *,
    url: str,
    secret: str,
    payload: dict,
    timeout_seconds: float,
    transport: httpx.BaseTransport | None = None,
) -> DeliveryResult:
    started = time.perf_counter()
    try:
        safe_url = validate_webhook_url(url, settings)
    except DomainValidationError as exc:
        return DeliveryResult(
            ok=False,
            status_code=None,
            error=exc.code,
            retryable=False,
            latency_ms=round((time.perf_counter() - started) * 1000),
        )
    body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if len(body) > 256 * 1024:
        return DeliveryResult(
            ok=False,
            status_code=None,
            error="payload_too_large",
            retryable=False,
            latency_ms=round((time.perf_counter() - started) * 1000),
        )
    timestamp = str(int(time.time()))
    headers = {
        "Content-Type": "application/json",
        "User-Agent": "PartStow-Webhook/1.1",
        "Accept": "application/json",
        EVENT_ID_HEADER: str(payload.get("event_id") or ""),
        EVENT_TYPE_HEADER: str(payload.get("event_type") or ""),
        TIMESTAMP_HEADER: timestamp,
        SIGNATURE_HEADER: _signature(secret, timestamp, body),
    }
    timeout = httpx.Timeout(timeout_seconds, connect=min(timeout_seconds, 5.0))
    try:
        with httpx.Client(
            timeout=timeout,
            follow_redirects=False,
            transport=transport,
        ) as client:
            with client.stream("POST", safe_url, content=body, headers=headers) as response:
                status = response.status_code
    except httpx.TimeoutException:
        return DeliveryResult(
            ok=False,
            status_code=None,
            error="timeout",
            retryable=True,
            latency_ms=round((time.perf_counter() - started) * 1000),
        )
    except httpx.HTTPError:
        return DeliveryResult(
            ok=False,
            status_code=None,
            error="network_error",
            retryable=True,
            latency_ms=round((time.perf_counter() - started) * 1000),
        )
    latency_ms = round((time.perf_counter() - started) * 1000)
    if 200 <= status < 300:
        return DeliveryResult(
            ok=True, status_code=status, error=None, retryable=False, latency_ms=latency_ms
        )
    if 300 <= status < 400:
        return DeliveryResult(
            ok=False,
            status_code=status,
            error="redirect_not_allowed",
            retryable=False,
            latency_ms=latency_ms,
        )
    retryable = status >= 500 or status in {408, 429}
    return DeliveryResult(
        ok=False,
        status_code=status,
        error=f"http_{status}",
        retryable=retryable,
        latency_ms=latency_ms,
    )
