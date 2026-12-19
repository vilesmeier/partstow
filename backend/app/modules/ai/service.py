"""AI provider configuration, task lifecycle, review and application services."""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime, timedelta
from typing import Any

from pydantic import BaseModel, ValidationError
from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.context import ServiceContext
from app.core.db import Database
from app.core.errors import (
    AppError,
    ConflictError,
    DomainValidationError,
    ForbiddenError,
    NotFoundError,
)
from app.core.pagination import PageParams
from app.core.schemas import Page, make_page
from app.models import (
    AiExtractionCandidate,
    AiJob,
    AppSetting,
    ExternalDataRecord,
)
from app.modules.ai.normalization import normalize_candidate_value
from app.modules.ai.providers import (
    AiProviderError,
    OpenAiCompatibleProvider,
    ProviderResponse,
    parse_json_object,
)
from app.modules.ai.schemas import (
    AiCompareSummaryRequest,
    AiCompareSummaryResponse,
    AiConnectionTestResult,
    AiDatasheetParseRequest,
    AiExtractionApplyRequest,
    AiExtractionCandidateUpdate,
    AiExtractionCandidateView,
    AiJobDetail,
    AiJobView,
    AiPartCandidateRequest,
    AiProviderConfigUpdate,
    AiProviderInfo,
    AiPublicInfo,
    AiSearchRequest,
    AiSearchResponse,
)
from app.modules.attachment.service import AttachmentService
from app.modules.audit.service import record_audit
from app.modules.category.service import CategoryService
from app.modules.material.part_service import PartService
from app.modules.material.schemas import ParameterValueInput, PartUpdate
from app.modules.system.service import get_setting_value

logger = logging.getLogger("partstow.ai")

AI_PROVIDER_KEY = "openai_compatible"
AI_PROVIDER_DISPLAY = "OpenAI-compatible"
AI_SETTING_KEY = "ai_provider_config"
AI_TASK_NAMES = ("part_candidate", "extraction", "search", "comparison")


def _utcnow() -> datetime:
    return datetime.now(UTC)


def _json_safe(value: Any) -> Any:
    if isinstance(value, BaseModel):
        value = value.model_dump(mode="json")
    return json.loads(json.dumps(value, ensure_ascii=False, default=str))


class AiService:
    def __init__(self, db: Database, settings: Settings) -> None:
        self.db = db
        self.settings = settings
        self.provider = OpenAiCompatibleProvider(settings)
        self.transport = None

    # ------------------------------------------------------------------ configuration
    @staticmethod
    def _raw_config(session: Session) -> dict[str, Any]:
        value = get_setting_value(session, AI_SETTING_KEY, {})
        return dict(value) if isinstance(value, dict) else {}

    def _configured(self) -> bool:
        return self.settings.ai_configured

    def _effective_enabled(self, session: Session, raw: dict[str, Any] | None = None) -> bool:
        config = raw if raw is not None else self._raw_config(session)
        value = config.get("enabled")
        return bool(value) if isinstance(value, bool) else bool(self.settings.ai_enabled)

    def _base_task_models(self) -> dict[str, str]:
        base = self.settings.ai_model
        overrides = {
            "part_candidate": self.settings.ai_model_part_candidate,
            "extraction": self.settings.ai_model_extraction,
            "search": self.settings.ai_model_search,
            "comparison": self.settings.ai_model_comparison,
        }
        result: dict[str, str] = {}
        for task in AI_TASK_NAMES:
            result[task] = overrides.get(task) or base or ""
        return result

    def _task_models(self, session: Session, raw: dict[str, Any] | None = None) -> dict[str, str]:
        config = raw if raw is not None else self._raw_config(session)
        models = self._base_task_models()
        stored = config.get("task_models")
        if isinstance(stored, dict):
            for task in AI_TASK_NAMES:
                value = stored.get(task)
                if isinstance(value, str) and value.strip():
                    models[task] = value.strip()
        return models

    def model_for_task(self, session: Session, task: str) -> str | None:
        models = self._task_models(session)
        return models.get(task) or self.settings.ai_model

    def _data_policy(self, session: Session, raw: dict[str, Any] | None = None) -> str:
        config = raw if raw is not None else self._raw_config(session)
        value = config.get("data_policy")
        if isinstance(value, str) and value.strip():
            return value.strip()
        return self.settings.ai_data_policy

    def provider_info(self) -> AiProviderInfo:
        with self.db.session() as session:
            raw = self._raw_config(session)
            enabled = self._effective_enabled(session, raw)
            models = self._task_models(session, raw)
            data_policy = self._data_policy(session, raw)
        configured = self._configured()
        notes: list[str] = []
        if configured:
            notes.append(
                "Only text explicitly confirmed by the user is sent to the configured provider."
            )
            notes.append(
                "Datasheet OCR/vision is not enabled in this build; PDF text-layer extraction "
                "is local."
            )
        else:
            notes.append(
                "Set PARTSTOW_AI_API_BASE and PARTSTOW_AI_MODEL (and an API key when required) "
                "on the server, then restart."
            )
        return AiProviderInfo(
            provider=AI_PROVIDER_KEY,
            display_name=AI_PROVIDER_DISPLAY,
            configured=configured,
            enabled=enabled,
            available=configured and enabled,
            api_base=self.settings.ai_api_base,
            api_key_configured=bool(self.settings.ai_api_key),
            credential_source="environment/file" if self.settings.ai_api_key else "none",
            default_model=self.settings.ai_model,
            task_models=models,
            capabilities={
                "text": True,
                "pdf_text_layer": True,
                "image": False,
                "ocr": False,
            },
            data_policy=data_policy,
            limits={
                "connect_timeout_seconds": self.settings.ai_connect_timeout_seconds,
                "request_timeout_seconds": self.settings.ai_request_timeout_seconds,
                "max_retries": self.settings.ai_max_retries,
                "max_concurrency": self.settings.ai_max_concurrency,
                "max_input_chars": self.settings.ai_max_input_chars,
                "max_output_tokens": self.settings.ai_max_output_tokens,
                "max_pdf_pages": self.settings.ai_max_pdf_pages,
                "max_pdf_bytes": self.settings.ai_max_pdf_bytes,
                "job_retention_days": self.settings.ai_job_retention_days,
            },
            notes=notes,
        )

    def update_provider_config(
        self, ctx: ServiceContext, payload: AiProviderConfigUpdate
    ) -> AiProviderInfo:
        fields = payload.model_fields_set
        if not fields:
            return self.provider_info()
        task_models: dict[str, str] | None = None
        if "task_models" in fields:
            if payload.task_models is None:
                task_models = {}
            else:
                cleaned: dict[str, str] = {}
                for task, model in payload.task_models.items():
                    if task not in AI_TASK_NAMES:
                        raise DomainValidationError(
                            f"Unknown AI task {task!r}", code="invalid_ai_task"
                        )
                    value = str(model).strip()
                    if not value or len(value) > 160:
                        raise DomainValidationError(
                            "AI model names must be 1-160 characters", code="invalid_ai_model"
                        )
                    cleaned[task] = value
                task_models = cleaned

        def operation(session: Session) -> None:
            row = session.get(AppSetting, AI_SETTING_KEY)
            config = (
                dict(row.value_json) if row is not None and isinstance(row.value_json, dict) else {}
            )
            if "enabled" in fields and payload.enabled is not None:
                config["enabled"] = payload.enabled
            if task_models is not None:
                config["task_models"] = task_models
            if "data_policy" in fields and payload.data_policy is not None:
                value = payload.data_policy.strip()
                if not value or len(value) > 2000:
                    raise DomainValidationError(
                        "AI data policy must be 1-2000 characters", code="invalid_ai_policy"
                    )
                config["data_policy"] = value
            if row is None:
                session.add(AppSetting(key=AI_SETTING_KEY, value_json=config))
            else:
                row.value_json = config
            record_audit(
                session,
                ctx,
                action="ai.provider.update",
                target_type="settings",
                target_id=AI_SETTING_KEY,
                summary="Updated AI provider configuration",
                details={"changed": sorted(fields)},
            )

        self.db.run_write(operation)
        return self.provider_info()

    def public_info(self) -> AiPublicInfo:
        info = self.provider_info()
        return AiPublicInfo(
            provider=info.provider,
            configured=info.configured,
            enabled=info.enabled,
            available=info.available,
            capabilities=info.capabilities,
            data_policy=info.data_policy,
            limits=info.limits,
            notes=info.notes,
        )

    def _require_available(self, session: Session) -> tuple[dict[str, Any], bool]:
        raw = self._raw_config(session)
        if not self._configured():
            raise AppError(
                "ai_not_configured",
                "AI provider is not configured on the server",
                status_code=409,
            )
        if not self._effective_enabled(session, raw):
            raise AppError("ai_disabled", "AI features are disabled", status_code=409)
        return raw, True

    def _assert_available_now(self) -> None:
        with self.db.session() as session:
            self._require_available(session)

    def _require_confirmation(self, confirm_send: bool) -> None:
        if not confirm_send:
            raise DomainValidationError(
                "Confirm that the selected data may be sent to the configured AI provider",
                code="ai_confirmation_required",
            )

    # ------------------------------------------------------------------ jobs
    def _job_view(self, job: AiJob) -> AiJobView:
        return AiJobView(
            id=job.id,
            kind=job.kind,
            status=job.status,
            provider=job.provider,
            model=job.model,
            task=job.task,
            part_id=job.part_id,
            attachment_id=job.attachment_id,
            error_code=job.error_code,
            error_message=job.error_message,
            usage=job.usage_json,
            created_at=job.created_at,
            started_at=job.started_at,
            finished_at=job.finished_at,
        )

    @staticmethod
    def _job_detail(job: AiJob) -> AiJobDetail:
        return AiJobDetail(
            id=job.id,
            kind=job.kind,
            status=job.status,
            provider=job.provider,
            model=job.model,
            task=job.task,
            part_id=job.part_id,
            attachment_id=job.attachment_id,
            error_code=job.error_code,
            error_message=job.error_message,
            usage=job.usage_json,
            created_at=job.created_at,
            started_at=job.started_at,
            finished_at=job.finished_at,
            request_id=job.request_id,
            result=job.result_json,
        )

    def _create_job(
        self,
        ctx: ServiceContext,
        *,
        kind: str,
        task: str,
        input_json: dict[str, Any],
        part_id: str | None = None,
        attachment_id: str | None = None,
        status: str = "queued",
        check_available: bool = True,
    ) -> tuple[str, str | None]:
        safe_input = _json_safe(input_json)
        if len(json.dumps(safe_input, ensure_ascii=False)) > 200_000:
            raise DomainValidationError("AI task input is too large", code="ai_input_too_large")
        now = _utcnow()

        def operation(session: Session) -> tuple[str, str | None]:
            if check_available:
                self._require_available(session)
            model = self.model_for_task(session, task)
            job = AiJob(
                kind=kind,
                status=status,
                provider=AI_PROVIDER_KEY,
                model=model,
                task=task,
                actor_id=ctx.actor_id,
                part_id=part_id,
                attachment_id=attachment_id,
                request_id=ctx.request_id,
                input_json=safe_input,
                started_at=now if status == "running" else None,
            )
            session.add(job)
            session.flush()
            return job.id, model

        return self.db.run_write(operation)

    def list_jobs(
        self,
        *,
        page: PageParams,
        kind: str | None = None,
        status: str | None = None,
        actor_id: str | None = None,
        is_admin: bool = False,
    ) -> Page[AiJobView]:
        if status is not None and status not in {"queued", "running", "completed", "failed"}:
            raise DomainValidationError("Unknown AI job status", code="invalid_ai_job_status")
        with self.db.session() as session:
            conditions = []
            if kind:
                conditions.append(AiJob.kind == kind)
            if status:
                conditions.append(AiJob.status == status)
            if actor_id and not is_admin:
                conditions.append(AiJob.actor_id == actor_id)
            total = session.scalar(select(func.count()).select_from(AiJob).where(*conditions)) or 0
            jobs = session.scalars(
                select(AiJob)
                .where(*conditions)
                .order_by(AiJob.created_at.desc(), AiJob.id)
                .offset(page.offset)
                .limit(page.page_size)
            ).all()
            return make_page(
                [self._job_view(job) for job in jobs], total, page.page, page.page_size
            )

    def get_job(
        self, job_id: str, *, actor_id: str | None = None, is_admin: bool = False
    ) -> AiJobDetail:
        with self.db.session() as session:
            job = session.get(AiJob, job_id)
            if job is None:
                raise NotFoundError("AI job not found", code="ai_job_not_found")
            if not is_admin and actor_id and job.actor_id != actor_id:
                raise ForbiddenError("AI job belongs to another user")
            return self._job_detail(job)

    def claim_queued_jobs(self, limit: int = 4) -> list[str]:
        now = _utcnow()

        def operation(session: Session) -> list[str]:
            ids = list(
                session.scalars(
                    select(AiJob.id)
                    .where(AiJob.status == "queued")
                    .order_by(AiJob.created_at, AiJob.id)
                    .limit(limit)
                ).all()
            )
            claimed: list[str] = []
            for job_id in ids:
                result = session.execute(
                    update(AiJob)
                    .where(AiJob.id == job_id, AiJob.status == "queued")
                    .values(status="running", started_at=now)
                    .execution_options(synchronize_session=False)
                )
                if result.rowcount == 1:
                    claimed.append(job_id)
            return claimed

        return self.db.run_write(operation)

    def recover_stale_jobs(self, minutes: int = 15) -> int:
        cutoff = _utcnow() - timedelta(minutes=minutes)

        def operation(session: Session) -> int:
            result = session.execute(
                update(AiJob)
                .where(AiJob.status == "running", AiJob.started_at < cutoff)
                .values(status="queued", started_at=None)
            )
            return int(result.rowcount or 0)

        return self.db.run_write(operation)

    def _complete_job(
        self,
        job_id: str,
        result: dict[str, Any] | None,
        usage: dict[str, Any] | None = None,
    ) -> None:
        safe_result = _json_safe(result) if result is not None else None

        def operation(session: Session) -> None:
            job = session.get(AiJob, job_id)
            if job is None:
                return
            job.status = "completed"
            job.result_json = safe_result
            job.usage_json = _json_safe(usage) if usage is not None else None
            job.error_code = None
            job.error_message = None
            job.finished_at = _utcnow()
            session.flush()

        self.db.run_write(operation)

    def _fail_job(
        self,
        job_id: str,
        code: str,
        message: str,
        usage: dict[str, Any] | None = None,
    ) -> None:
        def operation(session: Session) -> None:
            job = session.get(AiJob, job_id)
            if job is None:
                return
            job.status = "failed"
            job.error_code = code[:64]
            job.error_message = (message or "AI job failed")[:1000]
            if usage is not None:
                job.usage_json = _json_safe(usage)
            job.finished_at = _utcnow()
            session.flush()

        self.db.run_write(operation)

    def _complete_datasheet_job(
        self,
        job_id: str,
        result: dict[str, Any],
        usage: dict[str, Any] | None,
        candidates: list[dict[str, Any]],
    ) -> None:
        safe_result = _json_safe(result)

        def operation(session: Session) -> None:
            job = session.get(AiJob, job_id)
            if job is None:
                return
            session.execute(
                delete(AiExtractionCandidate).where(AiExtractionCandidate.job_id == job_id)
            )
            for candidate in candidates:
                session.add(AiExtractionCandidate(job_id=job_id, **candidate))
            job.status = "completed"
            job.result_json = safe_result
            job.usage_json = _json_safe(usage) if usage is not None else None
            job.error_code = None
            job.error_message = None
            job.finished_at = _utcnow()
            session.flush()

        self.db.run_write(operation)

    def execute_running_job(self, job_id: str) -> None:
        with self.db.session() as session:
            job = session.get(AiJob, job_id)
            if job is None or job.status != "running":
                return
            kind = job.kind
            job_snapshot = {
                "id": job.id,
                "kind": job.kind,
                "task": job.task,
                "actor_id": job.actor_id,
                "request_id": job.request_id,
                "part_id": job.part_id,
                "attachment_id": job.attachment_id,
                "input_json": job.input_json or {},
                "model": job.model,
            }
        ctx = ServiceContext(
            actor_id=job_snapshot["actor_id"],
            request_id=job_snapshot["request_id"],
            ip_address=None,
        )
        try:
            if kind == "datasheet_parse":
                from app.modules.ai.datasheet import build_datasheet_job

                result, usage, candidates = build_datasheet_job(self, job_snapshot, ctx)
                self._complete_datasheet_job(job_id, result, usage, candidates)
            elif kind == "part_candidate":
                from app.modules.ai.part_candidate import build_part_candidate_job

                result, usage = build_part_candidate_job(self, job_snapshot, ctx)
                self._complete_job(job_id, result, usage)
            else:
                raise AppError(
                    "ai_unsupported_job",
                    "Unsupported asynchronous AI job kind",
                    status_code=500,
                )
        except AiProviderError as exc:
            self._fail_job(job_id, exc.code, exc.message)
            logger.warning(
                "ai_job_failed",
                extra={"job_id": job_id, "job_kind": kind, "error_code": exc.code},
            )
        except AppError as exc:
            self._fail_job(job_id, exc.code, exc.message)
            logger.warning(
                "ai_job_failed",
                extra={"job_id": job_id, "job_kind": kind, "error_code": exc.code},
            )
        except Exception as exc:  # pragma: no cover - defensive worker boundary
            self._fail_job(job_id, "ai_job_failed", "AI job failed")
            logger.exception("ai_job_crashed", extra={"job_id": job_id, "job_kind": kind})
            _ = exc

    def cleanup_retention(self) -> tuple[int, int]:
        cutoff = _utcnow() - timedelta(days=self.settings.ai_job_retention_days)

        def operation(session: Session) -> tuple[int, int]:
            jobs = list(
                session.scalars(
                    select(AiJob).where(
                        AiJob.created_at < cutoff,
                        AiJob.status.in_(["completed", "failed"]),
                    )
                ).all()
            )
            removed = 0
            scrubbed = 0
            for job in jobs:
                applied = session.scalar(
                    select(AiExtractionCandidate.id)
                    .where(
                        AiExtractionCandidate.job_id == job.id,
                        AiExtractionCandidate.status == "applied",
                    )
                    .limit(1)
                )
                provenance = session.scalar(
                    select(ExternalDataRecord.id)
                    .where(
                        ExternalDataRecord.provider == "ai",
                        ExternalDataRecord.external_id.like(f"%{job.id}%"),
                    )
                    .limit(1)
                )
                if applied is not None or provenance is not None:
                    job.input_json = None
                    job.result_json = None
                    job.error_message = None
                    scrubbed += 1
                else:
                    session.delete(job)
                    removed += 1
            session.flush()
            return removed, scrubbed

        return self.db.run_write(operation)

    # ------------------------------------------------------------------ tests and sync jobs
    def test_connection(self, ctx: ServiceContext) -> AiConnectionTestResult:
        job_id, _model = self._create_job(
            ctx,
            kind="connection_test",
            task="connection_test",
            input_json={},
            status="running",
            check_available=False,
        )
        if not self._configured():
            self._fail_job(job_id, "ai_not_configured", "AI provider is not configured")
            return AiConnectionTestResult(
                ok=False,
                job_id=job_id,
                code="ai_not_configured",
                message="AI provider is not configured",
            )
        with self.db.session() as session:
            model = self.model_for_task(session, "connection_test")
        try:
            response = self.provider.chat(
                model=model or "",
                messages=[
                    {"role": "system", "content": "Reply with the single word OK."},
                    {"role": "user", "content": "PartStow connection test"},
                ],
                max_tokens=16,
                transport=self.transport,
            )
        except AiProviderError as exc:
            self._fail_job(job_id, exc.code, exc.message)
            return AiConnectionTestResult(
                ok=False, job_id=job_id, code=exc.code, message=exc.message
            )
        self._complete_job(
            job_id,
            {
                "ok": True,
                "model": response.model,
                "latency_ms": response.latency_ms,
                "finish_reason": response.finish_reason,
            },
            {**response.usage, "latency_ms": response.latency_ms},
        )
        return AiConnectionTestResult(
            ok=True,
            job_id=job_id,
            message="Connection successful",
            latency_ms=response.latency_ms,
            model=response.model,
            usage=response.usage,
        )

    def _sync_chat(
        self,
        *,
        job_id: str,
        task: str,
        messages: list[dict[str, str]],
        max_tokens: int | None = None,
    ) -> tuple[ProviderResponse, dict[str, Any]]:
        with self.db.session() as session:
            model = self.model_for_task(session, task)
        try:
            response = self.provider.chat(
                model=model or "",
                messages=messages,
                max_tokens=max_tokens,
                transport=self.transport,
            )
        except AiProviderError as exc:
            self._fail_job(job_id, exc.code, exc.message)
            status = 504 if exc.code == "ai_timeout" else 502
            if exc.code in {"ai_not_configured", "ai_disabled"}:
                status = 409
            raise AppError(
                exc.code,
                exc.message,
                status_code=status,
                details={"job_id": job_id},
            ) from exc
        usage = {**response.usage, "latency_ms": response.latency_ms, "model": response.model}
        return response, usage

    def _parse_structured(self, content: str, model_type: type[BaseModel]) -> BaseModel:
        data = parse_json_object(content)
        try:
            return model_type.model_validate(data)
        except ValidationError as exc:
            raise AiProviderError(
                "ai_schema_invalid", "AI output did not match the required schema"
            ) from exc

    def nl_search(
        self,
        ctx: ServiceContext,
        payload: AiSearchRequest,
        *,
        token_scopes: frozenset[str] | None = None,
    ) -> AiSearchResponse:
        self._require_confirmation(payload.confirm_send)
        from app.modules.ai.search import run_nl_search

        return run_nl_search(
            self,
            ctx,
            query=payload.query,
            limit=payload.limit,
            token_scopes=token_scopes,
        )

    def compare_summary(
        self, ctx: ServiceContext, payload: AiCompareSummaryRequest
    ) -> AiCompareSummaryResponse:
        self._require_confirmation(payload.confirm_send)
        from app.modules.ai.search import run_compare_summary

        return run_compare_summary(self, ctx, payload)

    def bom_diff_summary(self, ctx: ServiceContext, payload):
        self._require_confirmation(payload.confirm_send)
        from app.modules.ai.bom import run_bom_diff_summary

        return run_bom_diff_summary(self, ctx, payload)

    def bom_shortage_summary(self, ctx: ServiceContext, payload):
        self._require_confirmation(payload.confirm_send)
        from app.modules.ai.bom import run_bom_shortage_summary

        return run_bom_shortage_summary(self, ctx, payload)

    def import_summary(self, ctx: ServiceContext, payload):
        self._require_confirmation(payload.confirm_send)
        from app.modules.ai.bom import run_import_summary

        return run_import_summary(self, ctx, payload)

    def bom_item_candidate_job(self, ctx: ServiceContext, payload):
        from app.modules.ai.bom import create_bom_item_candidate_job

        return create_bom_item_candidate_job(self, ctx, payload)

    # ------------------------------------------------------------------ async task creation
    def create_datasheet_job(
        self, ctx: ServiceContext, payload: AiDatasheetParseRequest
    ) -> AiJobView:
        self._require_confirmation(payload.confirm_send)
        self._assert_available_now()
        part = PartService(self.db).get_part(payload.part_id)
        attachments = AttachmentService(self.db, self.settings).list_for_part(part.id)
        attachment = next((row for row in attachments if row.id == payload.attachment_id), None)
        if attachment is None:
            raise NotFoundError(
                "Attachment does not belong to this part", code="attachment_not_found"
            )
        if attachment.kind != "file":
            raise DomainValidationError(
                "Only uploaded PDF files can be parsed", code="attachment_not_file"
            )
        if (
            attachment.size_bytes is not None
            and attachment.size_bytes > self.settings.ai_max_pdf_bytes
        ):
            raise DomainValidationError(
                "Datasheet file exceeds the configured AI PDF size limit",
                code="pdf_too_large",
            )
        input_json = {
            "part_id": part.id,
            "attachment_id": attachment.id,
            "instructions": payload.instructions,
        }
        job_id, _ = self._create_job(
            ctx,
            kind="datasheet_parse",
            task="extraction",
            input_json=input_json,
            part_id=part.id,
            attachment_id=attachment.id,
            status="queued",
        )
        with self.db.session() as session:
            job = session.get(AiJob, job_id)
            assert job is not None
            return self._job_view(job)

    def create_part_candidate_job(
        self, ctx: ServiceContext, payload: AiPartCandidateRequest
    ) -> AiJobView:
        self._require_confirmation(payload.confirm_send)
        self._assert_available_now()
        if not any(
            [
                payload.mpn,
                payload.supplier_sku,
                payload.description,
                payload.part_id,
                payload.datasheet_attachment_id,
            ]
        ):
            raise DomainValidationError(
                "Provide MPN, supplier SKU, description, part, or datasheet attachment",
                code="part_candidate_source_required",
            )
        if payload.datasheet_attachment_id and not payload.part_id:
            raise DomainValidationError(
                "A part is required when using a datasheet attachment",
                code="part_required_for_attachment",
            )
        part_id = payload.part_id
        if part_id:
            PartService(self.db).get_part(part_id)
            if payload.datasheet_attachment_id:
                attachments = AttachmentService(self.db, self.settings).list_for_part(part_id)
                if not any(row.id == payload.datasheet_attachment_id for row in attachments):
                    raise NotFoundError(
                        "Attachment does not belong to this part", code="attachment_not_found"
                    )
        if payload.category_id:
            CategoryService(self.db).get_category(payload.category_id)
        input_json = {
            "mpn": payload.mpn,
            "supplier_sku": payload.supplier_sku,
            "description": payload.description,
            "datasheet_attachment_id": payload.datasheet_attachment_id,
            "part_id": payload.part_id,
            "category_id": payload.category_id,
            "instructions": payload.instructions,
        }
        job_id, _ = self._create_job(
            ctx,
            kind="part_candidate",
            task="part_candidate",
            input_json=input_json,
            part_id=payload.part_id,
            attachment_id=payload.datasheet_attachment_id,
            status="queued",
        )
        with self.db.session() as session:
            job = session.get(AiJob, job_id)
            assert job is not None
            return self._job_view(job)

    # ------------------------------------------------------------------ extraction review
    @staticmethod
    def _candidate_view(candidate: AiExtractionCandidate) -> AiExtractionCandidateView:
        return AiExtractionCandidateView(
            id=candidate.id,
            job_id=candidate.job_id,
            part_id=candidate.part_id,
            attachment_id=candidate.attachment_id,
            parameter_definition_id=candidate.parameter_definition_id,
            parameter_key=candidate.parameter_key,
            parameter_label=candidate.parameter_label,
            raw_value=candidate.raw_value,
            min_value=candidate.min_value,
            typ_value=candidate.typ_value,
            max_value=candidate.max_value,
            raw_unit=candidate.raw_unit,
            normalized_value=candidate.normalized_value,
            normalized_unit=candidate.normalized_unit,
            value_kind=candidate.value_kind,
            conditions=candidate.conditions,
            qualification=candidate.qualification,
            device_variant=candidate.device_variant,
            variant_conflict=candidate.variant_conflict,
            page=candidate.page,
            evidence=candidate.evidence,
            status=candidate.status,
            review_note=candidate.review_note,
            reviewed_by=candidate.reviewed_by,
            reviewed_at=candidate.reviewed_at,
            applied_at=candidate.applied_at,
        )

    def list_candidates(
        self,
        *,
        page: PageParams,
        part_id: str | None = None,
        job_id: str | None = None,
        status: str | None = None,
    ) -> Page[AiExtractionCandidateView]:
        if status is not None and status not in {"pending", "approved", "rejected", "applied"}:
            raise DomainValidationError("Unknown candidate status", code="invalid_candidate_status")
        with self.db.session() as session:
            conditions = []
            if part_id:
                conditions.append(AiExtractionCandidate.part_id == part_id)
            if job_id:
                conditions.append(AiExtractionCandidate.job_id == job_id)
            if status:
                conditions.append(AiExtractionCandidate.status == status)
            total = (
                session.scalar(
                    select(func.count()).select_from(AiExtractionCandidate).where(*conditions)
                )
                or 0
            )
            rows = session.scalars(
                select(AiExtractionCandidate)
                .where(*conditions)
                .order_by(AiExtractionCandidate.created_at, AiExtractionCandidate.id)
                .offset(page.offset)
                .limit(page.page_size)
            ).all()
            return make_page(
                [self._candidate_view(row) for row in rows], total, page.page, page.page_size
            )

    def _definition_for_candidate(self, category_id: str, definition_id: str | None) -> Any | None:
        if not definition_id:
            return None
        for definition in CategoryService(self.db).list_effective_definitions(category_id):
            if definition.id == definition_id:
                return definition
        raise DomainValidationError(
            "Parameter definition does not belong to this part category",
            code="unknown_parameter_definition",
        )

    def _selected_raw(self, candidate: AiExtractionCandidate, value_kind: str) -> str | None:
        if value_kind == "single":
            return candidate.raw_value
        if value_kind == "min":
            return candidate.min_value
        if value_kind == "typ":
            return candidate.typ_value
        return candidate.max_value

    def update_candidate(
        self, ctx: ServiceContext, candidate_id: str, payload: AiExtractionCandidateUpdate
    ) -> AiExtractionCandidateView:
        def operation(session: Session) -> AiExtractionCandidateView:
            candidate = session.get(AiExtractionCandidate, candidate_id)
            if candidate is None:
                raise NotFoundError("AI extraction candidate not found", code="candidate_not_found")
            if candidate.status == "applied":
                raise ConflictError(
                    "candidate_already_applied",
                    "Applied candidates cannot be changed",
                )
            part = PartService(self.db).get_part(candidate.part_id)
            fields = payload.model_fields_set
            if "parameter_definition_id" in fields:
                candidate.parameter_definition_id = payload.parameter_definition_id
            if "value_kind" in fields and payload.value_kind is not None:
                candidate.value_kind = payload.value_kind
            if "raw_unit" in fields:
                candidate.raw_unit = payload.raw_unit
            definition = self._definition_for_candidate(
                part.category_id, candidate.parameter_definition_id
            )
            if definition is not None:
                if "parameter_definition_id" in fields:
                    candidate.parameter_key = definition.key
                    candidate.parameter_label = definition.label
                if (
                    "value_kind" in fields
                    or "raw_unit" in fields
                    or "parameter_definition_id" in fields
                ):
                    raw_value = self._selected_raw(candidate, candidate.value_kind)
                    normalized, unit, _warnings = normalize_candidate_value(
                        raw_value, candidate.raw_unit, definition
                    )
                    candidate.normalized_value = normalized
                    candidate.normalized_unit = unit
            if "normalized_value" in fields:
                candidate.normalized_value = payload.normalized_value
            if "normalized_unit" in fields:
                candidate.normalized_unit = payload.normalized_unit
            if payload.variant_confirmed:
                candidate.variant_conflict = False
            if "review_note" in fields:
                candidate.review_note = payload.review_note
            status = payload.status or candidate.status
            if status == "approved":
                if candidate.parameter_definition_id is None:
                    raise DomainValidationError(
                        "Map the candidate to an existing parameter definition before approval",
                        code="candidate_unmapped",
                    )
                if candidate.variant_conflict:
                    raise DomainValidationError(
                        "Confirm the device variant before approving a conflicting candidate",
                        code="candidate_variant_conflict",
                    )
                if not candidate.normalized_value:
                    raise DomainValidationError(
                        "The candidate needs a valid normalized value before approval",
                        code="candidate_invalid_value",
                    )
                if candidate.page is None and not (candidate.evidence or "").strip():
                    raise DomainValidationError(
                        "The candidate needs a page number or evidence snippet before approval",
                        code="candidate_missing_evidence",
                    )
            candidate.status = status
            if "status" in fields or "review_note" in fields or payload.variant_confirmed:
                candidate.reviewed_by = ctx.actor_id
                candidate.reviewed_at = _utcnow()
            session.flush()
            return self._candidate_view(candidate)

        return self.db.run_write(operation)

    def _candidate_input(
        self, candidate: AiExtractionCandidate, definition: Any
    ) -> ParameterValueInput:
        value = candidate.normalized_value
        if value is None:
            raise DomainValidationError(
                "Candidate has no normalized value", code="candidate_invalid_value"
            )
        if definition.data_type == "boolean":
            lowered = str(value).strip().casefold()
            if lowered == "true":
                coerced: str | bool = True
            elif lowered == "false":
                coerced = False
            else:
                raise DomainValidationError(
                    "Boolean candidate value is invalid", code="candidate_invalid_value"
                )
        else:
            coerced = str(value)
        return ParameterValueInput(
            definition_id=definition.id,
            value=coerced,
            unit=candidate.normalized_unit,
        )

    def apply_candidates(self, ctx: ServiceContext, payload: AiExtractionApplyRequest) -> Any:
        part = PartService(self.db).get_part(payload.part_id)
        if part.revision != payload.revision:
            raise ConflictError(
                "part_revision_conflict",
                "Part was changed by another request; reload and try again",
                details={"current_revision": part.revision},
            )
        definitions = {
            item.id: item
            for item in CategoryService(self.db).list_effective_definitions(part.category_id)
        }
        with self.db.session() as session:
            candidates = list(
                session.scalars(
                    select(AiExtractionCandidate).where(
                        AiExtractionCandidate.id.in_(payload.candidate_ids)
                    )
                ).all()
            )
        by_id = {row.id: row for row in candidates}
        if len(by_id) != len(set(payload.candidate_ids)):
            raise NotFoundError("One or more candidates were not found", code="candidate_not_found")
        selected: list[AiExtractionCandidate] = []
        values: dict[str, ParameterValueInput] = {}
        for candidate_id in payload.candidate_ids:
            candidate = by_id.get(candidate_id)
            if candidate is None:
                raise NotFoundError("Candidate not found", code="candidate_not_found")
            if candidate.part_id != payload.part_id:
                raise DomainValidationError(
                    "Candidate does not belong to this part", code="candidate_part_mismatch"
                )
            if candidate.status != "approved":
                raise ConflictError(
                    "candidate_not_approved",
                    "All selected candidates must be approved before application",
                    details={"candidate_id": candidate.id, "status": candidate.status},
                )
            if candidate.variant_conflict:
                raise ConflictError(
                    "candidate_variant_conflict",
                    "Conflicting device variants must be confirmed before application",
                    details={"candidate_id": candidate.id},
                )
            if candidate.parameter_definition_id is None:
                raise ConflictError(
                    "candidate_unmapped",
                    "Candidate is not mapped to a parameter definition",
                    details={"candidate_id": candidate.id},
                )
            definition = definitions.get(candidate.parameter_definition_id)
            if definition is None:
                raise DomainValidationError(
                    "Candidate parameter definition is not valid for this part category",
                    code="candidate_definition_invalid",
                    details={"candidate_id": candidate.id},
                )
            if candidate.parameter_definition_id in values:
                raise DomainValidationError(
                    "Two candidates target the same parameter definition",
                    code="candidate_duplicate_definition",
                    details={"definition_id": candidate.parameter_definition_id},
                )
            values[definition.id] = self._candidate_input(candidate, definition)
            selected.append(candidate)
        merged: dict[str, ParameterValueInput] = {}
        for param in part.parameters:
            if param.value is None:
                continue
            merged[param.definition_id] = ParameterValueInput(
                definition_id=param.definition_id,
                value=param.value,
                unit=param.value_unit,
            )
        merged.update(values)
        applied_fields = []
        job_ids: list[str] = []
        for candidate in selected:
            job_ids.append(candidate.job_id)
            applied_fields.append(
                f"parameters:{candidate.parameter_key}:{candidate.value_kind}:"
                f"{candidate.qualification or 'unknown'}"
            )
        job_ids = sorted(set(job_ids))
        with self.db.session() as session:
            first_job = session.get(AiJob, job_ids[0])
            queried_at = first_job.finished_at if first_job and first_job.finished_at else _utcnow()
        from app.modules.external.schemas import ExternalSourceRecordInput

        source = ExternalSourceRecordInput(
            provider="ai",
            external_id=",".join(job_ids)[:200],
            source_url=None,
            queried_at=queried_at,
            action="update",
            applied_fields=applied_fields,
        )

        def mark_applied(session: Session) -> None:
            for candidate_id in payload.candidate_ids:
                candidate = session.get(AiExtractionCandidate, candidate_id)
                if candidate is None or candidate.status != "approved":
                    raise ConflictError(
                        "candidate_not_approved",
                        "Candidate changed while applying; reload and try again",
                        details={"candidate_id": candidate_id},
                    )
                candidate.status = "applied"
                candidate.applied_at = _utcnow()
                candidate.reviewed_by = candidate.reviewed_by or ctx.actor_id
                candidate.reviewed_at = candidate.reviewed_at or _utcnow()

        return PartService(self.db).update_part(
            ctx,
            payload.part_id,
            PartUpdate(revision=payload.revision, parameters=list(merged.values())),
            external_source=source,
            post_update=mark_applied,
        )
