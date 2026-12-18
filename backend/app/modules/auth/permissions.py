"""Role-to-permission matrix. Keep this the single server-side authority."""

from __future__ import annotations

from app.modules.auth.models import (
    ROLE_ADMIN,
    ROLE_EDITOR,
    ROLE_OPERATOR,
    ROLE_VIEWER,
)

PERMISSION_MATERIAL_EDIT = "material.edit"
PERMISSION_INVENTORY_WRITE = "inventory.write"
PERMISSION_BOM_WRITE = "bom.write"
PERMISSION_PURCHASE_WRITE = "purchase.write"
PERMISSION_SYSTEM_ADMIN = "system.admin"

ROLE_PERMISSIONS: dict[str, frozenset[str]] = {
    ROLE_ADMIN: frozenset(
        {
            PERMISSION_MATERIAL_EDIT,
            PERMISSION_INVENTORY_WRITE,
            PERMISSION_BOM_WRITE,
            PERMISSION_PURCHASE_WRITE,
            PERMISSION_SYSTEM_ADMIN,
        }
    ),
    ROLE_EDITOR: frozenset(
        {
            PERMISSION_MATERIAL_EDIT,
            PERMISSION_INVENTORY_WRITE,
            PERMISSION_BOM_WRITE,
            PERMISSION_PURCHASE_WRITE,
        }
    ),
    ROLE_OPERATOR: frozenset({PERMISSION_INVENTORY_WRITE}),
    ROLE_VIEWER: frozenset(),
}

ROLE_DESCRIPTIONS = {
    ROLE_ADMIN: "Full access including system administration",
    ROLE_EDITOR: "Maintain parts, parameters, inventory, BOMs, purchasing, and data",
    ROLE_OPERATOR: "View data and perform inventory transactions",
    ROLE_VIEWER: "Read-only access",
}

ROLE_RANK = {ROLE_ADMIN: 4, ROLE_EDITOR: 3, ROLE_OPERATOR: 2, ROLE_VIEWER: 1}


def permissions_for_roles(roles: list[str] | tuple[str, ...]) -> frozenset[str]:
    permissions: set[str] = set()
    for role in roles:
        permissions.update(ROLE_PERMISSIONS.get(role, frozenset()))
    return frozenset(permissions)
