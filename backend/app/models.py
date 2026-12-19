"""Aggregate model imports used by Alembic and services."""

from app.modules.ai.models import AiExtractionCandidate, AiJob
from app.modules.attachment.models import Attachment, PartAttachment
from app.modules.audit.models import AuditLog
from app.modules.auth.models import (
    ApiToken,
    OidcState,
    Role,
    User,
    UserIdentity,
    UserSession,
    user_roles,
)
from app.modules.category.models import (
    Category,
    ParameterDefinition,
    ParameterValue,
)
from app.modules.external.models import ExternalDataRecord
from app.modules.import_export.models import ImportJob, ImportTemplate
from app.modules.inventory.models import (
    Location,
    StockItem,
    StockLot,
    StockMovement,
)
from app.modules.material.models import (
    AlternativePart,
    Manufacturer,
    Part,
    Supplier,
    SupplierPart,
    Tag,
    part_tags,
)
from app.modules.project.models import Bom, BomItem, BomVersion, Project
from app.modules.purchase.models import (
    PurchaseAllocation,
    PurchaseItem,
    PurchaseOrder,
    PurchaseRequest,
    Receipt,
    ReceiptItem,
)
from app.modules.system.models import AppSetting, CodeSequence, IdempotencyKey
from app.modules.webhook.models import (
    WebhookDelivery,
    WebhookEvent,
    WebhookSubscription,
)

__all__ = [
    "AiExtractionCandidate",
    "AiJob",
    "AppSetting",
    "AlternativePart",
    "ApiToken",
    "Attachment",
    "AuditLog",
    "Bom",
    "BomItem",
    "BomVersion",
    "Category",
    "CodeSequence",
    "ExternalDataRecord",
    "ImportJob",
    "ImportTemplate",
    "IdempotencyKey",
    "Location",
    "Manufacturer",
    "OidcState",
    "ParameterDefinition",
    "ParameterValue",
    "Part",
    "PartAttachment",
    "Project",
    "PurchaseAllocation",
    "PurchaseItem",
    "PurchaseOrder",
    "PurchaseRequest",
    "Receipt",
    "ReceiptItem",
    "Role",
    "StockItem",
    "StockLot",
    "StockMovement",
    "Supplier",
    "SupplierPart",
    "Tag",
    "User",
    "UserIdentity",
    "UserSession",
    "WebhookDelivery",
    "WebhookEvent",
    "WebhookSubscription",
    "part_tags",
    "user_roles",
]
