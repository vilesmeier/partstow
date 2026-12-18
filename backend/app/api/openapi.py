"""OpenAPI metadata: authentication schemes, error envelope, and security notes."""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI
from fastapi.openapi.utils import get_openapi

API_DESCRIPTION = """
PartStow REST API. All endpoints are prefixed with `/api/v1`.

## Authentication

* **Browser session**: log in via `POST /auth/local/login`, then send the
  HTTP-only `partstow_session` cookie. Every `POST`/`PUT`/`PATCH`/`DELETE`
  request made with a session must include `X-CSRF-Token` (returned by login or
  `GET /auth/me`).
* **API token**: send `Authorization: Bearer <token>`. Tokens are created via
  `/api-tokens` (shown once), can be revoked or expire, and are limited by
  scopes. Tokens never replace RBAC: a request must satisfy both the token
  scope and the owning user's current permissions. Token requests do not need
  `X-CSRF-Token`. Tokens cannot access system administration, user, audit, or
  API token management endpoints. Tokens must not be placed in URLs.

## Permissions and scopes

Write endpoints require role permissions (`material.edit`, `inventory.write`,
`bom.write`, `purchase.write`, `system.admin`). API tokens additionally require
a matching scope such as `materials:read`, `inventory:write`, or
`projects:write`. `GET /meta` lists the available scopes.

## Conventions

* List endpoints accept `page` (from 1), `page_size` (1-100), and a restricted
  `sort` field (`field` or `-field`).
* Quantities and numeric parameters are decimal strings with an explicit unit;
  binary floating point is not accepted.
* Inventory writes and purchase receipts accept an optional `Idempotency-Key`
  header. Replaying the same key and body returns the original result; a
  different body with the same key returns `409 idempotency_conflict`.
* Part updates require the current `revision` and return `409` on conflict.
* Errors use `{code, message, details, request_id}`. Every response carries
  `X-Request-ID`.
* The external material API is optional. Provider errors are sanitized and
  never expose credentials; local material, inventory, BOM, purchase, and data
  operations remain available when providers are unavailable.
* AI features are optional and require server-managed AI provider credentials;
  users confirm what data is sent, AI output is schema-validated, and all part
  writes still go through existing business services. The MCP endpoint is a
  separate `/mcp` Streamable HTTP entry that uses API Token Bearer
  authentication and exposes read-only tools, resources, and prompts.
* Outbound webhooks use a transactional outbox, HMAC-SHA256 signatures, and
  asynchronous retries. Subscription secrets are write-only through the API.
"""

API_TAGS: list[dict[str, str]] = [
    {"name": "system", "description": "Health, metadata, system status, users, audit"},
    {"name": "auth", "description": "Local login, OIDC, session, password"},
    {"name": "api-tokens", "description": "Programmatic API token lifecycle"},
    {"name": "categories", "description": "Category tree and parameter templates"},
    {"name": "parts", "description": "Parts, tags, bulk editing, external sources"},
    {"name": "directory", "description": "Manufacturers and suppliers"},
    {"name": "inventory", "description": "Locations, lots, stock, movements"},
    {"name": "attachments", "description": "Local files and external links"},
    {"name": "imports", "description": "CSV/XLSX import jobs and exports"},
    {"name": "projects", "description": "Projects, BOMs, versions, shortage analysis"},
    {"name": "purchase", "description": "Purchase requests, orders, and receipts"},
    {"name": "search", "description": "Global search and dashboard"},
    {"name": "external", "description": "External material providers and candidates"},
    {
        "name": "ai",
        "description": (
            "Optional AI provider, part candidates, datasheet extraction, search and comparison"
        ),
    },
    {"name": "comparison", "description": "Deterministic part comparison"},
    {
        "name": "webhooks",
        "description": "Outbound webhook subscriptions, delivery history and test delivery",
    },
    {"name": "mcp", "description": "Read-only MCP service administration and audit"},
]

PUBLIC_PATHS = {
    "/api/v1/health/live",
    "/api/v1/health/ready",
    "/api/v1/meta",
    "/api/v1/auth/local/login",
    "/api/v1/auth/oidc/start",
    "/api/v1/auth/oidc/callback",
}

_UNSAFE_METHODS = {"post", "put", "patch", "delete"}
_HTTP_METHODS = {"get", "post", "put", "patch", "delete", "head", "options"}
_ERROR_REF = {"$ref": "#/components/schemas/ErrorEnvelope"}


def _error_response(description: str) -> dict[str, Any]:
    return {
        "description": description,
        "content": {"application/json": {"schema": _ERROR_REF}},
    }


def install_openapi(app: FastAPI) -> None:
    def custom_openapi() -> dict[str, Any]:
        if app.openapi_schema:
            return app.openapi_schema
        schema = get_openapi(
            title=app.title,
            version=app.version,
            description=app.description,
            routes=app.routes,
            tags=API_TAGS,
        )
        components = schema.setdefault("components", {})
        components.setdefault("securitySchemes", {}).update(
            {
                "SessionAuth": {
                    "type": "apiKey",
                    "in": "cookie",
                    "name": "partstow_session",
                    "description": (
                        "Browser session cookie. Unsafe methods also require the "
                        "X-CSRF-Token header."
                    ),
                },
                "BearerAuth": {
                    "type": "http",
                    "scheme": "bearer",
                    "bearerFormat": "PartStow API token",
                    "description": (
                        "Authorization: Bearer <API token>. Created from /api-tokens; "
                        "scoped and subject to the owning user's RBAC permissions."
                    ),
                },
            }
        )
        components.setdefault("schemas", {})["ErrorEnvelope"] = {
            "type": "object",
            "properties": {
                "code": {"type": "string"},
                "message": {"type": "string"},
                "details": {},
                "request_id": {"type": ["string", "null"]},
            },
            "required": ["code", "message", "request_id"],
        }
        for path, methods in schema.get("paths", {}).items():
            for method, operation in methods.items():
                if method not in _HTTP_METHODS or not isinstance(operation, dict):
                    continue
                public = path in PUBLIC_PATHS
                if not public:
                    operation["security"] = [{"SessionAuth": []}, {"BearerAuth": []}]
                    responses = operation.setdefault("responses", {})
                    responses.setdefault("401", _error_response("Not authenticated"))
                    responses.setdefault(
                        "403",
                        _error_response("Permission or token scope denied, CSRF validation failed"),
                    )
                    if method in _UNSAFE_METHODS:
                        parameters = operation.setdefault("parameters", [])
                        if not any(
                            parameter.get("name") == "X-CSRF-Token"
                            for parameter in parameters
                            if isinstance(parameter, dict)
                        ):
                            parameters.append(
                                {
                                    "name": "X-CSRF-Token",
                                    "in": "header",
                                    "required": False,
                                    "schema": {"type": "string"},
                                    "description": (
                                        "Required for session-authenticated unsafe requests; "
                                        "not required for Bearer API tokens."
                                    ),
                                }
                            )
                operation.setdefault("responses", {}).setdefault(
                    "default", _error_response("Error envelope with request_id")
                )
        app.openapi_schema = schema
        return schema

    app.openapi = custom_openapi  # type: ignore[method-assign]
