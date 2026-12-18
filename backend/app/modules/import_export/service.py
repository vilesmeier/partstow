"""CSV/XLSX import preview/commit and filtered exports."""

from __future__ import annotations

import csv
import hashlib
import os
import tempfile
import zipfile
from collections.abc import Callable
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import uuid4

from fastapi import UploadFile
from openpyxl import load_workbook
from pydantic import ValidationError
from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session, joinedload, selectinload

from app.core.codes import normalize_code
from app.core.config import Settings
from app.core.context import ServiceContext
from app.core.db import Database
from app.core.errors import (
    ConflictError,
    DomainValidationError,
    NotFoundError,
    PayloadTooLargeError,
    RetryableTransaction,
)
from app.core.pagination import PageParams, resolve_sort
from app.core.schemas import Page, make_page
from app.core.units import convert_inventory_decimal, format_scaled, parse_scaled_quantity
from app.models import (
    Bom,
    BomItem,
    BomVersion,
    Category,
    ImportJob,
    Location,
    Manufacturer,
    ParameterDefinition,
    ParameterValue,
    Part,
    Tag,
    part_tags,
)
from app.modules.audit.service import record_audit
from app.modules.category.schemas import ParameterValueInput
from app.modules.category.service import CategoryService, get_effective_definitions
from app.modules.import_export.fields import (
    ALIASES,
    BOM_FIELDS,
    BOM_IDENTIFIER_FIELDS,
    BOM_REQUIRED,
    OPENING_STOCK_FIELDS,
    OPENING_STOCK_REQUIRED,
    PARAM_TARGET_PREFIX,
    PARTS_FIELDS,
    PARTS_REQUIRED_CREATE,
    PARTS_UPDATE_FIELDS,
    normalize_header,
)
from app.modules.import_export.schemas import (
    ImportCommitRequest,
    ImportCommitResponse,
    ImportJobView,
    ImportOptions,
    ImportPreviewResponse,
    ImportRowResult,
    ImportRowView,
)
from app.modules.inventory.schemas import ReceiveRequest
from app.modules.inventory.service import InventoryService
from app.modules.material.part_service import PartService
from app.modules.material.service import (
    _clean_required_text,
    _clean_text,
    _flush,
    _normalize_party_name,
    _normalize_quantity_unit,
    _resolve_tags,
    _validate_integer_unit,
    normalize_mpn,
)
from app.modules.project.matching import (
    clean_unit,
    designator_tokens,
    has_duplicate_designators,
    match_bom_part,
    normalize_designators,
    parse_bom_quantity,
)

XLSX_MAX_ENTRIES = 2000
XLSX_MIN_UNCOMPRESSED_LIMIT = 128 * 1024 * 1024
MAX_IMPORT_COLUMNS = 256

SUPPORTED_IMPORT_TYPES = {"parts", "opening_stock", "bom"}
SUPPORTED_EXTENSIONS = {".csv", ".xlsx"}


def _cell_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float):
        return format(value, ".15g")
    return str(value).strip()


def _split_tags(value: str) -> list[str]:
    import re

    return [part.strip() for part in re.split(r"[;,|]", value) if part.strip()]


def _parse_date(value: str, field: str) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00")).date()
        except ValueError as exc2:
            raise DomainValidationError(f"{field} is not a valid ISO date") from exc2


def _parse_datetime(value: str, field: str) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise DomainValidationError(f"{field} is not a valid ISO datetime") from exc
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed


class _ParsedFile:
    def __init__(self, headers: list[str], rows: list[tuple[int, dict[str, str]]]):
        self.headers = headers
        self.rows = rows


class ImportService:
    JOB_SORTABLE = {
        "created_at": ImportJob.created_at,
        "updated_at": ImportJob.updated_at,
    }

    def __init__(self, db: Database, settings: Settings) -> None:
        self.db = db
        self.settings = settings

    # ------------------------------------------------------------------ job views
    def get_job(self, job_id: str) -> ImportJobView:
        with self.db.session() as session:
            job = session.get(ImportJob, job_id)
            if job is None:
                raise NotFoundError("Import job not found", code="import_job_not_found")
            return self._job_view(job)

    def list_jobs(
        self,
        *,
        page: PageParams,
        import_type: str | None = None,
        status: str | None = None,
        actor_id: str | None = None,
        sort: str | None = None,
    ) -> Page[ImportJobView]:
        column, descending = resolve_sort(sort, self.JOB_SORTABLE, "-created_at")
        with self.db.session() as session:
            conditions = []
            if import_type:
                if import_type not in SUPPORTED_IMPORT_TYPES:
                    raise DomainValidationError("Unknown import type")
                conditions.append(ImportJob.type == import_type)
            if status:
                if status not in {"previewed", "committed", "failed"}:
                    raise DomainValidationError("Unknown import job status")
                conditions.append(ImportJob.status == status)
            if actor_id:
                conditions.append(ImportJob.actor_id == actor_id)
            total = (
                session.scalar(select(func.count()).select_from(ImportJob).where(*conditions)) or 0
            )
            order = column.desc() if descending else column.asc()
            rows = session.scalars(
                select(ImportJob)
                .where(*conditions)
                .order_by(order, ImportJob.id)
                .offset(page.offset)
                .limit(page.page_size)
            ).all()
            return make_page(
                [self._job_view(row) for row in rows],
                total,
                page.page,
                page.page_size,
            )

    def _job_view(self, job: ImportJob) -> ImportJobView:
        return ImportJobView(
            id=job.id,
            type=job.type,  # type: ignore[arg-type]
            status=job.status,
            source_hash=job.source_hash,
            original_filename=job.original_filename,
            policy_json=job.policy_json or {},
            result_json=job.result_json,
            actor_id=job.actor_id,
            created_at=job.created_at,
            updated_at=job.updated_at,
            committed_at=job.committed_at,
        )

    # ------------------------------------------------------------------ file helpers
    def _parse_options(self, raw: str | None, import_type: str) -> ImportOptions:
        if raw:
            try:
                options = ImportOptions.model_validate_json(raw)
            except ValidationError as exc:
                raise DomainValidationError(
                    "Import options are invalid", code="invalid_import_options"
                ) from exc
        else:
            options = ImportOptions()
        if import_type not in SUPPORTED_IMPORT_TYPES:
            raise DomainValidationError(
                "import_type must be parts, opening_stock, or bom",
                code="invalid_import_type",
            )
        if import_type == "bom":
            if not options.bom_version_id or not options.bom_version_id.strip():
                raise DomainValidationError(
                    "bom_version_id is required for BOM import",
                    code="bom_version_id_required",
                )
            options.bom_version_id = options.bom_version_id.strip()
            if options.mode != "create" or options.update_fields:
                raise DomainValidationError(
                    "bom import supports create mode only",
                    code="invalid_import_options",
                )
        elif options.bom_version_id is not None:
            raise DomainValidationError(
                "bom_version_id is only valid for BOM import",
                code="invalid_import_options",
            )
        if import_type == "opening_stock":
            if options.mode != "create" or options.update_fields or options.field_mapping:
                # field_mapping is allowed for opening stock; only mode matters here.
                if options.mode != "create" or options.update_fields:
                    raise DomainValidationError(
                        "opening_stock import supports create mode only",
                        code="invalid_import_options",
                    )
        elif import_type == "parts":
            if options.mode == "update":
                if not options.update_fields:
                    raise DomainValidationError(
                        "update_fields is required in update mode",
                        code="invalid_import_options",
                    )
                unknown = set(options.update_fields) - PARTS_UPDATE_FIELDS
                if unknown:
                    raise DomainValidationError(
                        "Unsupported update fields: " + ", ".join(sorted(unknown)),
                        code="invalid_import_options",
                    )
                options.update_fields = list(dict.fromkeys(options.update_fields))
        return options

    def _save_upload(self, upload: UploadFile) -> tuple[Path, str, str, str]:
        original = (upload.filename or "").replace("\\", "/").split("/")[-1].strip()
        if not original:
            raise DomainValidationError("filename is required", code="invalid_filename")
        extension = Path(original).suffix.lower()
        if extension not in SUPPORTED_EXTENSIONS:
            raise DomainValidationError(
                "Only CSV and XLSX files are supported",
                code="unsupported_import_file",
            )
        imports_dir = self.settings.data_dir / "imports" / "temporary"
        imports_dir.mkdir(parents=True, exist_ok=True)
        temp_path: Path | None = None
        digest = hashlib.sha256()
        size = 0
        try:
            with tempfile.NamedTemporaryFile(
                dir=imports_dir, prefix="import-", suffix=extension, delete=False
            ) as handle:
                temp_path = Path(handle.name)
                while chunk := upload.file.read(1024 * 1024):
                    size += len(chunk)
                    if size > self.settings.upload_max_size:
                        raise PayloadTooLargeError(
                            "Import file exceeds the configured upload limit"
                        )
                    digest.update(chunk)
                    handle.write(chunk)
                handle.flush()
                os.fsync(handle.fileno())
            if size == 0:
                raise DomainValidationError("Import file is empty", code="empty_import_file")
            return temp_path, digest.hexdigest(), original[:255], extension
        except Exception:
            if temp_path is not None:
                temp_path.unlink(missing_ok=True)
            raise

    def _read_file(self, path: Path, extension: str) -> _ParsedFile:
        if extension == ".csv":
            try:
                with path.open("r", encoding="utf-8-sig", newline="") as handle:
                    raw_rows = list(csv.reader(handle))
            except UnicodeDecodeError as exc:
                raise DomainValidationError(
                    "CSV file must be UTF-8 encoded", code="invalid_import_file"
                ) from exc
            if not raw_rows:
                raise DomainValidationError(
                    "Import file has no header row", code="empty_import_file"
                )
            headers = [_cell_text(value) for value in raw_rows[0]]
            row_values = raw_rows[1:]
        elif extension == ".xlsx":
            self._validate_xlsx_archive(path)
            try:
                workbook = load_workbook(path, read_only=True, data_only=True)
            except Exception as exc:
                raise DomainValidationError(
                    "XLSX file could not be read", code="invalid_import_file"
                ) from exc
            try:
                if not workbook.sheetnames:
                    raise DomainValidationError(
                        "Workbook has no sheets", code="invalid_import_file"
                    )
                sheet = workbook[workbook.sheetnames[0]]
                raw_iter = sheet.iter_rows(values_only=True)
                first = next(raw_iter, None)
                if first is None:
                    raise DomainValidationError(
                        "Import file has no header row", code="empty_import_file"
                    )
                headers = [_cell_text(value) for value in first]
                row_values = []
                for row in raw_iter:
                    normalized_row = [_cell_text(cell) for cell in row]
                    if not any(value.strip() for value in normalized_row):
                        continue
                    row_values.append(normalized_row)
                    if len(row_values) > self.settings.import_max_rows:
                        raise DomainValidationError(
                            "Import file exceeds the configured limit of "
                            f"{self.settings.import_max_rows} data rows",
                            code="too_many_import_rows",
                        )
            finally:
                workbook.close()
        else:
            raise DomainValidationError(
                "Only CSV and XLSX files are supported",
                code="unsupported_import_file",
            )

        while headers and not headers[-1]:
            headers.pop()
        if not headers:
            raise DomainValidationError("Import file has no columns", code="invalid_import_file")
        if any(not header for header in headers):
            raise DomainValidationError(
                "Column headers must be non-empty", code="invalid_import_file"
            )
        if len(set(headers)) != len(headers):
            raise DomainValidationError("Column headers must be unique", code="invalid_import_file")
        if len(headers) > MAX_IMPORT_COLUMNS:
            raise DomainValidationError(
                f"Import files may have at most {MAX_IMPORT_COLUMNS} columns",
                code="too_many_import_columns",
            )
        parsed_rows: list[tuple[int, dict[str, str]]] = []
        for index, values in enumerate(row_values, start=2):
            if extension == ".csv":
                normalized = [str(value).strip() for value in values]
            else:
                normalized = [
                    value if isinstance(value, str) else _cell_text(value) for value in values
                ]
            if len(normalized) < len(headers):
                normalized.extend([""] * (len(headers) - len(normalized)))
            normalized = normalized[: len(headers)]
            if not any(normalized):
                continue
            parsed_rows.append((index, dict(zip(headers, normalized, strict=True))))
            if len(parsed_rows) > self.settings.import_max_rows:
                raise DomainValidationError(
                    "Import file exceeds the configured limit of "
                    f"{self.settings.import_max_rows} data rows",
                    code="too_many_import_rows",
                )
        return _ParsedFile(headers=headers, rows=parsed_rows)

    def _validate_xlsx_archive(self, path: Path) -> None:
        """Reject zip bombs and unsafe member paths before openpyxl reads XLSX."""
        try:
            with zipfile.ZipFile(path) as archive:
                entries = archive.infolist()
        except (zipfile.BadZipFile, OSError) as exc:
            raise DomainValidationError(
                "XLSX file could not be read", code="invalid_import_file"
            ) from exc
        if len(entries) > XLSX_MAX_ENTRIES:
            raise DomainValidationError(
                "XLSX archive contains too many entries", code="invalid_import_file"
            )
        limit = max(XLSX_MIN_UNCOMPRESSED_LIMIT, self.settings.upload_max_size * 20)
        total = 0
        for info in entries:
            name = info.filename
            if (
                name.startswith("/")
                or "\\" in name
                or any(part == ".." for part in name.split("/"))
            ):
                raise DomainValidationError(
                    "XLSX archive contains an unsafe member path",
                    code="invalid_import_file",
                )
            total += info.file_size
            if total > limit:
                raise DomainValidationError(
                    "XLSX archive expands beyond the allowed size",
                    code="invalid_import_file",
                )

    # ------------------------------------------------------------------ mapping
    def _allowed_fields(self, import_type: str) -> set[str]:
        if import_type == "parts":
            return PARTS_FIELDS
        if import_type == "bom":
            return BOM_FIELDS
        return OPENING_STOCK_FIELDS

    def _required_fields(self, import_type: str, options: ImportOptions) -> list[str]:
        if import_type == "opening_stock":
            return list(OPENING_STOCK_REQUIRED)
        if import_type == "bom":
            return list(BOM_REQUIRED)
        if options.mode == "create":
            return list(PARTS_REQUIRED_CREATE)
        required: list[str] = []
        if options.match_field == "internal_code":
            required.append("internal_code")
        else:
            required.extend(["manufacturer", "mpn"])
        required.extend(options.update_fields)
        return list(dict.fromkeys(required))

    def _suggest_mapping(
        self,
        import_type: str,
        columns: list[str],
        param_keys: set[str] | None = None,
    ) -> dict[str, str]:
        allowed = self._allowed_fields(import_type)
        normalized_columns = {normalize_header(column): column for column in columns}
        mapping: dict[str, str] = {}
        used_sources: set[str] = set()
        for target in sorted(allowed):
            for alias in ALIASES.get(target, (target,)):
                source = normalized_columns.get(normalize_header(alias))
                if source and source not in used_sources:
                    mapping[source] = target
                    used_sources.add(source)
                    break
        if import_type == "parts" and param_keys:
            for column in columns:
                if column in used_sources:
                    continue
                normalized = normalize_header(column)
                if normalized in param_keys:
                    mapping[column] = PARAM_TARGET_PREFIX + normalized
                    used_sources.add(column)
        return mapping

    def _resolve_mapping(
        self,
        import_type: str,
        columns: list[str],
        options: ImportOptions,
        param_keys: set[str] | None = None,
    ) -> tuple[dict[str, str], list[str], list[str]]:
        allowed = self._allowed_fields(import_type)
        allow_params = import_type == "parts" and options.mode == "create"
        param_keys = param_keys or set()
        mapping = (
            dict(options.field_mapping)
            if options.field_mapping
            else self._suggest_mapping(import_type, columns, param_keys if allow_params else None)
        )
        for source, target in mapping.items():
            if source not in columns:
                raise DomainValidationError(
                    f"Mapping column {source!r} is not present in the file",
                    code="invalid_field_mapping",
                )
            if target in allowed:
                continue
            if (
                allow_params
                and target.startswith(PARAM_TARGET_PREFIX)
                and target[len(PARAM_TARGET_PREFIX) :] in param_keys
            ):
                continue
            if target not in allowed:
                raise DomainValidationError(
                    f"Target field {target!r} is not supported for {import_type}",
                    code="invalid_field_mapping",
                )
        if len(set(mapping.values())) != len(mapping):
            raise DomainValidationError(
                "A target field may only be mapped once", code="invalid_field_mapping"
            )
        required = self._required_fields(import_type, options)
        missing = [field for field in required if field not in set(mapping.values())]
        if missing:
            raise DomainValidationError(
                "Required fields are not mapped",
                code="missing_required_mapping",
                details={
                    "columns": columns,
                    "suggested_mapping": self._suggest_mapping(
                        import_type, columns, param_keys if allow_params else None
                    ),
                    "mapping": mapping,
                    "missing_required_fields": missing,
                },
            )
        if import_type == "bom" and not (set(mapping.values()) & BOM_IDENTIFIER_FIELDS):
            raise DomainValidationError(
                "At least one BOM identifier field must be mapped: "
                + ", ".join(sorted(BOM_IDENTIFIER_FIELDS)),
                code="missing_required_mapping",
                details={
                    "columns": columns,
                    "suggested_mapping": self._suggest_mapping(
                        import_type, columns, param_keys if allow_params else None
                    ),
                    "mapping": mapping,
                    "missing_required_fields": sorted(BOM_IDENTIFIER_FIELDS),
                },
            )
        unmapped = [column for column in columns if column not in mapping]
        return mapping, unmapped, required

    # ------------------------------------------------------------------ preview
    def preview(
        self,
        ctx: ServiceContext,
        *,
        import_type: str,
        upload: UploadFile,
        options_raw: str | None,
    ) -> ImportPreviewResponse:
        if import_type not in SUPPORTED_IMPORT_TYPES:
            raise DomainValidationError(
                "import_type must be parts, opening_stock, or bom",
                code="invalid_import_type",
            )
        options = self._parse_options(options_raw, import_type)
        temp_path, source_hash, original_filename, extension = self._save_upload(upload)
        job_id = str(uuid4())
        final_path: Path | None = None
        try:
            parsed = self._read_file(temp_path, extension)
            param_keys: set[str] = set()
            if import_type == "parts" and options.mode == "create":
                with self.db.session() as session:
                    param_keys = set(session.scalars(select(ParameterDefinition.key)).all())
            mapping, unmapped, required = self._resolve_mapping(
                import_type, parsed.headers, options, param_keys
            )
            options = options.model_copy(update={"field_mapping": mapping})
            with self.db.session() as session:
                rows, duplicate_file = self._plan_rows(
                    session,
                    import_type=import_type,
                    rows=parsed.rows,
                    options=options,
                    source_hash=source_hash,
                )
            valid = sum(1 for row in rows if row.can_commit)
            preview = ImportPreviewResponse(
                job_id=job_id,
                import_type=import_type,  # type: ignore[arg-type]
                columns=parsed.headers,
                field_mapping=mapping,
                unmapped_columns=unmapped,
                required_fields=required,
                mode=options.mode,
                match_field=options.match_field,
                update_fields=options.update_fields,
                total_rows=len(rows),
                valid_rows=valid,
                invalid_rows=len(rows) - valid,
                duplicate_file_warning=duplicate_file,
                rows=rows,
            )
            final_path = self.settings.data_dir / "imports" / "temporary" / f"{job_id}{extension}"
            os.replace(temp_path, final_path)
            temp_path = None

            def operation(session: Session) -> None:
                session.add(
                    ImportJob(
                        id=job_id,
                        type=import_type,
                        status="previewed",
                        source_hash=source_hash,
                        original_filename=original_filename,
                        file_path=str(Path("imports") / "temporary" / f"{job_id}{extension}"),
                        policy_json=options.model_dump(mode="json"),
                        result_json=preview.model_dump(mode="json"),
                        actor_id=ctx.actor_id or "",
                    )
                )
                record_audit(
                    session,
                    ctx,
                    action="import.preview",
                    target_type="import_job",
                    target_id=job_id,
                    summary=f"Previewed {import_type} import",
                    details={
                        "filename": original_filename,
                        "source_hash": source_hash,
                        "rows": preview.total_rows,
                        "valid_rows": preview.valid_rows,
                    },
                )
                _flush(session)

            self.db.run_write(operation)
            return preview
        except Exception:
            if temp_path is not None:
                temp_path.unlink(missing_ok=True)
            if final_path is not None and final_path.exists():
                # The job insert failed after the file was moved.
                final_path.unlink(missing_ok=True)
            raise

    # ------------------------------------------------------------------ planning
    def _plan_rows(
        self,
        session: Session,
        *,
        import_type: str,
        rows: list[tuple[int, dict[str, str]]],
        options: ImportOptions,
        source_hash: str | None = None,
        exclude_job_id: str | None = None,
    ) -> tuple[list[ImportRowView], bool]:
        if import_type == "parts":
            return self._plan_parts(session, rows, options), False
        if import_type == "opening_stock":
            return self._plan_opening_stock(session, rows, options, source_hash, exclude_job_id)
        return self._plan_bom(session, rows, options), False

    def _raw_values(self, row: dict[str, str], mapping: dict[str, str]) -> dict[str, str]:
        source_by_target = {target: source for source, target in mapping.items()}
        return {
            target: (row.get(source) or "").strip() for target, source in source_by_target.items()
        }

    def _plan_parts(
        self,
        session: Session,
        rows: list[tuple[int, dict[str, str]]],
        options: ImportOptions,
    ) -> list[ImportRowView]:
        categories = {
            category.code: category for category in session.scalars(select(Category)).all()
        }
        manufacturers = {
            manufacturer.normalized_name: manufacturer
            for manufacturer in session.scalars(select(Manufacturer)).all()
        }
        parts_by_code = {part.internal_code: part for part in session.scalars(select(Part)).all()}
        parts_by_pair: dict[tuple[str, str], list[Part]] = {}
        effective_cache: dict[str, dict[str, ParameterDefinition]] = {}

        def definitions_for(category_id: str) -> dict[str, ParameterDefinition]:
            if category_id not in effective_cache:
                effective_cache[category_id] = {
                    item.definition.key: item.definition
                    for item in get_effective_definitions(session, category_id)
                }
            return effective_cache[category_id]

        for part in parts_by_code.values():
            if part.manufacturer_id and part.mpn_normalized:
                parts_by_pair.setdefault((part.manufacturer_id, part.mpn_normalized), []).append(
                    part
                )
        seen_keys: set[tuple[Any, ...]] = set()
        results: list[ImportRowView] = []
        for row_number, row in rows:
            raw = self._raw_values(row, options.field_mapping)
            errors: list[str] = []
            if options.mode == "create":
                data, errors = self._validate_part_create(
                    raw,
                    categories=categories,
                    manufacturers=manufacturers,
                    parts_by_code=parts_by_code,
                    parts_by_pair=parts_by_pair,
                    session=session,
                    definitions_for=definitions_for,
                )
                duplicate_key = self._part_create_key(data)
                if duplicate_key is not None:
                    if duplicate_key in seen_keys:
                        errors.append("duplicate_row")
                    else:
                        seen_keys.add(duplicate_key)
                action = "create" if not errors else "error"
            else:
                data, errors = self._validate_part_update(
                    raw,
                    options=options,
                    categories=categories,
                    manufacturers=manufacturers,
                    parts_by_code=parts_by_code,
                    parts_by_pair=parts_by_pair,
                )
                if data.get("part_id"):
                    key = ("part", data["part_id"])
                    if key in seen_keys:
                        errors.append("duplicate_row")
                    else:
                        seen_keys.add(key)
                action = "update" if not errors else "error"
            results.append(
                ImportRowView(
                    row_number=row_number,
                    action=action,  # type: ignore[arg-type]
                    can_commit=not errors,
                    errors=errors,
                    data=data,
                )
            )
        return results

    def _part_create_key(self, data: dict[str, Any]) -> tuple[Any, ...] | None:
        if data.get("internal_code"):
            return ("internal_code", data["internal_code"])
        if data.get("manufacturer_id") and normalize_mpn(data.get("mpn")):
            return ("mpn", data["manufacturer_id"], normalize_mpn(data.get("mpn")))
        return None

    def _validate_part_create(
        self,
        raw: dict[str, str],
        *,
        categories: dict[str, Category],
        manufacturers: dict[str, Manufacturer],
        parts_by_code: dict[str, Part],
        parts_by_pair: dict[tuple[str, str], list[Part]],
        session: Session,
        definitions_for: Callable[[str], dict[str, ParameterDefinition]],
    ) -> tuple[dict[str, Any], list[str]]:
        errors: list[str] = []
        data: dict[str, Any] = {}
        name = raw.get("name", "")
        if not name:
            errors.append("name_required")
        else:
            data["name"] = name
        category_code = raw.get("category_code", "")
        category: Category | None = None
        if not category_code:
            errors.append("category_code_required")
        else:
            try:
                code = normalize_code(category_code, field="category_code")
            except DomainValidationError:
                errors.append("category_code_invalid")
            else:
                category = categories.get(code)
                if category is None:
                    errors.append("category_not_found")
                elif category.status != "active":
                    errors.append("category_disabled")
                else:
                    data["category_id"] = category.id
                    data["category_code"] = category.code
        manufacturer_id: str | None = None
        manufacturer_name = raw.get("manufacturer", "")
        if manufacturer_name:
            manufacturer = manufacturers.get(_normalize_party_name(manufacturer_name))
            if manufacturer is None:
                errors.append("manufacturer_not_found")
            else:
                manufacturer_id = manufacturer.id
                data["manufacturer"] = manufacturer.name
        data["manufacturer_id"] = manufacturer_id
        mpn = raw.get("mpn") or None
        data["mpn"] = mpn
        if mpn and manufacturer_id:
            normalized_mpn = normalize_mpn(mpn)
            if parts_by_pair.get((manufacturer_id, normalized_mpn or "")):
                errors.append("duplicate_candidate")
        base_unit = raw.get("base_unit", "")
        if not base_unit:
            errors.append("base_unit_required")
            base_unit = ""
        else:
            try:
                base_unit = _normalize_quantity_unit(base_unit)
            except DomainValidationError:
                errors.append("base_unit_invalid")
        data["base_unit"] = base_unit
        scale_raw = raw.get("quantity_scale", "") or "0"
        try:
            scale = int(scale_raw)
            if not 0 <= scale <= 9:
                raise ValueError
        except ValueError:
            errors.append("quantity_scale_invalid")
            scale = 0
        data["quantity_scale"] = scale
        if base_unit:
            try:
                _validate_integer_unit(base_unit, scale)
            except DomainValidationError:
                errors.append("quantity_scale_invalid")
        min_stock = raw.get("min_stock", "") or None
        if min_stock is not None:
            try:
                parse_scaled_quantity(min_stock, scale, "min_stock")
            except ValueError:
                errors.append("min_stock_invalid")
        data["min_stock"] = min_stock
        status = raw.get("status", "") or "active"
        if status not in {"active", "inactive"}:
            errors.append("status_invalid")
        data["status"] = status
        internal_code = raw.get("internal_code", "")
        if internal_code:
            try:
                normalized_code = normalize_code(internal_code, field="internal_code")
            except DomainValidationError:
                errors.append("internal_code_invalid")
            else:
                if normalized_code in parts_by_code:
                    errors.append("internal_code_exists")
                data["internal_code"] = normalized_code
        else:
            data["internal_code"] = None
        data["package"] = raw.get("package") or None
        data["description"] = raw.get("description") or None
        data["tags"] = _split_tags(raw.get("tags", ""))
        if category is not None and category.status == "active":
            inputs, parameter_errors = self._parameter_inputs(raw, definitions_for(category.id))
            errors.extend(parameter_errors)
            try:
                parameter_rows = CategoryService(self.db).validate_parameter_values(
                    session, category.id, inputs, require_required=True
                )
            except DomainValidationError as exc:
                if exc.code not in errors:
                    errors.append(exc.code)
            else:
                if not parameter_errors:
                    data["parameter_values"] = parameter_rows
        return data, errors

    def _parameter_inputs(
        self,
        raw: dict[str, str],
        definitions: dict[str, ParameterDefinition],
    ) -> tuple[list[ParameterValueInput], list[str]]:
        inputs: list[ParameterValueInput] = []
        errors: list[str] = []
        for target, value in raw.items():
            if not target.startswith(PARAM_TARGET_PREFIX) or not value:
                continue
            key = target[len(PARAM_TARGET_PREFIX) :]
            definition = definitions.get(key)
            if definition is None:
                errors.append(f"unknown_parameter_for_category:{key}")
                continue
            if definition.data_type == "boolean":
                lowered = value.strip().lower()
                if lowered in {"true", "1", "yes", "y"}:
                    inputs.append(ParameterValueInput(definition_id=definition.id, value=True))
                elif lowered in {"false", "0", "no", "n"}:
                    inputs.append(ParameterValueInput(definition_id=definition.id, value=False))
                else:
                    errors.append(f"invalid_parameter_value:{key}")
            elif definition.data_type == "number":
                parts = value.rsplit(None, 1)
                if len(parts) == 2:
                    numeric, unit = parts[0].strip(), parts[1].strip()
                else:
                    numeric, unit = value.strip(), None
                inputs.append(
                    ParameterValueInput(
                        definition_id=definition.id,
                        value=numeric,
                        unit=unit or None,
                    )
                )
            else:
                inputs.append(ParameterValueInput(definition_id=definition.id, value=value.strip()))
        return inputs, errors

    def _validate_part_update(
        self,
        raw: dict[str, str],
        *,
        options: ImportOptions,
        categories: dict[str, Category],
        manufacturers: dict[str, Manufacturer],
        parts_by_code: dict[str, Part],
        parts_by_pair: dict[tuple[str, str], list[Part]],
    ) -> tuple[dict[str, Any], list[str]]:
        errors: list[str] = []
        part: Part | None = None
        if options.match_field == "internal_code":
            raw_code = raw.get("internal_code", "")
            if not raw_code:
                errors.append("internal_code_required")
            else:
                try:
                    code = normalize_code(raw_code, field="internal_code")
                except DomainValidationError:
                    errors.append("internal_code_invalid")
                else:
                    part = parts_by_code.get(code)
                    if part is None:
                        errors.append("part_not_found")
        else:
            manufacturer_name = raw.get("manufacturer", "")
            mpn = raw.get("mpn", "")
            if not manufacturer_name or not mpn:
                errors.append("match_fields_required")
            else:
                manufacturer = manufacturers.get(_normalize_party_name(manufacturer_name))
                if manufacturer is None:
                    errors.append("manufacturer_not_found")
                else:
                    matches = parts_by_pair.get((manufacturer.id, normalize_mpn(mpn) or ""), [])
                    if not matches:
                        errors.append("part_not_found")
                    elif len(matches) > 1:
                        errors.append("ambiguous_part_match")
                    else:
                        part = matches[0]
        if part is None:
            return {
                "part_id": None,
                "revision": None,
                "updates": {},
            }, errors
        if part.status == "archived":
            errors.append("part_archived")
        updates: dict[str, Any] = {}
        for field in options.update_fields:
            value = raw.get(field, "")
            if field == "name":
                if not value:
                    errors.append("name_required")
                else:
                    updates["name"] = value
            elif field == "manufacturer":
                if not value:
                    updates["manufacturer_id"] = None
                else:
                    manufacturer = manufacturers.get(_normalize_party_name(value))
                    if manufacturer is None:
                        errors.append("manufacturer_not_found")
                    else:
                        updates["manufacturer_id"] = manufacturer.id
            elif field == "mpn":
                updates["mpn"] = value or None
            elif field in {"package", "description"}:
                updates[field] = value or None
            elif field == "min_stock":
                if not value:
                    updates["min_stock"] = None
                else:
                    try:
                        parse_scaled_quantity(value, part.quantity_scale, "min_stock")
                    except ValueError:
                        errors.append("min_stock_invalid")
                    else:
                        updates["min_stock"] = value
            elif field == "tags":
                updates["tags"] = _split_tags(value)
            elif field == "status":
                if value not in {"active", "inactive"}:
                    errors.append("status_invalid")
                else:
                    if value == "active" and part.category.status != "active":
                        errors.append("category_disabled")
                    updates["status"] = value
        final_manufacturer_id = updates.get("manufacturer_id", part.manufacturer_id)
        final_mpn = normalize_mpn(updates["mpn"]) if "mpn" in updates else part.mpn_normalized
        if final_manufacturer_id and final_mpn:
            matches = parts_by_pair.get((final_manufacturer_id, final_mpn), [])
            if any(candidate.id != part.id for candidate in matches):
                errors.append("duplicate_candidate")
        return {
            "part_id": part.id,
            "revision": part.revision,
            "updates": updates,
        }, errors

    def _load_bom_target(self, session: Session, version_id: str) -> BomVersion:
        version = session.scalar(
            select(BomVersion)
            .options(
                joinedload(BomVersion.bom).joinedload(Bom.project),
                selectinload(BomVersion.items),
            )
            .where(BomVersion.id == version_id)
        )
        if version is None:
            raise NotFoundError("BOM version not found", code="bom_version_not_found")
        if version.bom.project.status != "active":
            raise ConflictError(
                "project_archived",
                "BOM import requires an active project",
            )
        if version.state != "draft":
            raise ConflictError(
                "bom_version_locked",
                "BOM imports can only target a draft version",
                details={"state": version.state},
            )
        return version

    def _plan_bom(
        self,
        session: Session,
        rows: list[tuple[int, dict[str, str]]],
        options: ImportOptions,
    ) -> list[ImportRowView]:
        target = self._load_bom_target(session, options.bom_version_id or "")
        seen_tokens: set[str] = set()
        for existing in target.items:
            seen_tokens.update(designator_tokens(existing.designators))
        results: list[ImportRowView] = []

        def clean_optional(
            value: str | None, field: str, max_length: int, errors: list[str]
        ) -> str | None:
            try:
                return _clean_text(value, field, max_length)
            except DomainValidationError:
                errors.append(f"{field}_too_long")
                return None

        for row_number, row in rows:
            raw = self._raw_values(row, options.field_mapping)
            errors: list[str] = []
            warnings: list[str] = []
            raw_internal_code = clean_optional(
                raw.get("internal_code"), "internal_code", 64, errors
            )
            raw_mpn = clean_optional(raw.get("mpn"), "mpn", 200, errors)
            raw_manufacturer = clean_optional(raw.get("manufacturer"), "manufacturer", 160, errors)
            raw_name = clean_optional(raw.get("name"), "name", 500, errors)
            raw_package = clean_optional(raw.get("package"), "package", 200, errors)
            designators_value = raw.get("designators", "").strip()
            if len(designators_value) > 1000:
                errors.append("designators_too_long")
            designators = normalize_designators(designators_value)
            if designators and has_duplicate_designators(designators):
                errors.append("duplicate_bom_designator")

            quantity_value: str | None = None
            quantity_scale: int | None = None
            quantity_text = raw.get("quantity", "").strip()
            if not quantity_text:
                errors.append("quantity_required")
            else:
                try:
                    parsed_quantity, quantity_scale = parse_bom_quantity(quantity_text)
                except DomainValidationError:
                    errors.append("quantity_invalid")
                else:
                    quantity_value = format_scaled(parsed_quantity, quantity_scale)

            match = match_bom_part(
                session,
                raw_internal_code=raw_internal_code,
                raw_manufacturer=raw_manufacturer,
                raw_mpn=raw_mpn,
            )
            warnings.extend(match.warnings)
            part = match.part
            raw_unit_value = raw.get("unit", "").strip()
            unit_value: str | None
            if raw_unit_value:
                try:
                    unit_value = clean_unit(raw_unit_value)
                except DomainValidationError:
                    errors.append("unit_invalid")
                    unit_value = part.base_unit if part is not None else "pcs"
            else:
                unit_value = part.base_unit if part is not None else "pcs"
            if (
                raw_unit_value
                and unit_value is not None
                and part is not None
                and unit_value != part.base_unit
            ):
                try:
                    convert_inventory_decimal(Decimal(1), unit_value, part.base_unit)
                except ValueError:
                    warnings.append("unit_incompatible")
                else:
                    warnings.append("unit_conversion_required")
            if not any(
                (
                    part is not None,
                    designators,
                    raw_internal_code,
                    raw_mpn,
                    raw_name,
                )
            ):
                errors.append("bom_item_identification_required")

            tokens = set(designator_tokens(designators))
            if tokens & seen_tokens:
                errors.append("duplicate_bom_designator")
            if not errors:
                seen_tokens.update(tokens)
            candidates = [
                {
                    "part_id": candidate.id,
                    "internal_code": candidate.internal_code,
                    "name": candidate.name,
                    "manufacturer_name": (
                        candidate.manufacturer.name if candidate.manufacturer is not None else None
                    ),
                    "mpn": candidate.mpn,
                    "package": candidate.package,
                    "base_unit": candidate.base_unit,
                    "status": candidate.status,
                }
                for candidate in match.candidates
            ]
            data = {
                "part_id": part.id if part is not None else None,
                "designators": designators,
                "quantity": quantity_value,
                "quantity_scale": quantity_scale,
                "unit": unit_value,
                "raw_internal_code": raw_internal_code,
                "raw_manufacturer": raw_manufacturer,
                "raw_mpn": raw_mpn,
                "raw_name": raw_name,
                "raw_package": raw_package,
                "candidates": candidates,
            }
            results.append(
                ImportRowView(
                    row_number=row_number,
                    action="create" if not errors else "error",
                    can_commit=not errors,
                    errors=errors,
                    warnings=list(dict.fromkeys(warnings)),
                    data=data,
                )
            )
        return results

    def _plan_opening_stock(
        self,
        session: Session,
        rows: list[tuple[int, dict[str, str]]],
        options: ImportOptions,
        source_hash: str | None,
        exclude_job_id: str | None,
    ) -> tuple[list[ImportRowView], bool]:
        parts_by_code = {part.internal_code: part for part in session.scalars(select(Part)).all()}
        locations = {
            location.code: location for location in session.scalars(select(Location)).all()
        }
        duplicate_file = False
        if source_hash:
            statement = select(ImportJob.id).where(
                ImportJob.type == "opening_stock",
                ImportJob.source_hash == source_hash,
                ImportJob.status == "committed",
            )
            if exclude_job_id:
                statement = statement.where(ImportJob.id != exclude_job_id)
            duplicate_file = bool(session.scalar(statement.limit(1)))
        seen: set[tuple[str, str, str]] = set()
        results: list[ImportRowView] = []
        for row_number, row in rows:
            raw = self._raw_values(row, options.field_mapping)
            errors: list[str] = []
            part: Part | None = None
            location: Location | None = None
            data: dict[str, Any] = {}
            internal_code = raw.get("internal_code", "")
            if not internal_code:
                errors.append("internal_code_required")
            else:
                try:
                    code = normalize_code(internal_code, field="internal_code")
                except DomainValidationError:
                    errors.append("internal_code_invalid")
                else:
                    part = parts_by_code.get(code)
                    if part is None:
                        errors.append("part_not_found")
                    elif part.status != "active":
                        errors.append("part_not_active")
                    else:
                        data["part_id"] = part.id
                        data["internal_code"] = part.internal_code
            location_code = raw.get("location_code", "")
            if not location_code:
                errors.append("location_code_required")
            else:
                try:
                    code = normalize_code(location_code, field="location_code")
                except DomainValidationError:
                    errors.append("location_code_invalid")
                else:
                    location = locations.get(code)
                    if location is None:
                        errors.append("location_not_found")
                    elif location.status != "active":
                        errors.append("location_disabled")
                    else:
                        data["location_id"] = location.id
                        data["location_code"] = location.code
            lot_code = raw.get("lot_code", "")
            if not lot_code:
                errors.append("lot_code_required")
            else:
                data["lot_code"] = lot_code[:128]
            quantity = raw.get("quantity", "")
            if not quantity:
                errors.append("quantity_required")
            elif part is None:
                errors.append("quantity_not_validated")
            else:
                try:
                    parsed_quantity = parse_scaled_quantity(
                        quantity, part.quantity_scale, "quantity"
                    )
                    if parsed_quantity <= 0:
                        raise ValueError("must be positive")
                except ValueError:
                    errors.append("quantity_invalid")
                else:
                    data["quantity"] = quantity
                    data["base_unit"] = part.base_unit
            try:
                received_at = _parse_datetime(raw.get("received_at", ""), "received_at")
                mfg_date = _parse_date(raw.get("mfg_date", ""), "mfg_date")
                expiry_date = _parse_date(raw.get("expiry_date", ""), "expiry_date")
                if expiry_date is not None and mfg_date is not None and expiry_date < mfg_date:
                    errors.append("expiry_before_mfg")
            except DomainValidationError:
                errors.append("date_invalid")
                received_at = None
                mfg_date = None
                expiry_date = None
            data.update(
                {
                    "external_lot": raw.get("external_lot") or None,
                    "source": raw.get("source") or None,
                    "received_at": received_at.isoformat() if received_at else None,
                    "mfg_date": mfg_date.isoformat() if mfg_date else None,
                    "expiry_date": expiry_date.isoformat() if expiry_date else None,
                    "note": raw.get("note") or None,
                    "reason": raw.get("reason") or "Opening stock import",
                }
            )
            if part is not None and location is not None and lot_code:
                key = (part.id, location.id, lot_code)
                if key in seen:
                    errors.append("duplicate_row")
                else:
                    seen.add(key)
            if duplicate_file:
                errors.append("duplicate_import_file")
            results.append(
                ImportRowView(
                    row_number=row_number,
                    action="create" if not errors else "error",
                    can_commit=not errors,
                    errors=errors,
                    data=data,
                )
            )
        return results, duplicate_file

    # ------------------------------------------------------------------ commit
    def _apply_bom_import(
        self,
        session: Session,
        ctx: ServiceContext,
        job_id: str,
        version_id: str,
        selected: list[ImportRowView],
    ) -> list[ImportRowResult]:
        target = self._load_bom_target(session, version_id)
        seen_tokens: set[str] = set()
        for existing in target.items:
            seen_tokens.update(designator_tokens(existing.designators))
        next_sort_order = max((item.sort_order for item in target.items), default=-1) + 1
        results: list[ImportRowResult] = []
        for row in selected:
            data = row.data
            quantity_value = data.get("quantity")
            quantity_scale = data.get("quantity_scale")
            if not quantity_value or quantity_scale is None:
                raise ConflictError(
                    "bom_import_row_invalid",
                    "BOM import row has no valid quantity",
                    details={"row_number": row.row_number},
                )
            try:
                quantity, scale = parse_bom_quantity(str(quantity_value), int(quantity_scale))
            except DomainValidationError as exc:
                raise ConflictError(
                    "bom_import_row_invalid",
                    "BOM import row quantity is no longer valid",
                    details={"row_number": row.row_number},
                ) from exc
            designators = normalize_designators(data.get("designators"))
            tokens = set(designator_tokens(designators))
            if has_duplicate_designators(designators) or tokens & seen_tokens:
                raise ConflictError(
                    "duplicate_bom_designator",
                    "BOM import row duplicates an existing designator",
                    details={"row_number": row.row_number},
                )
            part_id = data.get("part_id")
            if part_id:
                part = session.get(Part, part_id)
                if part is None or part.status == "archived":
                    raise ConflictError(
                        "bom_import_part_unavailable",
                        "A matched part for the BOM import is no longer available",
                        details={"row_number": row.row_number, "part_id": part_id},
                    )
            try:
                unit = clean_unit(data.get("unit"))
            except DomainValidationError as exc:
                raise ConflictError(
                    "bom_import_row_invalid",
                    "BOM import row has no valid unit",
                    details={"row_number": row.row_number},
                ) from exc
            if unit is None:
                raise ConflictError(
                    "bom_import_row_invalid",
                    "BOM import row has no unit",
                    details={"row_number": row.row_number},
                )
            item = BomItem(
                bom_version_id=target.id,
                part_id=part_id,
                designators=designators,
                quantity=quantity,
                quantity_scale=scale,
                unit=unit,
                raw_internal_code=_clean_text(
                    data.get("raw_internal_code"), "raw_internal_code", 64
                ),
                raw_manufacturer=_clean_text(data.get("raw_manufacturer"), "raw_manufacturer", 160),
                raw_mpn=_clean_text(data.get("raw_mpn"), "raw_mpn", 200),
                raw_name=_clean_text(data.get("raw_name"), "raw_name", 500),
                raw_package=_clean_text(data.get("raw_package"), "raw_package", 200),
                sort_order=next_sort_order,
                snapshot_json=None,
            )
            session.add(item)
            _flush(session)
            record_audit(
                session,
                ctx,
                action="bom_item.import",
                target_type="bom_item",
                target_id=item.id,
                summary="Imported BOM item",
                details={
                    "bom_version_id": target.id,
                    "import_job_id": job_id,
                    "row_number": row.row_number,
                    "part_id": part_id,
                },
            )
            seen_tokens.update(tokens)
            next_sort_order += 1
            results.append(
                ImportRowResult(
                    row_number=row.row_number,
                    status="created",
                    ref_id=item.id,
                )
            )
        _flush(session)
        return results

    def commit(
        self,
        ctx: ServiceContext,
        job_id: str,
        request: ImportCommitRequest,
    ) -> ImportCommitResponse:
        job_view = self.get_job(job_id)
        if job_view.status == "committed" and job_view.result_json:
            return ImportCommitResponse.model_validate(job_view.result_json)
        if job_view.status != "previewed":
            raise ConflictError(
                "import_job_not_committable",
                "Only previewed import jobs can be committed",
            )
        options = ImportOptions.model_validate(job_view.policy_json)
        # The job's stored file path is the authority.
        with self.db.session() as session:
            job = session.get(ImportJob, job_id)
            if job is None:
                raise NotFoundError("Import job not found", code="import_job_not_found")
            file_path = self.settings.data_dir / job.file_path
            source_hash = job.source_hash
            import_type = job.type
            extension = Path(job.file_path).suffix.lower()
        if not file_path.is_file():
            raise NotFoundError(
                "The uploaded import file is no longer available",
                code="import_file_missing",
            )
        parsed = self._read_file(file_path, extension)
        selected_requested = request.selected_rows

        def operation(session: Session) -> ImportCommitResponse:
            job = session.get(ImportJob, job_id)
            if job is None:
                raise NotFoundError("Import job not found", code="import_job_not_found")
            if job.status == "committed" and job.result_json:
                return ImportCommitResponse.model_validate(job.result_json)
            if job.status != "previewed":
                raise ConflictError(
                    "import_job_not_committable",
                    "Only previewed import jobs can be committed",
                )
            rows, duplicate_file = self._plan_rows(
                session,
                import_type=import_type,
                rows=parsed.rows,
                options=options,
                source_hash=source_hash,
                exclude_job_id=job_id,
            )
            if import_type == "opening_stock" and duplicate_file:
                raise ConflictError(
                    "duplicate_import_file",
                    "This opening-stock file was already committed",
                )
            by_number = {row.row_number: row for row in rows}
            if selected_requested is None:
                selected = [row for row in rows if row.can_commit]
                if not selected:
                    raise DomainValidationError(
                        "No valid rows are available to commit",
                        code="no_import_rows_selected",
                    )
            else:
                selected_numbers = list(dict.fromkeys(selected_requested))
                if not selected_numbers:
                    raise DomainValidationError(
                        "selected_rows must not be empty",
                        code="no_import_rows_selected",
                    )
                selected = []
                invalid: list[dict[str, Any]] = []
                for number in selected_numbers:
                    row = by_number.get(number)
                    if row is None:
                        invalid.append({"row_number": number, "errors": ["row_not_found"]})
                    elif not row.can_commit:
                        invalid.append({"row_number": number, "errors": row.errors})
                    else:
                        selected.append(row)
                if invalid:
                    raise ConflictError(
                        "import_selection_invalid",
                        "Selected rows are not all valid for commit",
                        details={"invalid_rows": invalid},
                    )
            claim = session.execute(
                update(ImportJob)
                .where(ImportJob.id == job_id, ImportJob.status == "previewed")
                .values(status="committed", committed_at=datetime.now(UTC))
                .execution_options(synchronize_session=False)
            )
            if claim.rowcount != 1:
                raise RetryableTransaction()
            result_rows: list[ImportRowResult] = []
            if import_type == "parts":
                for row in selected:
                    if row.action == "create":
                        part_id = self._apply_part_create(
                            session, ctx, row.data, job_id, row.row_number
                        )
                        result_rows.append(
                            ImportRowResult(
                                row_number=row.row_number,
                                status="created",
                                ref_id=part_id,
                            )
                        )
                    else:
                        part_id = self._apply_part_update(
                            session, ctx, row.data, job_id, row.row_number
                        )
                        result_rows.append(
                            ImportRowResult(
                                row_number=row.row_number,
                                status="updated",
                                ref_id=part_id,
                            )
                        )
            elif import_type == "opening_stock":
                inventory = InventoryService(self.db)
                for row in selected:
                    payload = ReceiveRequest.model_validate(row.data)
                    response = inventory.receive_in_session(
                        session,
                        ctx,
                        payload,
                        import_job_id=job_id,
                        import_row_number=row.row_number,
                        audit=True,
                    )
                    result_rows.append(
                        ImportRowResult(
                            row_number=row.row_number,
                            status="created",
                            ref_id=response.movement.id,
                        )
                    )
            else:
                assert options.bom_version_id is not None
                result_rows = self._apply_bom_import(
                    session,
                    ctx,
                    job_id,
                    options.bom_version_id,
                    selected,
                )
            committed = ImportCommitResponse(
                job_id=job_id,
                import_type=import_type,  # type: ignore[arg-type]
                status="committed",
                applied_rows=len(result_rows),
                failed_rows=0,
                rows=result_rows,
            )
            record_audit(
                session,
                ctx,
                action="import.commit",
                target_type="import_job",
                target_id=job_id,
                summary=f"Committed {import_type} import",
                details={
                    "rows": len(result_rows),
                    "source_hash": source_hash,
                    "filename": job.original_filename,
                },
            )
            session.expire(job)
            job = session.get(ImportJob, job_id)
            assert job is not None
            job.result_json = committed.model_dump(mode="json")
            _flush(session)
            return committed

        return self.db.run_write(operation)

    def _apply_part_create(
        self,
        session: Session,
        ctx: ServiceContext,
        data: dict[str, Any],
        job_id: str,
        row_number: int,
    ) -> str:
        category = session.get(Category, data["category_id"])
        if category is None or category.status != "active":
            raise ConflictError("category_disabled", "Import row target category is unavailable")
        manufacturer_id = data.get("manufacturer_id")
        if manufacturer_id is not None:
            manufacturer = session.get(Manufacturer, manufacturer_id)
            if manufacturer is None or manufacturer.status != "active":
                raise ConflictError(
                    "manufacturer_disabled", "Import row manufacturer is unavailable"
                )
        internal_code = data.get("internal_code")
        if internal_code:
            if session.scalar(select(Part.id).where(Part.internal_code == internal_code)):
                raise ConflictError("internal_code_exists", "Internal part code is already in use")
        else:
            internal_code = PartService(self.db).allocate_internal_code(session)
        mpn = _clean_text(data.get("mpn"), "mpn", 200)
        try:
            min_stock = (
                parse_scaled_quantity(data["min_stock"], int(data["quantity_scale"]), "min_stock")
                if data.get("min_stock") is not None
                else None
            )
        except ValueError as exc:
            raise DomainValidationError(str(exc), code="invalid_min_stock") from exc
        tags = _resolve_tags(session, data.get("tags") or [])
        part = Part(
            internal_code=internal_code,
            name=_clean_required_text(data["name"], "name", 200),
            category_id=category.id,
            manufacturer_id=manufacturer_id,
            mpn=mpn,
            mpn_normalized=normalize_mpn(mpn),
            package=_clean_text(data.get("package"), "package", 100),
            description=_clean_text(data.get("description"), "description", 10000),
            base_unit=data["base_unit"],
            quantity_scale=int(data["quantity_scale"]),
            min_stock=min_stock,
            status=data.get("status") or "active",
            revision=1,
        )
        session.add(part)
        _flush(session)
        part.tags = tags
        for row in data.get("parameter_values") or []:
            session.add(ParameterValue(part_id=part.id, **row))
        record_audit(
            session,
            ctx,
            action="part.create",
            target_type="part",
            target_id=part.id,
            summary=f"Created part {internal_code} by import",
            details={"import_job_id": job_id, "row_number": row_number},
        )
        _flush(session)
        return part.id

    def _apply_part_update(
        self,
        session: Session,
        ctx: ServiceContext,
        data: dict[str, Any],
        job_id: str,
        row_number: int,
    ) -> str:
        part_id = data.get("part_id")
        if not part_id:
            raise ConflictError("part_not_found", "Import target part is missing")
        part = session.get(Part, part_id)
        if part is None:
            raise NotFoundError("Part not found", code="part_not_found")
        if part.revision != data.get("revision"):
            raise ConflictError(
                "part_revision_conflict",
                "Import target part changed after preview",
            )
        updates = data.get("updates") or {}
        column_updates: dict[str, Any] = {}
        tags: list[Tag] | None = None
        if "name" in updates:
            column_updates["name"] = updates["name"]
        if "manufacturer_id" in updates:
            manufacturer_id = updates["manufacturer_id"]
            if manufacturer_id is not None:
                manufacturer = session.get(Manufacturer, manufacturer_id)
                if manufacturer is None or manufacturer.status != "active":
                    raise ConflictError(
                        "manufacturer_disabled", "Import manufacturer is unavailable"
                    )
            column_updates["manufacturer_id"] = manufacturer_id
        if "mpn" in updates:
            mpn = _clean_text(updates["mpn"], "mpn", 200)
            column_updates["mpn"] = mpn
            column_updates["mpn_normalized"] = normalize_mpn(mpn)
        if "package" in updates:
            column_updates["package"] = updates["package"]
        if "description" in updates:
            column_updates["description"] = updates["description"]
        if "min_stock" in updates:
            raw_min = updates["min_stock"]
            try:
                column_updates["min_stock"] = (
                    parse_scaled_quantity(raw_min, part.quantity_scale, "min_stock")
                    if raw_min is not None
                    else None
                )
            except ValueError as exc:
                raise DomainValidationError(str(exc), code="invalid_min_stock") from exc
        if "status" in updates:
            if updates["status"] == "active" and part.category.status != "active":
                raise ConflictError(
                    "category_disabled", "Part cannot be active in a disabled category"
                )
            column_updates["status"] = updates["status"]
        if "tags" in updates:
            tags = _resolve_tags(session, updates["tags"] or [])
        result = session.execute(
            update(Part)
            .where(Part.id == part.id, Part.revision == data["revision"])
            .values(
                revision=Part.revision + 1,
                **column_updates,
            )
            .execution_options(synchronize_session=False)
        )
        if result.rowcount != 1:
            raise ConflictError(
                "part_revision_conflict",
                "Import target part changed after preview",
            )
        if tags is not None:
            session.execute(delete(part_tags).where(part_tags.c.part_id == part.id))
            if tags:
                session.execute(
                    part_tags.insert(),
                    [{"part_id": part.id, "tag_id": tag.id} for tag in tags],
                )
        record_audit(
            session,
            ctx,
            action="part.update",
            target_type="part",
            target_id=part.id,
            summary=f"Updated part {part.internal_code} by import",
            details={
                "import_job_id": job_id,
                "row_number": row_number,
                "changed": sorted(updates),
            },
        )
        _flush(session)
        return part.id
