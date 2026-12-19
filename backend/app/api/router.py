from __future__ import annotations

from fastapi import APIRouter

from app.modules.ai.router import router as ai_router
from app.modules.attachment.router import (
    download_router as attachment_download_router,
)
from app.modules.attachment.router import (
    read_router as attachment_read_router,
)
from app.modules.attachment.router import (
    write_router as attachment_write_router,
)
from app.modules.auth.router import (
    protected_router as auth_protected_router,
)
from app.modules.auth.router import (
    public_router as auth_public_router,
)
from app.modules.auth.token_router import router as api_token_router
from app.modules.category.router import (
    read_router as category_read_router,
)
from app.modules.category.router import (
    write_router as category_write_router,
)
from app.modules.comparison.router import router as comparison_router
from app.modules.external.router import (
    admin_router as external_admin_router,
)
from app.modules.external.router import (
    read_router as external_read_router,
)
from app.modules.external.router import (
    write_router as external_write_router,
)
from app.modules.import_export.router import (
    router as import_export_router,
)
from app.modules.inventory.router import (
    inventory_write,
    location_write,
    lot_write,
)
from app.modules.inventory.router import (
    read_router as inventory_read_router,
)
from app.modules.material.router import (
    manufacturer_read,
    manufacturer_write,
    part_read,
    part_write,
    supplier_read,
    supplier_write,
    tag_read,
)
from app.modules.mcp.router import router as mcp_router
from app.modules.project.router import (
    bom_read,
    bom_version_purchase_write,
    bom_version_read,
    bom_version_write,
    bom_write,
    part_usage_read,
    project_read,
    project_write,
    shortage_plan_read,
)
from app.modules.purchase.router import (
    purchase_order_read,
    purchase_order_write,
    purchase_request_read,
    purchase_request_write,
)
from app.modules.report.router import router as report_router
from app.modules.system.router import (
    admin_router as system_admin_router,
)
from app.modules.system.router import (
    public_router as system_public_router,
)
from app.modules.webhook.router import router as webhook_router

api_router = APIRouter(prefix="/api/v1")

for router in (
    system_public_router,
    auth_public_router,
    auth_protected_router,
    api_token_router,
    system_admin_router,
    external_admin_router,
    external_read_router,
    external_write_router,
    category_read_router,
    category_write_router,
    part_read,
    part_write,
    tag_read,
    manufacturer_read,
    manufacturer_write,
    supplier_read,
    supplier_write,
    inventory_read_router,
    location_write,
    lot_write,
    inventory_write,
    attachment_read_router,
    attachment_write_router,
    attachment_download_router,
    import_export_router,
    project_read,
    project_write,
    bom_read,
    bom_write,
    bom_version_read,
    bom_version_purchase_write,
    bom_version_write,
    part_usage_read,
    shortage_plan_read,
    purchase_request_read,
    purchase_request_write,
    purchase_order_read,
    purchase_order_write,
    report_router,
    ai_router,
    comparison_router,
    webhook_router,
    mcp_router,
):
    api_router.include_router(router)
