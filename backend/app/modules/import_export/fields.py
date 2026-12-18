"""Import target fields and human-friendly header aliases."""

from __future__ import annotations

from typing import Final

PARTS_FIELDS: Final = {
    "internal_code",
    "name",
    "category_code",
    "manufacturer",
    "mpn",
    "package",
    "description",
    "base_unit",
    "quantity_scale",
    "min_stock",
    "tags",
    "status",
}
PARTS_UPDATE_FIELDS: Final = {
    "name",
    "manufacturer",
    "mpn",
    "package",
    "description",
    "min_stock",
    "tags",
    "status",
}
PARTS_REQUIRED_CREATE: Final = ("name", "category_code", "base_unit")
OPENING_STOCK_FIELDS: Final = {
    "internal_code",
    "location_code",
    "lot_code",
    "quantity",
    "external_lot",
    "source",
    "received_at",
    "mfg_date",
    "expiry_date",
    "note",
    "reason",
}
OPENING_STOCK_REQUIRED: Final = ("internal_code", "location_code", "lot_code", "quantity")
BOM_FIELDS: Final = {
    "internal_code",
    "mpn",
    "manufacturer",
    "name",
    "package",
    "designators",
    "quantity",
    "unit",
}
BOM_REQUIRED: Final = ("quantity",)
BOM_IDENTIFIER_FIELDS: Final = {
    "internal_code",
    "mpn",
    "name",
    "designators",
}
PARAM_TARGET_PREFIX: Final = "param:"

ALIASES: Final[dict[str, tuple[str, ...]]] = {
    "internal_code": (
        "internal_code",
        "internalcode",
        "part_code",
        "partcode",
        "part_number",
        "partnumber",
        "pn",
        "内部编号",
        "物料编号",
        "物料编码",
        "内部物料编号",
        "内部物料号",
        "料号",
    ),
    "name": (
        "name",
        "part_name",
        "partname",
        "comment",
        "value",
        "comment_value",
        "名称",
        "物料名称",
        "品名",
    ),
    "category_code": (
        "category_code",
        "categorycode",
        "category",
        "分类",
        "分类编码",
        "分类代码",
    ),
    "manufacturer": (
        "manufacturer",
        "mfr",
        "vendor",
        "制造商",
        "厂商",
        "厂家",
    ),
    "mpn": (
        "mpn",
        "manufacturer_part_number",
        "manufacturerpartnumber",
        "型号",
        "制造商型号",
    ),
    "package": ("package", "footprint", "footprint_name", "封装"),
    "description": ("description", "描述", "说明"),
    "base_unit": ("base_unit", "baseunit", "unit", "单位", "计量单位"),
    "quantity_scale": (
        "quantity_scale",
        "quantityscale",
        "scale",
        "数量精度",
        "小数位",
    ),
    "min_stock": (
        "min_stock",
        "minstock",
        "minimum_stock",
        "minimumstock",
        "最低库存",
        "安全库存",
    ),
    "tags": ("tags", "tag", "标签"),
    "status": ("status", "状态"),
    "location_code": (
        "location_code",
        "locationcode",
        "location",
        "库位",
        "库位编码",
        "库位代码",
    ),
    "lot_code": (
        "lot_code",
        "lotcode",
        "lot",
        "batch",
        "批次",
        "批号",
        "内部批号",
    ),
    "quantity": ("quantity", "qty", "数量"),
    "unit": ("unit", "uom", "单位", "计量单位"),
    "designators": (
        "designator",
        "designators",
        "designation",
        "reference",
        "references",
        "refdes",
        "位号",
        "位号列表",
    ),
    "external_lot": (
        "external_lot",
        "externallot",
        "供应商批号",
        "外部批号",
        "外部批次",
    ),
    "source": ("source", "来源"),
    "received_at": ("received_at", "receivedat", "入库时间", "收货时间"),
    "mfg_date": ("mfg_date", "mfgdate", "生产日期", "制造日期"),
    "expiry_date": ("expiry_date", "expirydate", "有效期", "过期日期"),
    "note": ("note", "notes", "备注"),
    "reason": ("reason", "原因"),
}


def normalize_header(value: str) -> str:
    return "".join(
        ch for ch in value.strip().lower().replace("-", "_").replace(" ", "_") if ch not in "()（）"
    )
