"""API token scopes and the mapping between sessions, tokens, and permissions.

Scopes never replace RBAC. An API token request must satisfy both the token's
scopes and the current role permissions of the owning user. Scope checks are
performed centrally from the request method/path (read/write family) plus the
permission dependency for write endpoints.
"""

from __future__ import annotations

from collections.abc import Iterable

from app.modules.auth.permissions import (
    PERMISSION_BOM_WRITE,
    PERMISSION_INVENTORY_WRITE,
    PERMISSION_MATERIAL_EDIT,
    PERMISSION_PURCHASE_WRITE,
    PERMISSION_SYSTEM_ADMIN,
)

SCOPE_MATERIALS_READ = "materials:read"
SCOPE_MATERIALS_WRITE = "materials:write"
SCOPE_INVENTORY_READ = "inventory:read"
SCOPE_INVENTORY_WRITE = "inventory:write"
SCOPE_PROJECTS_READ = "projects:read"
SCOPE_PROJECTS_WRITE = "projects:write"
SCOPE_PURCHASE_READ = "purchase:read"
SCOPE_PURCHASE_WRITE = "purchase:write"
SCOPE_ATTACHMENTS_READ = "attachments:read"
SCOPE_ATTACHMENTS_WRITE = "attachments:write"
SCOPE_DATA_IMPORT = "data:import"
SCOPE_DATA_EXPORT = "data:export"

# Ordered mapping used for API metadata and the token management UI.
API_SCOPE_DESCRIPTIONS: dict[str, str] = {
    SCOPE_MATERIALS_READ: "读取物料、分类、参数模板、制造商、供应商与标签",
    SCOPE_MATERIALS_WRITE: "创建和修改物料、分类、参数模板、制造商与供应商",
    SCOPE_INVENTORY_READ: "读取库位、批次、库存结存与库存流水",
    SCOPE_INVENTORY_WRITE: "执行入库、出库、移库、盘点、冲销、库位/批次维护",
    SCOPE_PROJECTS_READ: "读取项目、BOM、缺料分析",
    SCOPE_PROJECTS_WRITE: "创建和修改项目、BOM 版本、BOM 行与发布",
    SCOPE_PURCHASE_READ: "读取采购需求、采购订单、收货与在途信息",
    SCOPE_PURCHASE_WRITE: "创建和修改采购需求、订单、确认、取消、关闭、收货",
    SCOPE_ATTACHMENTS_READ: "读取附件列表、下载和预览",
    SCOPE_ATTACHMENTS_WRITE: "上传附件、创建外部链接、删除附件关联",
    SCOPE_DATA_IMPORT: "预览和提交 CSV/XLSX 导入任务",
    SCOPE_DATA_EXPORT: "导出物料、库存、流水、BOM、缺料与采购数据",
}

API_SCOPES: tuple[str, ...] = tuple(API_SCOPE_DESCRIPTIONS)

READ_SCOPES: frozenset[str] = frozenset(
    {
        SCOPE_MATERIALS_READ,
        SCOPE_INVENTORY_READ,
        SCOPE_PROJECTS_READ,
        SCOPE_PURCHASE_READ,
        SCOPE_ATTACHMENTS_READ,
    }
)

# A token can only exercise a write permission if it also carries at least one
# of these scopes. The endpoint families are additionally guarded by the path
# scope rules below so that, for example, an attachments token cannot edit
# arbitrary parts.
PERMISSION_TOKEN_SCOPES: dict[str, frozenset[str]] = {
    PERMISSION_MATERIAL_EDIT: frozenset({SCOPE_MATERIALS_WRITE, SCOPE_ATTACHMENTS_WRITE}),
    PERMISSION_INVENTORY_WRITE: frozenset({SCOPE_INVENTORY_WRITE}),
    PERMISSION_BOM_WRITE: frozenset({SCOPE_PROJECTS_WRITE}),
    PERMISSION_PURCHASE_WRITE: frozenset({SCOPE_PURCHASE_WRITE}),
    PERMISSION_SYSTEM_ADMIN: frozenset(),
}

_ANY_READ = frozenset(
    {
        SCOPE_MATERIALS_READ,
        SCOPE_INVENTORY_READ,
        SCOPE_PROJECTS_READ,
        SCOPE_PURCHASE_READ,
    }
)


def scopes_grantable_for_permissions(permissions: Iterable[str]) -> frozenset[str]:
    """Scopes a user may request for a new token without exceeding their roles."""
    permission_set = set(permissions)
    allowed: set[str] = set(READ_SCOPES)
    allowed.add(SCOPE_DATA_EXPORT)
    if permission_set & {
        PERMISSION_MATERIAL_EDIT,
        PERMISSION_INVENTORY_WRITE,
        PERMISSION_BOM_WRITE,
    }:
        allowed.add(SCOPE_DATA_IMPORT)
    for permission, scopes in PERMISSION_TOKEN_SCOPES.items():
        if permission in permission_set:
            allowed.update(scopes)
    return frozenset(allowed)


def token_can_use_permission(token_scopes: frozenset[str], permission: str) -> bool:
    acceptable = PERMISSION_TOKEN_SCOPES.get(permission)
    if not acceptable:
        return False
    return bool(token_scopes & acceptable)


def required_token_scopes(method: str, path: str) -> frozenset[str] | None:
    """Return acceptable scopes for a token request.

    ``None`` means token authentication is not allowed for this endpoint at
    all (system administration, token management, session management and the
    authentication flow). An empty frozenset means any valid token may call
    the endpoint (only ``GET /auth/me``).
    """
    clean_path = path.split("?", 1)[0]
    if clean_path.startswith("/api/v1"):
        clean_path = clean_path[len("/api/v1") :] or "/"
    if len(clean_path) > 1:
        clean_path = clean_path.rstrip("/")
    method = method.upper()
    is_read = method == "GET"
    segments = [segment for segment in clean_path.strip("/").split("/") if segment]
    if not segments:
        return None
    head = segments[0]

    if head == "auth":
        if clean_path == "/auth/me" and is_read:
            return frozenset()
        return None
    if head in {"settings", "users", "audit-logs", "api-tokens"}:
        return None
    if head in {"webhooks", "mcp"}:
        return None
    if head == "compare":
        return frozenset({SCOPE_MATERIALS_READ})
    if head == "ai":
        if len(segments) >= 2 and segments[1] in {"config", "providers"}:
            return None
        if len(segments) >= 2 and segments[1] == "search":
            return _ANY_READ
        if len(segments) >= 2 and segments[1] == "compare-summary":
            return frozenset({SCOPE_MATERIALS_READ})
        if len(segments) >= 2 and segments[1] in {
            "bom-diff-summary",
            "bom-shortage-summary",
        }:
            return frozenset({SCOPE_PROJECTS_READ})
        if len(segments) >= 2 and segments[1] == "import-summary":
            return frozenset({SCOPE_DATA_IMPORT})
        if len(segments) >= 2 and segments[1] == "bom-item-candidates":
            return frozenset({SCOPE_PROJECTS_WRITE})
        if is_read:
            return frozenset({SCOPE_MATERIALS_READ})
        return frozenset({SCOPE_MATERIALS_WRITE})
    if head == "external":
        if len(segments) >= 2 and segments[1] == "providers":
            # GET /external/providers feeds the search UI; updates and tests
            # are system-administration endpoints.
            if is_read:
                return frozenset({SCOPE_MATERIALS_READ})
            return None
        if len(segments) >= 2 and segments[1] in {"compare", "map"}:
            return frozenset({SCOPE_MATERIALS_READ})
        if len(segments) >= 2 and segments[1] in {"apply", "parts"}:
            return frozenset({SCOPE_MATERIALS_WRITE})
        return frozenset({SCOPE_MATERIALS_READ}) if is_read else frozenset({SCOPE_MATERIALS_WRITE})
    if head == "parts":
        if len(segments) >= 3 and segments[2] == "attachments":
            return (
                frozenset({SCOPE_ATTACHMENTS_READ})
                if is_read
                else frozenset({SCOPE_ATTACHMENTS_WRITE})
            )
        return frozenset({SCOPE_MATERIALS_READ}) if is_read else frozenset({SCOPE_MATERIALS_WRITE})
    if head == "attachments":
        return (
            frozenset({SCOPE_ATTACHMENTS_READ}) if is_read else frozenset({SCOPE_ATTACHMENTS_WRITE})
        )
    if head in {"categories", "manufacturers", "suppliers", "tags", "search"}:
        return frozenset({SCOPE_MATERIALS_READ}) if is_read else frozenset({SCOPE_MATERIALS_WRITE})
    if head == "dashboard":
        return _ANY_READ if is_read else None
    if head in {"locations", "lots"}:
        if is_read:
            return frozenset({SCOPE_MATERIALS_READ, SCOPE_INVENTORY_READ})
        # Location/lot maintenance requires the material.edit permission and
        # therefore uses the materials scope family.
        return frozenset({SCOPE_MATERIALS_WRITE})
    if head in {"stock", "movements", "inventory"}:
        return frozenset({SCOPE_INVENTORY_READ}) if is_read else frozenset({SCOPE_INVENTORY_WRITE})
    if head in {"projects", "boms", "bom-versions"}:
        return frozenset({SCOPE_PROJECTS_READ}) if is_read else frozenset({SCOPE_PROJECTS_WRITE})
    if head == "shortage-plans":
        return frozenset({SCOPE_PROJECTS_READ})
    if head == "import-templates":
        return frozenset({SCOPE_DATA_IMPORT})
    if head in {"purchase-requests", "purchase-orders"}:
        return frozenset({SCOPE_PURCHASE_READ}) if is_read else frozenset({SCOPE_PURCHASE_WRITE})
    if head == "imports":
        return frozenset({SCOPE_DATA_IMPORT})
    if head == "exports":
        return frozenset({SCOPE_DATA_EXPORT})
    return None


_EXPORT_RESOURCE_SCOPES: dict[str, str] = {
    "parts": SCOPE_MATERIALS_READ,
    "stock": SCOPE_INVENTORY_READ,
    "movements": SCOPE_INVENTORY_READ,
    "bom": SCOPE_PROJECTS_READ,
    "bom-exploded": SCOPE_PROJECTS_READ,
    "bom-hierarchy": SCOPE_PROJECTS_READ,
    "bom-aggregate": SCOPE_PROJECTS_READ,
    "bom-diff": SCOPE_PROJECTS_READ,
    "where-used": SCOPE_MATERIALS_READ,
    "shortage": SCOPE_PROJECTS_READ,
    "purchase-orders": SCOPE_PURCHASE_READ,
    "purchase-requests": SCOPE_PURCHASE_READ,
}

_DASHBOARD_SCOPES = frozenset(
    {
        SCOPE_MATERIALS_READ,
        SCOPE_INVENTORY_READ,
        SCOPE_PROJECTS_READ,
        SCOPE_PURCHASE_READ,
    }
)


def additional_required_token_scopes(method: str, path: str) -> frozenset[str]:
    """Scopes that a token must hold *in addition* to the path family scope.

    Exports are guarded by ``data:export`` plus the read scope of the exported
    resource; the dashboard aggregates four domains and therefore requires all
    four read scopes. This keeps a narrow token from reading unrelated domains
    through aggregate or export endpoints.
    """
    clean_path = path.split("?", 1)[0]
    if clean_path.startswith("/api/v1"):
        clean_path = clean_path[len("/api/v1") :] or "/"
    if len(clean_path) > 1:
        clean_path = clean_path.rstrip("/")
    segments = [segment for segment in clean_path.strip("/").split("/") if segment]
    if not segments:
        return frozenset()
    if (
        segments[0] == "ai"
        and len(segments) >= 2
        and segments[1] in {"jobs", "datasheets", "extractions", "part-candidates"}
    ):
        return frozenset({SCOPE_ATTACHMENTS_READ})
    if method.upper() != "GET":
        return frozenset()
    if segments[0] == "dashboard":
        return _DASHBOARD_SCOPES
    if segments[0] == "exports" and len(segments) >= 2:
        resource_scope = _EXPORT_RESOURCE_SCOPES.get(segments[1])
        return frozenset({resource_scope}) if resource_scope else frozenset()
    return frozenset()
