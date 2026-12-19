"""Read-only PartStow MCP server over Streamable HTTP using API Tokens."""

from __future__ import annotations

import asyncio
import json
import logging
import time
from collections import defaultdict, deque
from collections.abc import Awaitable, Callable
from contextvars import ContextVar
from dataclasses import dataclass
from functools import wraps
from typing import Any
from urllib.parse import urlsplit

import anyio
from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ToolAnnotations
from pydantic import BaseModel, Field
from starlette.datastructures import Headers

from app.core.config import Settings
from app.core.context import ServiceContext, get_request_id
from app.core.db import Database
from app.core.errors import AppError
from app.core.pagination import PageParams
from app.modules.attachment.service import AttachmentService
from app.modules.audit.service import record_audit
from app.modules.auth.service import AuthContext
from app.modules.auth.token_service import ApiTokenService
from app.modules.comparison.service import PartComparisonService
from app.modules.inventory.service import InventoryService
from app.modules.material.part_service import PartService
from app.modules.material.schemas import ParameterFilter
from app.modules.project.schemas import BomPlanRequest, BomPlanRootInput
from app.modules.project.service import ProjectService
from app.modules.purchase.service import PurchaseService
from app.modules.system.service import get_setting_value

logger = logging.getLogger("partstow.mcp")

MCP_SETTING_KEY = "mcp_server_config"
MCP_TOOL_ACTIONS = {"tool": "mcp.tool_call", "resource": "mcp.resource_read"}


@dataclass(frozen=True)
class McpRequestContext:
    raw_token: str
    initial_auth: AuthContext
    database: Database
    settings: Settings
    token_service: ApiTokenService


@dataclass(frozen=True)
class McpToolSpec:
    name: str
    description: str
    scope: str
    kind: str = "tool"


_MCP_REQUEST: ContextVar[McpRequestContext | None] = ContextVar(
    "partstow_mcp_request", default=None
)


class McpParameterFilter(BaseModel):
    key: str = Field(min_length=1, max_length=64, description="Local parameter definition key")
    min: str | None = Field(default=None, max_length=64, description="Minimum value")
    max: str | None = Field(default=None, max_length=64, description="Maximum value")
    unit: str | None = Field(default=None, max_length=32, description="Unit for min/max")


class McpBomPlanRoot(BaseModel):
    bom_version_id: str = Field(min_length=1, max_length=36)
    planned_quantity: int = Field(ge=1, le=2_147_483_647)


def mcp_is_enabled(database: Database, settings: Settings) -> bool:
    with database.session() as session:
        value = get_setting_value(session, MCP_SETTING_KEY, {})
    if isinstance(value, dict) and isinstance(value.get("enabled"), bool):
        return value["enabled"]
    return settings.mcp_enabled


def _page(page: int, page_size: int) -> PageParams:
    if page < 1:
        raise ValueError("page must be at least 1")
    if page_size < 1 or page_size > 50:
        raise ValueError("page_size must be between 1 and 50")
    return PageParams(page=page, page_size=page_size)


def _audit_call(
    ctx: McpRequestContext,
    *,
    actor_id: str,
    name: str,
    scope: str,
    kind: str,
    outcome: str,
    error_code: str | None,
) -> None:
    action = MCP_TOOL_ACTIONS.get(kind, "mcp.tool_call")

    def operation(session) -> None:  # type: ignore[no-untyped-def]
        record_audit(
            session,
            ServiceContext(actor_id=actor_id, request_id=get_request_id(), ip_address=None),
            action=action,
            target_type="mcp",
            target_id=name,
            summary=f"MCP {kind} {name}: {outcome}",
            result="success" if outcome == "success" else "failure",
            details={
                "kind": kind,
                "name": name,
                "scope": scope,
                "error_code": error_code,
            },
        )

    try:
        ctx.database.run_write(operation)
    except Exception:
        logger.warning(
            "mcp_audit_write_failed",
            extra={"mcp_name": name, "mcp_kind": kind, "actor_id": actor_id},
        )


def _guard(name: str, scope: str, kind: str = "tool"):
    def decorator(fn):  # type: ignore[no-untyped-def]
        @wraps(fn)
        def wrapper(*args, **kwargs):  # type: ignore[no-untyped-def]
            ctx = _MCP_REQUEST.get()
            if ctx is None:
                raise RuntimeError("MCP request context is unavailable")
            actor_id = ctx.initial_auth.user.id
            try:
                auth = ctx.token_service.resolve_authorization("Bearer " + ctx.raw_token)
                actor_id = auth.user.id
                if scope not in auth.token_scopes:
                    raise PermissionError(f"API token lacks required scope {scope!r} for {name}")
            except Exception as exc:
                code = getattr(exc, "code", "insufficient_scope")
                _audit_call(
                    ctx,
                    actor_id=actor_id,
                    name=name,
                    scope=scope,
                    kind=kind,
                    outcome="failure",
                    error_code=code,
                )
                raise
            try:
                result = fn(*args, **kwargs)
            except Exception as exc:
                code = getattr(exc, "code", type(exc).__name__)
                _audit_call(
                    ctx,
                    actor_id=actor_id,
                    name=name,
                    scope=scope,
                    kind=kind,
                    outcome="failure",
                    error_code=code,
                )
                raise
            _audit_call(
                ctx,
                actor_id=actor_id,
                name=name,
                scope=scope,
                kind=kind,
                outcome="success",
                error_code=None,
            )
            return result

        return wrapper

    return decorator


def _json_text(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, default=str, separators=(",", ":"))


class McpAuthMiddleware:
    """ASGI wrapper providing Bearer API Token authentication and limits."""

    def __init__(
        self,
        app: Callable[..., Awaitable[None]],
        *,
        token_service: ApiTokenService,
        database: Database,
        settings: Settings,
    ) -> None:
        self.app = app
        self.token_service = token_service
        self.database = database
        self.settings = settings
        self._rate: dict[str, deque[float]] = defaultdict(deque)
        self._semaphore = asyncio.Semaphore(settings.mcp_max_concurrency)

    @staticmethod
    async def _respond(
        send, status: int, payload: dict[str, Any], headers: list[tuple[bytes, bytes]] | None = None
    ) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        response_headers = [
            (b"content-type", b"application/json"),
            (b"content-length", str(len(body)).encode("ascii")),
            (b"cache-control", b"no-store"),
        ]
        if headers:
            response_headers.extend(headers)
        await send({"type": "http.response.start", "status": status, "headers": response_headers})
        await send({"type": "http.response.body", "body": body})

    async def _rate_limited(self, key: str) -> bool:
        now = time.monotonic()
        window = self._rate[key]
        while window and now - window[0] >= 60.0:
            window.popleft()
        if len(window) >= self.settings.mcp_rate_limit_per_minute:
            return True
        window.append(now)
        return False

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        headers = Headers(scope=scope)
        try:
            enabled = await anyio.to_thread.run_sync(mcp_is_enabled, self.database, self.settings)
        except Exception:
            await self._respond(send, 503, {"error": "mcp_unavailable"})
            return
        if not enabled:
            await self._respond(send, 404, {"error": "mcp_disabled"})
            return
        content_length = headers.get("content-length")
        if content_length is not None:
            try:
                if int(content_length) > self.settings.mcp_max_request_body_bytes:
                    await self._respond(send, 413, {"error": "payload_too_large"})
                    return
            except ValueError:
                await self._respond(send, 400, {"error": "invalid_content_length"})
                return
        authorization = headers.get("authorization") or ""
        pieces = authorization.split(None, 1)
        if len(pieces) != 2 or pieces[0].casefold() != "bearer" or not pieces[1].strip():
            await self._respond(
                send,
                401,
                {"error": "bearer_token_required"},
                [(b"www-authenticate", b'Bearer realm="PartStow MCP"')],
            )
            return
        raw_token = pieces[1].strip()
        try:
            auth = await anyio.to_thread.run_sync(
                self.token_service.resolve_authorization, "Bearer " + raw_token
            )
        except AppError as exc:
            await self._respond(
                send,
                401,
                {"error": exc.code},
                [(b"www-authenticate", b'Bearer realm="PartStow MCP"')],
            )
            return
        if auth.auth_method != "token":
            await self._respond(send, 401, {"error": "bearer_token_required"})
            return
        rate_key = auth.token_id or auth.user.id
        if await self._rate_limited(rate_key):
            await self._respond(send, 429, {"error": "rate_limit_exceeded"})
            return
        try:
            await asyncio.wait_for(self._semaphore.acquire(), timeout=5.0)
        except TimeoutError:
            await self._respond(send, 503, {"error": "mcp_busy"})
            return
        token = _MCP_REQUEST.set(
            McpRequestContext(
                raw_token=raw_token,
                initial_auth=auth,
                database=self.database,
                settings=self.settings,
                token_service=self.token_service,
            )
        )
        try:
            await self.app(scope, receive, send)
        finally:
            _MCP_REQUEST.reset(token)
            self._semaphore.release()


class McpAsgiProxy:
    """Stable ASGI entry point whose MCP runtime is recreated per app lifespan."""

    def __init__(self) -> None:
        self.target: Any | None = None

    def set_target(self, target: Any | None) -> None:
        self.target = target

    async def __call__(self, scope, receive, send) -> None:
        target = self.target
        if target is None:
            body = b'{"error":"mcp_unavailable"}'
            await send(
                {
                    "type": "http.response.start",
                    "status": 503,
                    "headers": [
                        (b"content-type", b"application/json"),
                        (b"content-length", str(len(body)).encode("ascii")),
                    ],
                }
            )
            await send({"type": "http.response.body", "body": body})
            return
        await target(scope, receive, send)


@dataclass(frozen=True)
class McpRuntime:
    server: FastMCP
    asgi_app: Any
    tools: list[dict[str, Any]]
    resources: list[dict[str, Any]]
    prompts: list[dict[str, Any]]


def build_mcp_runtime(
    *, database: Database, settings: Settings, token_service: ApiTokenService
) -> McpRuntime:
    parts = PartService(database)
    inventory = InventoryService(database)
    projects = ProjectService(database)
    purchases = PurchaseService(database)
    attachments = AttachmentService(database, settings)
    comparison = PartComparisonService(database, settings)

    base = urlsplit(settings.base_url)
    host = base.hostname or "localhost"
    transport_security = TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=list(
            {
                base.netloc,
                host,
                f"{host}:*",
                "localhost",
                "localhost:*",
                "127.0.0.1:*",
                "testserver",
                "testserver:*",
            }
        ),
        allowed_origins=[settings.base_url, "http://testserver"],
    )
    mcp = FastMCP(
        "PartStow",
        instructions=(
            "PartStow MCP is a read-only interface to self-hosted electronics inventory, "
            "BOM, shortage, and purchasing data. Authenticate with a PartStow API Token. "
            "All data comes from PartStow business services; never invent values. "
            "Use pagination and check scope errors carefully."
        ),
        streamable_http_path="/",
        stateless_http=True,
        json_response=True,
        max_request_body_size=settings.mcp_max_request_body_bytes,
        transport_security=transport_security,
    )
    tools_meta: list[dict[str, Any]] = []
    resources_meta: list[dict[str, Any]] = []
    prompts_meta: list[dict[str, Any]] = []

    def guarded_tool(name: str, scope: str, description: str):
        def decorator(fn):  # type: ignore[no-untyped-def]
            tools_meta.append(
                {"name": name, "description": description, "scope": scope, "read_only": True}
            )
            wrapped = _guard(name, scope, "tool")(fn)
            return mcp.tool(
                name=name,
                description=description,
                annotations=ToolAnnotations(
                    readOnlyHint=True,
                    destructiveHint=False,
                    idempotentHint=True,
                    openWorldHint=False,
                ),
            )(wrapped)

        return decorator

    def guarded_resource(uri: str, name: str, description: str, scope: str):
        def decorator(fn):  # type: ignore[no-untyped-def]
            resources_meta.append(
                {"uri": uri, "name": name, "description": description, "scope": scope}
            )
            wrapped = _guard(name, scope, "resource")(fn)
            return mcp.resource(uri=uri, name=name, description=description)(wrapped)

        return decorator

    def guarded_prompt(name: str, description: str):
        def decorator(fn):  # type: ignore[no-untyped-def]
            prompts_meta.append({"name": name, "description": description})
            return mcp.prompt(name=name, description=description)(fn)

        return decorator

    # ------------------------------------------------------------------ tools
    @guarded_tool(
        "search_parts",
        "materials:read",
        "Search parts with the same filters as the web UI. Returns a page of real PartStow "
        "part records.",
    )
    def search_parts(
        q: str | None = None,
        category_id: str | None = None,
        manufacturer_id: str | None = None,
        tag: str | None = None,
        package: str | None = None,
        status: str | None = None,
        stock_status: str | None = None,
        parameters: list[McpParameterFilter] | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> dict[str, Any]:
        filters = [
            ParameterFilter(
                key=item.key,
                min=item.min,
                max=item.max,
                unit=item.unit,
            )
            for item in (parameters or [])
        ]
        result = parts.list_parts(
            page=_page(page, page_size),
            q=q,
            category_id=category_id,
            manufacturer_id=manufacturer_id,
            tag=tag,
            package=package,
            status=status,
            stock_status_filter=stock_status,
            parameter_filters=filters or None,
        )
        return result.model_dump(mode="json")

    @guarded_tool(
        "get_part",
        "materials:read",
        "Get one part with parameters, availability, supplier parts and project references.",
    )
    def get_part(part_id: str) -> dict[str, Any]:
        return parts.get_part(part_id).model_dump(mode="json")

    @guarded_tool(
        "get_part_parameters",
        "materials:read",
        "Get all effective parameter definitions and current values for one part.",
    )
    def get_part_parameters(part_id: str) -> dict[str, Any]:
        part = parts.get_part(part_id)
        return {
            "part_id": part.id,
            "internal_code": part.internal_code,
            "parameters": [item.model_dump(mode="json") for item in part.parameters],
        }

    @guarded_tool(
        "compare_parts",
        "materials:read",
        "Deterministically compare 2-10 parts, including available stock and datasheet links.",
    )
    def compare_parts(part_ids: list[str]) -> dict[str, Any]:
        return comparison.compare(part_ids=part_ids).model_dump(mode="json")

    @guarded_tool(
        "get_alternative_parts",
        "materials:read",
        "List configured alternative parts for a part.",
    )
    def get_alternative_parts(part_id: str) -> dict[str, Any]:
        rows = parts.list_alternatives(part_id)
        return {"part_id": part_id, "alternatives": [row.model_dump(mode="json") for row in rows]}

    @guarded_tool(
        "get_datasheet_links",
        "attachments:read",
        "List datasheet/attachment links for a part.",
    )
    def get_datasheet_links(part_id: str) -> dict[str, Any]:
        rows = attachments.list_for_part(part_id)
        result = []
        for row in rows:
            if (
                row.kind == "link"
                or row.mime == "application/pdf"
                or (row.doc_type or "").casefold() in {"datasheet", "pdf", "manual"}
                or "datasheet" in row.title.casefold()
            ):
                result.append(
                    {
                        "id": row.id,
                        "title": row.title,
                        "kind": row.kind,
                        "url": row.url,
                        "filename": row.filename,
                        "mime": row.mime,
                        "doc_type": row.doc_type,
                        "size_bytes": row.size_bytes,
                        "previewable": row.previewable,
                        "state": row.state,
                    }
                )
        return {"part_id": part_id, "datasheets": result}

    @guarded_tool(
        "get_stock",
        "inventory:read",
        "List stock items with pagination, optionally filtered by part, location, lot or "
        "availability.",
    )
    def get_stock(
        part_id: str | None = None,
        location_id: str | None = None,
        lot_id: str | None = None,
        availability: str | None = None,
        include_zero: bool = True,
        page: int = 1,
        page_size: int = 20,
    ) -> dict[str, Any]:
        result = inventory.list_stock(
            page=_page(page, page_size),
            part_id=part_id,
            location_id=location_id,
            lot_id=lot_id,
            availability=availability,
            include_zero=include_zero,
        )
        return result.model_dump(mode="json")

    @guarded_tool(
        "get_stock_locations",
        "inventory:read",
        "List stock lots/locations for a part.",
    )
    def get_stock_locations(part_id: str, page: int = 1, page_size: int = 50) -> dict[str, Any]:
        result = inventory.list_stock(
            page=_page(page, page_size),
            part_id=part_id,
            include_zero=False,
        )
        return result.model_dump(mode="json")

    @guarded_tool(
        "get_low_stock_parts",
        "materials:read",
        "List parts by stock status; default is low_stock.",
    )
    def get_low_stock_parts(
        stock_status: str = "low_stock", page: int = 1, page_size: int = 20
    ) -> dict[str, Any]:
        result = parts.list_parts(
            page=_page(page, page_size),
            stock_status_filter=stock_status,
        )
        return result.model_dump(mode="json")

    @guarded_tool("list_projects", "projects:read", "List projects with pagination.")
    def list_projects(
        q: str | None = None,
        status: str | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> dict[str, Any]:
        result = projects.list_projects(page=_page(page, page_size), q=q, status=status)
        return result.model_dump(mode="json")

    @guarded_tool("get_project", "projects:read", "Get a project and its BOMs.")
    def get_project(project_id: str) -> dict[str, Any]:
        return projects.get_project(project_id).model_dump(mode="json")

    @guarded_tool("list_boms", "projects:read", "List BOMs and versions for a project.")
    def list_boms(project_id: str) -> dict[str, Any]:
        rows = projects.list_boms_for_project(project_id)
        return {"project_id": project_id, "boms": [row.model_dump(mode="json") for row in rows]}

    @guarded_tool(
        "get_bom",
        "projects:read",
        "Get a BOM and its versions, or a specific version when version is supplied.",
    )
    def get_bom(bom_id: str, version: str | None = None) -> dict[str, Any]:
        bom = projects.get_bom(bom_id)
        if version is not None:
            match = next((item for item in bom.versions if item.version == version), None)
            if match is None:
                raise ValueError("BOM version not found")
            return projects.get_version(match.id).model_dump(mode="json")
        return bom.model_dump(mode="json")

    @guarded_tool(
        "analyze_shortage",
        "projects:read",
        "Run the deterministic shortage calculation for a BOM version.",
    )
    def analyze_shortage(bom_version_id: str, planned_quantity: int = 1) -> dict[str, Any]:
        return projects.get_shortage(bom_version_id, planned_quantity).model_dump(mode="json")

    @guarded_tool(
        "compare_bom_versions",
        "projects:read",
        "Compare two BOM versions and return row changes plus exploded requirement impact.",
    )
    def compare_bom_versions(
        version_id: str,
        other_version_id: str,
        planned_quantity: int = 1,
    ) -> dict[str, Any]:
        return projects.get_version_diff(version_id, other_version_id, planned_quantity).model_dump(
            mode="json"
        )

    @guarded_tool(
        "get_bom_tree",
        "projects:read",
        "Get the multi-level BOM tree with fixed child versions and per-root quantities.",
    )
    def get_bom_tree(bom_version_id: str, planned_quantity: int | None = None) -> dict[str, Any]:
        return projects.get_tree(bom_version_id, planned_quantity).model_dump(mode="json")

    @guarded_tool(
        "explode_bom",
        "projects:read",
        "Explode effective leaf requirements and their complete source paths.",
    )
    def explode_bom(bom_version_id: str, planned_quantity: int = 1) -> dict[str, Any]:
        result = projects.get_shortage(bom_version_id, planned_quantity)
        return {
            "bom_version_id": result.bom_version_id,
            "planned_quantity": result.planned_quantity,
            "is_multi_level": result.is_multi_level,
            "calculated_at": result.calculated_at.isoformat(),
            "parts": [
                {
                    "part_id": part.part_id,
                    "internal_code": part.internal_code,
                    "name": part.name,
                    "base_unit": part.base_unit,
                    "quantity_scale": part.quantity_scale,
                    "requirement": part.requirement,
                    "designators": part.designators,
                    "sources": [source.model_dump(mode="json") for source in part.sources],
                }
                for part in result.parts
            ],
            "pending": [item.model_dump(mode="json") for item in result.pending],
            "excluded": [item.model_dump(mode="json") for item in result.excluded],
        }

    @guarded_tool(
        "get_bom_usage",
        "projects:read",
        "List parent BOM references for a BOM (or one version), including indirect parents.",
    )
    def get_bom_usage(
        bom_id: str,
        version_id: str | None = None,
        project_id: str | None = None,
        state: str | None = None,
        include_indirect: bool = True,
        page: int = 1,
        page_size: int = 20,
    ) -> dict[str, Any]:
        result = projects.sub_bom_where_used(
            bom_id,
            version_id=version_id,
            page=_page(page, page_size),
            project_id=project_id,
            state=state,
            include_indirect=include_indirect,
        )
        return result.model_dump(mode="json")

    @guarded_tool(
        "analyze_bom_plan",
        "projects:read",
        "Analyze a combined plan of one or more root BOM versions and planned quantities.",
    )
    def analyze_bom_plan(
        roots: list[McpBomPlanRoot],
        confirm_overlap: bool = False,
    ) -> dict[str, Any]:
        if not roots or len(roots) > 20:
            raise ValueError("roots must contain between 1 and 20 BOM plans")
        request = BomPlanRequest(
            roots=[
                BomPlanRootInput(
                    bom_version_id=root.bom_version_id,
                    planned_quantity=root.planned_quantity,
                )
                for root in roots
            ],
            confirm_overlap=confirm_overlap,
        )
        return projects.analyze_plan(request).model_dump(mode="json")

    @guarded_tool(
        "list_purchase_orders",
        "purchase:read",
        "List purchase orders with pagination and optional filters.",
    )
    def list_purchase_orders(
        q: str | None = None,
        state: str | None = None,
        supplier_id: str | None = None,
        part_id: str | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> dict[str, Any]:
        result = purchases.list_orders(
            page=_page(page, page_size),
            q=q,
            state=state,
            supplier_id=supplier_id,
            part_id=part_id,
        )
        return result.model_dump(mode="json")

    @guarded_tool(
        "get_incoming_stock",
        "purchase:read",
        "Get the in-transit quantity for a part.",
    )
    def get_incoming_stock(part_id: str) -> dict[str, Any]:
        part = parts.get_part(part_id)
        return {
            "part_id": part.id,
            "internal_code": part.internal_code,
            "mpn": part.mpn,
            "name": part.name,
            "in_transit": part.in_transit,
            "base_unit": part.base_unit,
            "quantity_scale": part.quantity_scale,
        }

    @guarded_tool(
        "get_part_usage",
        "materials:read",
        "List project/BOM where-used references for a part, including sub-BOM paths, DNP and "
        "designator context.",
    )
    def get_part_usage(part_id: str, include_subassemblies: bool = True) -> dict[str, Any]:
        part = parts.get_part(part_id)
        usage = projects.where_used(
            part.id,
            page=_page(1, 50),
            include_subassemblies=include_subassemblies,
        )
        return {
            "part_id": part.id,
            "internal_code": part.internal_code,
            "mpn": part.mpn,
            "project_references": [
                item.model_dump(mode="json") for item in part.project_references
            ],
            "include_subassemblies": include_subassemblies,
            "where_used_total": usage.total,
            "where_used": [item.model_dump(mode="json") for item in usage.items],
        }

    # ------------------------------------------------------------------ resources
    @guarded_resource(
        "partstow://parts/{part_id}",
        "part",
        "One part record with parameters, stock and references.",
        "materials:read",
    )
    def resource_part(part_id: str) -> str:
        return _json_text(parts.get_part(part_id).model_dump(mode="json"))

    @guarded_resource(
        "partstow://parts/{part_id}/parameters",
        "part_parameters",
        "Effective parameter definitions and current values.",
        "materials:read",
    )
    def resource_part_parameters(part_id: str) -> str:
        part = parts.get_part(part_id)
        return _json_text(
            {
                "part_id": part.id,
                "parameters": [item.model_dump(mode="json") for item in part.parameters],
            }
        )

    @guarded_resource(
        "partstow://parts/{part_id}/stock",
        "part_stock",
        "Stock items for one part.",
        "inventory:read",
    )
    def resource_part_stock(part_id: str) -> str:
        result = inventory.list_stock(page=_page(1, 100), part_id=part_id)
        return _json_text(result.model_dump(mode="json"))

    @guarded_resource(
        "partstow://projects/{project_id}",
        "project",
        "One project and its BOMs.",
        "projects:read",
    )
    def resource_project(project_id: str) -> str:
        return _json_text(projects.get_project(project_id).model_dump(mode="json"))

    @guarded_resource(
        "partstow://boms/{bom_id}/versions/{version}",
        "bom_version",
        "One BOM version.",
        "projects:read",
    )
    def resource_bom_version(bom_id: str, version: str) -> str:
        bom = projects.get_bom(bom_id)
        match = next((item for item in bom.versions if item.version == version), None)
        if match is None:
            raise ValueError("BOM version not found")
        return _json_text(projects.get_version(match.id).model_dump(mode="json"))

    @guarded_resource(
        "partstow://boms/{bom_id}/versions/{base}/diff/{other}",
        "bom_version_diff",
        "Difference between two versions of one BOM.",
        "projects:read",
    )
    def resource_bom_version_diff(bom_id: str, base: str, other: str) -> str:
        bom = projects.get_bom(bom_id)
        base_match = next((item for item in bom.versions if item.version == base), None)
        other_match = next((item for item in bom.versions if item.version == other), None)
        if base_match is None or other_match is None:
            raise ValueError("BOM version not found")
        return _json_text(
            projects.get_version_diff(base_match.id, other_match.id).model_dump(mode="json")
        )

    @guarded_resource(
        "partstow://boms/{bom_id}/versions/{version}/tree",
        "bom_version_tree",
        "Multi-level BOM tree for one fixed BOM version.",
        "projects:read",
    )
    def resource_bom_version_tree(bom_id: str, version: str) -> str:
        bom = projects.get_bom(bom_id)
        match = next((item for item in bom.versions if item.version == version), None)
        if match is None:
            raise ValueError("BOM version not found")
        return _json_text(projects.get_tree(match.id).model_dump(mode="json"))

    @guarded_resource(
        "partstow://boms/{bom_id}/usage",
        "bom_usage",
        "Parent BOM references for a BOM and its versions.",
        "projects:read",
    )
    def resource_bom_usage(bom_id: str) -> str:
        return _json_text(
            projects.sub_bom_where_used(bom_id, page=_page(1, 50)).model_dump(mode="json")
        )

    # ------------------------------------------------------------------ prompts
    @guarded_prompt(
        "compare_power_devices",
        "科研工作流：比较功率器件的耐压、导通电阻、封装与库存。",
    )
    def prompt_compare_power_devices(part_ids: str | None = None) -> str:
        target = f" Use these part ids: {part_ids}." if part_ids else ""
        return (
            "Use PartStow's compare_parts tool (not your own guesses) to compare the requested "
            "power devices." + target + " Show voltage, RDS(on), package, test conditions and "
            "availability. Explicitly distinguish guaranteed limits from typical/electrical values "
            "and report missing or incomparable parameters. Do not invent datasheet values."
        )

    @guarded_prompt(
        "analyze_project_shortage",
        "科研工作流：分析项目 BOM 的当前与预计缺料。",
    )
    def prompt_analyze_project_shortage(project_id: str | None = None) -> str:
        target = f" Project id: {project_id}." if project_id else ""
        return (
            "Use list_projects/list_boms/get_bom and analyze_shortage to analyze the project's BOM "
            "shortage."
            + target
            + " State the BOM version, planned quantity, realtime vs projected "
            "shortage, and unmatched BOM rows. Cite the tool values. Do not alter stock or BOMs."
        )

    @guarded_prompt(
        "find_alternative_stock",
        "科研工作流：查找替代型号与可用库存。",
    )
    def prompt_find_alternative_stock(part_id: str | None = None) -> str:
        target = f" Part id: {part_id}." if part_id else ""
        return (
            "Use get_part, get_alternative_parts, get_stock and compare_parts to find available "
            "alternatives." + target + " Clearly separate configured alternatives from unverified "
            "datasheet similarities, and report stock locations and in-transit quantities."
        )

    @guarded_prompt("review_bom", "科研工作流：审查 BOM 匹配、封装与参数。")
    def prompt_review_bom(bom_version_id: str | None = None) -> str:
        target = f" BOM version id: {bom_version_id}." if bom_version_id else ""
        return (
            "Retrieve the BOM version and its part details." + target + " Check unmatched rows, "
            "duplicate designators, package consistency and parameter completeness. Use only "
            "returned values and flag uncertainty; do not modify the BOM."
        )

    @guarded_prompt("procurement_progress_summary", "科研工作流：汇总采购订单与在途库存进度。")
    def prompt_procurement_progress_summary() -> str:
        return (
            "Use list_purchase_orders and get_incoming_stock to summarize ordered, partially "
            "received, received and cancelled orders, plus expected in-transit quantities. "
            "Do not infer prices, currencies, supplier lead times or delivery promises."
        )

    mcp_app = mcp.streamable_http_app()
    mcp_endpoint = mcp_app.routes[0].endpoint  # type: ignore[union-attr]
    wrapped_app = McpAuthMiddleware(
        mcp_endpoint, token_service=token_service, database=database, settings=settings
    )
    return McpRuntime(
        server=mcp,
        asgi_app=wrapped_app,
        tools=tools_meta,
        resources=resources_meta,
        prompts=prompts_meta,
    )
