"""Deterministic part comparison using existing business services."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation

from sqlalchemy import select

from app.core.config import Settings
from app.core.db import Database
from app.core.errors import DomainValidationError
from app.core.units import convert_decimal
from app.models import AiExtractionCandidate
from app.modules.attachment.service import AttachmentService
from app.modules.comparison.schemas import (
    ComparisonCriterion,
    ComparisonCriterionResult,
    ComparisonDatasheetLink,
    ComparisonParameterRow,
    ComparisonPart,
    ComparisonResult,
    ComparisonValue,
)
from app.modules.material.part_service import PartService


def _decimal(value: str | None) -> Decimal | None:
    if value is None:
        return None
    try:
        parsed = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
    if not parsed.is_finite():
        return None
    return parsed


class PartComparisonService:
    def __init__(self, db: Database, settings: Settings) -> None:
        self.db = db
        self.settings = settings

    def _conditions_map(self, part_ids: list[str], keys: set[str]) -> dict[tuple[str, str], str]:
        if not part_ids or not keys:
            return {}
        with self.db.session() as session:
            rows = session.scalars(
                select(AiExtractionCandidate)
                .where(
                    AiExtractionCandidate.part_id.in_(part_ids),
                    AiExtractionCandidate.parameter_key.in_(keys),
                    AiExtractionCandidate.status.in_(["approved", "applied"]),
                    AiExtractionCandidate.conditions.is_not(None),
                )
                .order_by(AiExtractionCandidate.created_at)
            ).all()
            result: dict[tuple[str, str], str] = {}
            for row in rows:
                if row.conditions:
                    result[(row.part_id, row.parameter_key)] = row.conditions
            return result

    def compare(
        self,
        *,
        part_ids: list[str],
        parameter_keys: list[str] | None = None,
        criteria: list[ComparisonCriterion] | None = None,
        package: str | None = None,
        min_available: str | None = None,
    ) -> ComparisonResult:
        unique_ids: list[str] = []
        for part_id in part_ids:
            if part_id not in unique_ids:
                unique_ids.append(part_id)
        if len(unique_ids) < 2:
            raise DomainValidationError(
                "Select at least two distinct parts to compare", code="compare_parts_required"
            )
        if len(unique_ids) > 10:
            raise DomainValidationError(
                "At most ten parts can be compared at once", code="compare_parts_limit"
            )
        criteria = criteria or []
        part_service = PartService(self.db)
        part_list = [part_service.get_part(part_id) for part_id in unique_ids]
        attachments = AttachmentService(self.db, self.settings)
        attachment_map = {part.id: attachments.list_for_part(part.id) for part in part_list}

        all_keys: list[str] = []
        for part in part_list:
            for param in part.parameters:
                if param.key not in all_keys:
                    all_keys.append(param.key)
        if parameter_keys is not None:
            requested = [key for key in parameter_keys if key in all_keys]
            selected_keys = requested
        else:
            selected_keys = all_keys
        key_set = set(selected_keys)
        conditions_map = self._conditions_map(unique_ids, key_set)
        param_maps = {
            part.id: {param.key: param for param in part.parameters} for part in part_list
        }

        criteria_by_key: dict[str, list[ComparisonCriterion]] = {}
        for criterion in criteria:
            criteria_by_key.setdefault(criterion.key, []).append(criterion)

        def evaluate_number(
            value: Decimal,
            criterion: ComparisonCriterion,
            base_unit: str | None,
            family: str | None,
        ) -> tuple[bool, str | None]:
            try:
                low = _decimal(criterion.min) if criterion.min is not None else None
                high = _decimal(criterion.max) if criterion.max is not None else None
                if (criterion.min is not None and low is None) or (
                    criterion.max is not None and high is None
                ):
                    return False, "invalid_criterion"
                if criterion.unit and family is None:
                    return False, "criterion_unit_not_supported"
                target_unit = criterion.unit or base_unit or ""
                if family:
                    if low is not None:
                        low = convert_decimal(low, target_unit, base_unit or target_unit, family)
                    if high is not None:
                        high = convert_decimal(high, target_unit, base_unit or target_unit, family)
                if (low is not None and value < low) or (high is not None and value > high):
                    return False, "outside_range"
            except ValueError:
                return False, "invalid_criterion_unit"
            return True, None

        rows: list[ComparisonParameterRow] = []
        for key in selected_keys:
            definition = next(
                (param_maps[part.id][key] for part in part_list if key in param_maps[part.id]),
                None,
            )
            assert definition is not None
            values: dict[str, ComparisonValue] = {}
            reasons: list[str] = []
            present_count = 0
            for part in part_list:
                param = param_maps[part.id].get(key)
                local_conditions = conditions_map.get((part.id, key))
                if param is None:
                    values[part.id] = ComparisonValue(
                        value=None, unit=None, conditions=local_conditions
                    )
                    reasons.append("missing_definition")
                    continue
                if param.value is not None:
                    present_count += 1
                else:
                    reasons.append("missing_value")
                if (
                    param.data_type != definition.data_type
                    or param.unit_family != definition.unit_family
                    or (param.base_unit or None) != (definition.base_unit or None)
                ):
                    reasons.append("definition_mismatch")
                criteria_met: bool | None = None
                key_criteria = criteria_by_key.get(key)
                if key_criteria:
                    met_all = True
                    for criterion in key_criteria:
                        if param.value is None:
                            met_all = False
                            continue
                        if definition.data_type != "number":
                            met_all = False
                            continue
                        numeric = _decimal(str(param.value))
                        if numeric is None:
                            met_all = False
                            continue
                        met, _reason = evaluate_number(
                            numeric,
                            criterion,
                            definition.base_unit,
                            definition.unit_family,
                        )
                        if not met:
                            met_all = False
                    criteria_met = met_all
                values[part.id] = ComparisonValue(
                    value=param.value,
                    unit=param.value_unit,
                    conditions=local_conditions,
                    criteria_met=criteria_met,
                )
            condition_values = {value.conditions for value in values.values() if value.conditions}
            if len(condition_values) > 1 or (
                condition_values and any(value.conditions is None for value in values.values())
            ):
                reasons.append("test_condition_mismatch")
            if present_count == 0:
                reasons.append("no_values")
            comparable = not reasons
            rows.append(
                ComparisonParameterRow(
                    key=key,
                    label=definition.label,
                    data_type=definition.data_type,
                    unit_family=definition.unit_family,
                    base_unit=definition.base_unit,
                    comparable=comparable,
                    reason=reasons[0] if reasons else None,
                    values=values,
                )
            )

        package_clean = package.strip().casefold() if package and package.strip() else None
        min_available_decimal = _decimal(min_available) if min_available is not None else None
        result_parts: list[ComparisonPart] = []
        for part in part_list:
            criteria_results: list[ComparisonCriterionResult] = []
            for criterion in criteria:
                row = next((row for row in rows if row.key == criterion.key), None)
                if row is None:
                    criteria_results.append(
                        ComparisonCriterionResult(
                            key=criterion.key,
                            label=criterion.key,
                            met=False,
                            reason="missing_parameter",
                        )
                    )
                    continue
                if criterion.key not in param_maps[part.id]:
                    criteria_results.append(
                        ComparisonCriterionResult(
                            key=criterion.key,
                            label=row.label,
                            met=False,
                            reason="missing_parameter",
                        )
                    )
                    continue
                value = row.values.get(part.id)
                if value is None or value.value is None:
                    criteria_results.append(
                        ComparisonCriterionResult(
                            key=criterion.key,
                            label=row.label,
                            met=False,
                            reason="missing_value",
                        )
                    )
                    continue
                if row.data_type != "number":
                    criteria_results.append(
                        ComparisonCriterionResult(
                            key=criterion.key,
                            label=row.label,
                            met=False,
                            reason="not_numeric",
                        )
                    )
                    continue
                numeric = _decimal(str(value.value))
                if numeric is None:
                    criteria_results.append(
                        ComparisonCriterionResult(
                            key=criterion.key,
                            label=row.label,
                            met=False,
                            reason="not_numeric",
                        )
                    )
                    continue
                met, reason = evaluate_number(numeric, criterion, row.base_unit, row.unit_family)
                criteria_results.append(
                    ComparisonCriterionResult(
                        key=criterion.key, label=row.label, met=met, reason=reason
                    )
                )
            if package_clean is not None:
                met = bool(part.package and part.package.strip().casefold() == package_clean)
                criteria_results.append(
                    ComparisonCriterionResult(
                        key="package",
                        label="封装",
                        met=met,
                        reason=None if met else "package_mismatch",
                    )
                )
            if min_available_decimal is not None:
                available = _decimal(part.available_stock) or Decimal(0)
                met = available >= min_available_decimal
                criteria_results.append(
                    ComparisonCriterionResult(
                        key="available_stock",
                        label="可用库存",
                        met=met,
                        reason=None if met else "insufficient_available_stock",
                    )
                )
            links = [
                ComparisonDatasheetLink(
                    id=attachment.id,
                    title=attachment.title,
                    kind=attachment.kind,
                    url=attachment.url,
                    filename=attachment.filename,
                    doc_type=attachment.doc_type,
                    previewable=attachment.previewable,
                )
                for attachment in attachment_map.get(part.id, [])
                if (
                    attachment.kind == "link"
                    or attachment.mime == "application/pdf"
                    or (attachment.doc_type or "").casefold() in {"datasheet", "pdf", "manual"}
                    or "datasheet" in attachment.title.casefold()
                )
            ]
            result_parts.append(
                ComparisonPart(
                    id=part.id,
                    internal_code=part.internal_code,
                    name=part.name,
                    mpn=part.mpn,
                    manufacturer_id=part.manufacturer_id,
                    manufacturer_name=part.manufacturer_name,
                    package=part.package,
                    category_id=part.category_id,
                    category_name=part.category_name,
                    base_unit=part.base_unit,
                    quantity_scale=part.quantity_scale,
                    status=part.status,
                    available_stock=part.available_stock,
                    physical_stock=part.physical_stock,
                    in_transit=part.in_transit,
                    stock_status=part.stock_status,
                    datasheet_links=links,
                    criteria_results=criteria_results,
                    meets_all_criteria=all(item.met for item in criteria_results),
                )
            )
        return ComparisonResult(
            parts=result_parts,
            parameters=rows,
            criteria=criteria,
            package=package,
            min_available=min_available,
            generated_at=datetime.now(UTC),
        )
