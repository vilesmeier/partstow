from __future__ import annotations

import copy as copy_module
from decimal import Decimal
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, joinedload, selectinload

from app.core.codes import normalize_code
from app.core.context import ServiceContext
from app.core.db import Database
from app.core.errors import ConflictError, DomainValidationError, NotFoundError
from app.core.pagination import PageParams, resolve_sort
from app.core.schemas import Page, make_page
from app.core.types import utcnow
from app.core.units import convert_inventory_decimal, format_scaled, parse_scaled
from app.models import (
    Bom,
    BomItem,
    BomVersion,
    Part,
    Project,
    PurchaseAllocation,
    PurchaseRequest,
    User,
)
from app.modules.audit.service import record_audit
from app.modules.material.service import (
    _clean_required_text,
    _clean_text,
    _clean_url,
    _escape_like,
    _flush,
)
from app.modules.project.matching import (
    MAX_BOM_DEPTH,
    MAX_BOM_TREE_NODES,
    candidates_for_unmatched_item,
    clean_unit,
    designator_list,
    designator_tokens,
    normalize_designators,
    parse_bom_quantity,
    validate_child_bom_unit,
    validate_designators,
)
from app.modules.project.schemas import (
    BomChildVersionRef,
    BomCopyRequest,
    BomCreate,
    BomDiffImpactPartView,
    BomDiffParentReferenceView,
    BomDiffPurchaseRequestView,
    BomItemBatchRequest,
    BomItemBatchResult,
    BomItemCreate,
    BomItemSnapshot,
    BomItemUpdate,
    BomItemView,
    BomPathStepView,
    BomPlanAnalysisView,
    BomPlanRequest,
    BomSubassemblySnapshot,
    BomTreeIssueView,
    BomTreeItemView,
    BomTreeNodeView,
    BomTreeView,
    BomUpdate,
    BomValidationIssueView,
    BomVersionCreate,
    BomVersionDetail,
    BomVersionDiffChange,
    BomVersionDiffImpactView,
    BomVersionDiffSummary,
    BomVersionDiffView,
    BomVersionSummary,
    BomVersionUpdate,
    BomVersionValidationView,
    BomView,
    PartReferenceView,
    ProjectCreate,
    ProjectDetail,
    ProjectOwnerOptionView,
    ProjectUpdate,
    ProjectView,
    SubassemblyUpgradeCandidateView,
    SubassemblyUpgradeView,
    SubBomUsageView,
    WhereUsedView,
)
from app.modules.project.shortage import (
    analyze_plan,
    analyze_shortage,
    load_version_for_shortage,
)
from app.modules.project.snapshots import build_part_snapshot
from app.modules.webhook.events import publish_event

PROJECT_SORTABLE = {
    "code": Project.code,
    "name": Project.name,
    "status": Project.status,
    "created_at": Project.created_at,
    "updated_at": Project.updated_at,
}


def _part_reference(part: Part) -> PartReferenceView:
    return PartReferenceView(
        id=part.id,
        internal_code=part.internal_code,
        name=part.name,
        manufacturer_id=part.manufacturer_id,
        manufacturer_name=part.manufacturer.name if part.manufacturer else None,
        mpn=part.mpn,
        package=part.package,
        base_unit=part.base_unit,
        quantity_scale=part.quantity_scale,
        status=part.status,
    )


def _require_actor(ctx: ServiceContext) -> str:
    if not ctx.actor_id:
        raise DomainValidationError(
            "An authenticated actor is required for this operation",
            code="actor_required",
        )
    return ctx.actor_id


class ProjectService:
    def __init__(self, db: Database) -> None:
        self.db = db

    # ------------------------------------------------------------------ helpers
    def _load_project(self, session: Session, project_id: str) -> Project:
        project = session.scalar(
            select(Project)
            .options(joinedload(Project.owner))
            .where(Project.id == project_id)
            .execution_options(populate_existing=True)
        )
        if project is None:
            raise NotFoundError("Project not found", code="project_not_found")
        return project

    def _load_bom(self, session: Session, bom_id: str) -> Bom:
        bom = session.scalar(
            select(Bom)
            .options(joinedload(Bom.project).joinedload(Project.owner))
            .where(Bom.id == bom_id)
            .execution_options(populate_existing=True)
        )
        if bom is None:
            raise NotFoundError("BOM not found", code="bom_not_found")
        return bom

    def _load_version(self, session: Session, version_id: str) -> BomVersion:
        version = session.scalar(
            select(BomVersion)
            .options(
                joinedload(BomVersion.bom).joinedload(Bom.project),
                selectinload(BomVersion.items).joinedload(BomItem.part),
            )
            .where(BomVersion.id == version_id)
            .execution_options(populate_existing=True)
        )
        if version is None:
            raise NotFoundError("BOM version not found", code="bom_version_not_found")
        return version

    def _load_version_with_parts(self, session: Session, version_id: str) -> BomVersion:
        version = self._load_version(session, version_id)
        for item in version.items:
            if item.part is not None:
                # force the manufacturer relationship to load through the same session
                _ = item.part.manufacturer
        return version

    @staticmethod
    def _child_ref(version: BomVersion) -> BomChildVersionRef:
        bom = version.bom
        project = bom.project
        return BomChildVersionRef(
            bom_version_id=version.id,
            bom_id=bom.id,
            bom_code=bom.code,
            bom_name=bom.name,
            project_id=project.id,
            project_code=project.code,
            project_name=project.name,
            version=version.version,
            state=version.state,
        )

    def _child_version_ref(self, session: Session, version_id: str) -> BomChildVersionRef | None:
        version = session.scalar(
            select(BomVersion)
            .options(joinedload(BomVersion.bom).joinedload(Bom.project))
            .where(BomVersion.id == version_id)
            .execution_options(populate_existing=True)
        )
        return self._child_ref(version) if version is not None else None

    def _child_version_refs(
        self, session: Session, items: list[BomItem]
    ) -> dict[str, BomChildVersionRef]:
        version_ids = {
            item.child_bom_version_id for item in items if item.child_bom_version_id is not None
        }
        if not version_ids:
            return {}
        versions = session.scalars(
            select(BomVersion)
            .options(joinedload(BomVersion.bom).joinedload(Bom.project))
            .where(BomVersion.id.in_(version_ids))
            .execution_options(populate_existing=True)
        ).all()
        return {version.id: self._child_ref(version) for version in versions}

    def _validate_owner(self, session: Session, owner_id: str | None) -> User | None:
        if owner_id is None:
            return None
        owner = session.get(User, owner_id)
        if owner is None or owner.status != "active":
            raise DomainValidationError(
                "Project owner must be an active user",
                code="project_owner_unavailable",
            )
        return owner

    def _require_project_active(self, project: Project) -> None:
        if project.status != "active":
            raise ConflictError(
                "project_archived",
                "Archived projects are read-only; restore the project first",
            )

    def _require_bom_active(self, bom: Bom) -> None:
        if bom.status != "active":
            raise ConflictError(
                "bom_archived",
                "Archived BOMs are read-only; restore the BOM first",
            )

    def _require_version_editable(self, version: BomVersion) -> None:
        project = version.bom.project
        self._require_project_active(project)
        self._require_bom_active(version.bom)
        if version.state != "draft":
            raise ConflictError(
                "bom_version_locked",
                "Only draft BOM versions can be edited",
                details={"state": version.state},
            )

    def _project_view(self, project: Project, *, bom_count: int) -> ProjectView:
        return ProjectView(
            id=project.id,
            code=project.code,
            name=project.name,
            description=project.description,
            status=project.status,
            owner_id=project.owner_id,
            owner_username=project.owner.username if project.owner else None,
            owner_display_name=project.owner.display_name if project.owner else None,
            external_url=project.external_url,
            code_url=project.code_url,
            eda_url=project.eda_url,
            bom_count=bom_count,
            created_at=project.created_at,
            updated_at=project.updated_at,
        )

    def _usernames(self, session: Session, user_ids: set[str]) -> dict[str, str]:
        if not user_ids:
            return {}
        rows = session.execute(select(User.id, User.username).where(User.id.in_(user_ids))).all()
        return {row[0]: row[1] for row in rows}

    def _version_labels(self, session: Session, version_ids: set[str]) -> dict[str, str]:
        if not version_ids:
            return {}
        rows = session.execute(
            select(BomVersion.id, BomVersion.version).where(BomVersion.id.in_(version_ids))
        ).all()
        return {row[0]: row[1] for row in rows}

    @staticmethod
    def _current_version(versions: list[BomVersion]) -> BomVersion | None:
        if not versions:
            return None
        released = [version for version in versions if version.state == "released"]
        candidates = released or versions
        return max(
            candidates,
            key=lambda version: (
                version.released_at or version.created_at,
                version.created_at,
                version.id,
            ),
        )

    def _current_version_ids_for_boms(self, session: Session, bom_ids: set[str]) -> dict[str, str]:
        if not bom_ids:
            return {}
        versions = session.scalars(select(BomVersion).where(BomVersion.bom_id.in_(bom_ids))).all()
        grouped: dict[str, list[BomVersion]] = {}
        for version in versions:
            grouped.setdefault(version.bom_id, []).append(version)
        result: dict[str, str] = {}
        for bom_id, rows in grouped.items():
            current = self._current_version(rows)
            if current is not None:
                result[bom_id] = current.id
        return result

    def _version_summary(
        self,
        version: BomVersion,
        *,
        item_count: int,
        usernames: dict[str, str],
        version_labels: dict[str, str] | None = None,
    ) -> BomVersionSummary:
        labels = version_labels or {}
        return BomVersionSummary(
            id=version.id,
            bom_id=version.bom_id,
            version=version.version,
            state=version.state,
            created_by=version.created_by,
            created_by_username=usernames.get(version.created_by, ""),
            released_by=version.released_by,
            released_by_username=(
                usernames.get(version.released_by) if version.released_by else None
            ),
            released_at=version.released_at,
            archived_at=version.archived_at,
            note=version.note,
            previous_version_id=version.previous_version_id,
            previous_version=(
                labels.get(version.previous_version_id) if version.previous_version_id else None
            ),
            design_revision=version.design_revision,
            doc_url=version.doc_url,
            revision=version.revision,
            item_count=item_count,
            created_at=version.created_at,
            updated_at=version.updated_at,
        )

    def _bom_view(self, session: Session, bom: Bom, *, project: Project | None = None) -> BomView:
        project = project or bom.project
        versions = session.scalars(
            select(BomVersion)
            .where(BomVersion.bom_id == bom.id)
            .order_by(BomVersion.created_at, BomVersion.version)
        ).all()
        version_ids = [version.id for version in versions]
        counts: dict[str, int] = {}
        if version_ids:
            counts = {
                version_id: count
                for version_id, count in session.execute(
                    select(BomItem.bom_version_id, func.count())
                    .where(BomItem.bom_version_id.in_(version_ids))
                    .group_by(BomItem.bom_version_id)
                ).all()
            }
        current_version = self._current_version(versions)
        subassembly_count = 0
        if current_version is not None:
            subassembly_count = (
                session.scalar(
                    select(func.count())
                    .select_from(BomItem)
                    .where(
                        BomItem.bom_version_id == current_version.id,
                        BomItem.child_bom_version_id.is_not(None),
                    )
                )
                or 0
            )
        parent_reference_count = 0
        if version_ids:
            parent_reference_count = (
                session.scalar(
                    select(func.count())
                    .select_from(BomItem)
                    .where(BomItem.child_bom_version_id.in_(version_ids))
                )
                or 0
            )
        version_labels = self._version_labels(
            session,
            {
                version.previous_version_id
                for version in versions
                if version.previous_version_id is not None
            },
        )
        usernames = self._usernames(
            session,
            {
                user_id
                for version in versions
                for user_id in (version.created_by, version.released_by)
                if user_id
            }
            | {user_id for user_id in (bom.maintainer_id, bom.created_by) if user_id},
        )
        summaries = [
            self._version_summary(
                version,
                item_count=counts.get(version.id, 0),
                usernames=usernames,
                version_labels=version_labels,
            )
            for version in versions
        ]
        return BomView(
            id=bom.id,
            project_id=project.id,
            project_code=project.code,
            project_name=project.name,
            code=bom.code,
            name=bom.name,
            description=bom.description,
            bom_type=bom.bom_type,  # type: ignore[arg-type]
            design_revision=bom.design_revision,
            pcb_revision=bom.pcb_revision,
            git_url=bom.git_url,
            eda_url=bom.eda_url,
            doc_url=bom.doc_url,
            maintainer_id=bom.maintainer_id,
            maintainer_username=(usernames.get(bom.maintainer_id) if bom.maintainer_id else None),
            created_by=bom.created_by,
            created_by_username=(usernames.get(bom.created_by) if bom.created_by else None),
            status=bom.status,  # type: ignore[arg-type]
            current_version_id=current_version.id if current_version else None,
            current_version=current_version.version if current_version else None,
            version_count=len(summaries),
            subassembly_count=int(subassembly_count),
            parent_reference_count=int(parent_reference_count),
            versions=summaries,
            created_at=bom.created_at,
            updated_at=bom.updated_at,
        )

    def _project_detail(self, session: Session, project: Project) -> ProjectDetail:
        boms = session.scalars(
            select(Bom).where(Bom.project_id == project.id).order_by(Bom.code, Bom.id)
        ).all()
        bom_views = [self._bom_view(session, bom, project=project) for bom in boms]
        view = self._project_view(project, bom_count=len(bom_views))
        return ProjectDetail(**view.model_dump(), boms=bom_views)

    def _item_warnings(self, item: BomItem) -> list[str]:
        warnings: list[str] = []
        designators = designator_list(item.designators)
        if designators:
            quantity = Decimal(item.quantity).scaleb(-item.quantity_scale)
            if quantity != Decimal(len(designators)):
                warnings.append("designator_quantity_mismatch")
        if item.part is not None:
            quantity = Decimal(item.quantity).scaleb(-item.quantity_scale)
            try:
                converted = convert_inventory_decimal(quantity, item.unit, item.part.base_unit)
            except ValueError:
                warnings.append("unit_incompatible")
            else:
                try:
                    parse_scaled(converted, item.part.quantity_scale, "quantity")
                except ValueError:
                    warnings.append("quantity_precision")
        if item.child_bom_version_id is not None:
            try:
                validate_child_bom_unit(item.unit)
            except DomainValidationError:
                warnings.append("child_bom_unit_invalid")
        return warnings

    def _item_view(
        self,
        session: Session,
        item: BomItem,
        *,
        child_refs: dict[str, BomChildVersionRef] | None = None,
    ) -> BomItemView:
        part = item.part
        candidates = (
            []
            if part is not None
            else [
                _part_reference(candidate)
                for candidate in candidates_for_unmatched_item(
                    session,
                    raw_internal_code=item.raw_internal_code,
                    raw_manufacturer=item.raw_manufacturer,
                    raw_mpn=item.raw_mpn,
                    raw_package=item.raw_package,
                    raw_supplier=item.raw_supplier,
                    raw_supplier_sku=item.raw_supplier_sku,
                )
            ]
        )
        snapshot = (
            BomItemSnapshot.model_validate(item.snapshot_json)
            if item.snapshot_json is not None
            else None
        )
        child_snapshot = (
            BomSubassemblySnapshot.model_validate(item.child_snapshot_json)
            if item.child_snapshot_json is not None
            else None
        )
        child_version = None
        if item.child_bom_version_id is not None:
            if child_refs is not None and item.child_bom_version_id in child_refs:
                child_version = child_refs[item.child_bom_version_id]
            else:
                child_version = self._child_version_ref(session, item.child_bom_version_id)
        expanded = designator_list(item.designators)
        return BomItemView(
            id=item.id,
            bom_version_id=item.bom_version_id,
            sort_order=item.sort_order,
            designators=item.designators,
            designator_list=expanded,
            designator_count=len(expanded),
            quantity=format_scaled(item.quantity, item.quantity_scale),
            quantity_scale=item.quantity_scale,
            unit=item.unit,
            raw_internal_code=item.raw_internal_code,
            raw_manufacturer=item.raw_manufacturer,
            raw_mpn=item.raw_mpn,
            raw_name=item.raw_name,
            raw_package=item.raw_package,
            raw_description=item.raw_description,
            raw_supplier=item.raw_supplier,
            raw_supplier_sku=item.raw_supplier_sku,
            note=item.note,
            source=item.source,
            line_no=item.line_no,
            dnp=item.dnp,
            enabled=item.enabled,
            origin_item_id=item.origin_item_id,
            child_bom_version_id=item.child_bom_version_id,
            child_version=child_version,
            part=_part_reference(part) if part is not None else None,
            candidates=candidates,
            snapshot=snapshot,
            child_snapshot=child_snapshot,
            warnings=self._item_warnings(item),
            created_at=item.created_at,
            updated_at=item.updated_at,
        )

    def _version_detail(self, session: Session, version: BomVersion) -> BomVersionDetail:
        bom = version.bom
        project = bom.project
        version_labels = self._version_labels(
            session,
            {version.previous_version_id} if version.previous_version_id else set(),
        )
        usernames = self._usernames(
            session,
            {user_id for user_id in (version.created_by, version.released_by) if user_id},
        )
        ordered_items = sorted(
            version.items,
            key=lambda row: (row.sort_order, row.created_at, row.id),
        )
        child_refs = self._child_version_refs(session, ordered_items)
        items = [self._item_view(session, item, child_refs=child_refs) for item in ordered_items]
        return BomVersionDetail(
            id=version.id,
            bom_id=bom.id,
            project_id=project.id,
            project_code=project.code,
            project_name=project.name,
            bom_code=bom.code,
            bom_name=bom.name,
            version=version.version,
            state=version.state,
            created_by=version.created_by,
            created_by_username=usernames.get(version.created_by, ""),
            released_by=version.released_by,
            released_by_username=(
                usernames.get(version.released_by) if version.released_by else None
            ),
            released_at=version.released_at,
            archived_at=version.archived_at,
            note=version.note,
            previous_version_id=version.previous_version_id,
            previous_version=(
                version_labels.get(version.previous_version_id)
                if version.previous_version_id
                else None
            ),
            design_revision=version.design_revision,
            doc_url=version.doc_url,
            revision=version.revision,
            items=items,
            created_at=version.created_at,
            updated_at=version.updated_at,
        )

    # ------------------------------------------------------------------ projects
    def owner_options(self) -> list[ProjectOwnerOptionView]:
        with self.db.session() as session:
            users = session.scalars(
                select(User).where(User.status == "active").order_by(User.username, User.id)
            ).all()
            return [
                ProjectOwnerOptionView(
                    id=user.id,
                    username=user.username,
                    display_name=user.display_name,
                )
                for user in users
            ]

    def list_projects(
        self,
        *,
        page: PageParams,
        q: str | None = None,
        status: str | None = None,
        owner_id: str | None = None,
        sort: str | None = None,
    ) -> Page[ProjectView]:
        column, descending = resolve_sort(sort, PROJECT_SORTABLE, "-updated_at")
        if status is not None and status not in {"active", "archived"}:
            raise DomainValidationError("status must be active or archived", code="invalid_status")
        with self.db.session() as session:
            conditions = []
            if status:
                conditions.append(Project.status == status)
            if owner_id:
                conditions.append(Project.owner_id == owner_id)
            if q and q.strip():
                pattern = f"%{_escape_like(q.strip().lower())}%"
                conditions.append(
                    or_(
                        func.lower(Project.code).like(pattern, escape="\\"),
                        func.lower(Project.name).like(pattern, escape="\\"),
                    )
                )
            total = (
                session.scalar(select(func.count()).select_from(Project).where(*conditions)) or 0
            )
            order = column.desc() if descending else column.asc()
            projects = session.scalars(
                select(Project)
                .options(joinedload(Project.owner))
                .where(*conditions)
                .order_by(order, Project.id)
                .offset(page.offset)
                .limit(page.page_size)
            ).all()
            bom_counts = {}
            if projects:
                bom_counts = {
                    project_id: count
                    for project_id, count in session.execute(
                        select(Bom.project_id, func.count())
                        .where(Bom.project_id.in_([project.id for project in projects]))
                        .group_by(Bom.project_id)
                    ).all()
                }
            items = [
                self._project_view(project, bom_count=bom_counts.get(project.id, 0))
                for project in projects
            ]
            return make_page(items, total or 0, page.page, page.page_size)

    def get_project(self, project_id: str) -> ProjectDetail:
        with self.db.session() as session:
            project = self._load_project(session, project_id)
            return self._project_detail(session, project)

    def create_project(self, ctx: ServiceContext, payload: ProjectCreate) -> ProjectDetail:
        def operation(session: Session) -> ProjectDetail:
            code = normalize_code(payload.code, field="project_code")
            name = _clean_required_text(payload.name, "name", 200)
            description = _clean_text(payload.description, "description", 10000)
            external_url = _clean_url(payload.external_url, "external_url")
            code_url = _clean_url(payload.code_url, "code_url")
            eda_url = _clean_url(payload.eda_url, "eda_url")
            owner = self._validate_owner(session, payload.owner_id)
            if session.scalar(select(Project.id).where(Project.code == code)) is not None:
                raise ConflictError("project_code_exists", "Project code already exists")
            project = Project(
                code=code,
                name=name,
                description=description,
                status="active",
                owner_id=owner.id if owner else None,
                external_url=external_url,
                code_url=code_url,
                eda_url=eda_url,
            )
            session.add(project)
            _flush(session)
            record_audit(
                session,
                ctx,
                action="project.create",
                target_type="project",
                target_id=project.id,
                summary=f"Created project {project.code}",
                details={"code": project.code, "name": project.name},
            )
            _flush(session)
            return self._project_detail(session, self._load_project(session, project.id))

        return self.db.run_write(operation)

    def update_project(
        self, ctx: ServiceContext, project_id: str, payload: ProjectUpdate
    ) -> ProjectDetail:
        def operation(session: Session) -> ProjectDetail:
            project = self._load_project(session, project_id)
            self._require_project_active(project)
            fields = payload.model_fields_set
            changed: list[str] = []
            if "code" in fields:
                if payload.code is None:
                    raise DomainValidationError(
                        "code must not be null", code="invalid_project_code"
                    )
                code = normalize_code(payload.code, field="project_code")
                if code != project.code and session.scalar(
                    select(Project.id).where(Project.code == code, Project.id != project.id)
                ):
                    raise ConflictError("project_code_exists", "Project code already exists")
                project.code = code
                changed.append("code")
            if "name" in fields:
                if payload.name is None:
                    raise DomainValidationError("name must not be null")
                project.name = _clean_required_text(payload.name, "name", 200)
                changed.append("name")
            if "description" in fields:
                project.description = _clean_text(payload.description, "description", 10000)
                changed.append("description")
            if "owner_id" in fields:
                owner = self._validate_owner(session, payload.owner_id)
                project.owner_id = owner.id if owner else None
                project.owner = owner
                changed.append("owner_id")
            if "external_url" in fields:
                project.external_url = _clean_url(payload.external_url, "external_url")
                changed.append("external_url")
            if "code_url" in fields:
                project.code_url = _clean_url(payload.code_url, "code_url")
                changed.append("code_url")
            if "eda_url" in fields:
                project.eda_url = _clean_url(payload.eda_url, "eda_url")
                changed.append("eda_url")
            if changed:
                record_audit(
                    session,
                    ctx,
                    action="project.update",
                    target_type="project",
                    target_id=project.id,
                    summary=f"Updated project {project.code}",
                    details={"fields": sorted(changed)},
                )
                _flush(session)
            return self._project_detail(session, self._load_project(session, project.id))

        return self.db.run_write(operation)

    def archive_project(self, ctx: ServiceContext, project_id: str) -> ProjectDetail:
        def operation(session: Session) -> ProjectDetail:
            project = self._load_project(session, project_id)
            if project.status == "archived":
                raise ConflictError("project_already_archived", "Project is already archived")
            project.status = "archived"
            record_audit(
                session,
                ctx,
                action="project.archive",
                target_type="project",
                target_id=project.id,
                summary=f"Archived project {project.code}",
            )
            _flush(session)
            return self._project_detail(session, self._load_project(session, project.id))

        return self.db.run_write(operation)

    def unarchive_project(self, ctx: ServiceContext, project_id: str) -> ProjectDetail:
        def operation(session: Session) -> ProjectDetail:
            project = self._load_project(session, project_id)
            if project.status != "archived":
                raise ConflictError("project_not_archived", "Project is not archived")
            project.status = "active"
            record_audit(
                session,
                ctx,
                action="project.unarchive",
                target_type="project",
                target_id=project.id,
                summary=f"Restored project {project.code}",
            )
            _flush(session)
            return self._project_detail(session, self._load_project(session, project.id))

        return self.db.run_write(operation)

    # ------------------------------------------------------------------ boms
    def list_boms(
        self,
        *,
        page: PageParams,
        q: str | None = None,
        project_id: str | None = None,
        bom_type: str | None = None,
        status: str | None = None,
        sort: str | None = None,
    ) -> Page[BomView]:
        sortable = {
            "code": Bom.code,
            "name": Bom.name,
            "status": Bom.status,
            "bom_type": Bom.bom_type,
            "created_at": Bom.created_at,
            "updated_at": Bom.updated_at,
        }
        column, descending = resolve_sort(sort, sortable, "-updated_at")
        if status is not None and status not in {"active", "archived"}:
            raise DomainValidationError("status must be active or archived", code="invalid_status")
        if bom_type is not None and bom_type not in {
            "pcb",
            "board",
            "module",
            "system",
            "generic",
        }:
            raise DomainValidationError("Invalid BOM type", code="invalid_bom_type")
        with self.db.session() as session:
            conditions = []
            if project_id:
                conditions.append(Bom.project_id == project_id)
            if status:
                conditions.append(Bom.status == status)
            if bom_type:
                conditions.append(Bom.bom_type == bom_type)
            if q and q.strip():
                pattern = f"%{_escape_like(q.strip().lower())}%"
                conditions.append(
                    or_(
                        func.lower(Bom.code).like(pattern, escape="\\"),
                        func.lower(Bom.name).like(pattern, escape="\\"),
                        func.lower(Bom.description).like(pattern, escape="\\"),
                        Bom.project.has(
                            or_(
                                func.lower(Project.code).like(pattern, escape="\\"),
                                func.lower(Project.name).like(pattern, escape="\\"),
                            )
                        ),
                    )
                )
            total = session.scalar(select(func.count()).select_from(Bom).where(*conditions)) or 0
            order = column.desc() if descending else column.asc()
            boms = session.scalars(
                select(Bom)
                .options(joinedload(Bom.project))
                .where(*conditions)
                .order_by(order, Bom.id)
                .offset(page.offset)
                .limit(page.page_size)
            ).all()
            return make_page(
                [self._bom_view(session, bom, project=bom.project) for bom in boms],
                total,
                page.page,
                page.page_size,
            )

    def list_boms_for_project(self, project_id: str) -> list[BomView]:
        with self.db.session() as session:
            project = self._load_project(session, project_id)
            boms = session.scalars(
                select(Bom).where(Bom.project_id == project.id).order_by(Bom.code, Bom.id)
            ).all()
            return [self._bom_view(session, bom, project=project) for bom in boms]

    def get_bom(self, bom_id: str) -> BomView:
        with self.db.session() as session:
            bom = self._load_bom(session, bom_id)
            return self._bom_view(session, bom, project=bom.project)

    def create_bom(self, ctx: ServiceContext, project_id: str, payload: BomCreate) -> BomView:
        def operation(session: Session) -> BomView:
            project = self._load_project(session, project_id)
            self._require_project_active(project)
            code = normalize_code(payload.code, field="bom_code")
            name = _clean_required_text(payload.name, "name", 200)
            if payload.bom_type not in {"pcb", "board", "module", "system", "generic"}:
                raise DomainValidationError("Invalid BOM type", code="invalid_bom_type")
            maintainer = self._validate_owner(session, payload.maintainer_id)
            description = _clean_text(payload.description, "description", 10000)
            design_revision = _clean_text(payload.design_revision, "design_revision", 64)
            pcb_revision = _clean_text(payload.pcb_revision, "pcb_revision", 64)
            git_url = _clean_url(payload.git_url, "git_url")
            eda_url = _clean_url(payload.eda_url, "eda_url")
            doc_url = _clean_url(payload.doc_url, "doc_url")
            if session.scalar(select(Bom.id).where(Bom.project_id == project.id, Bom.code == code)):
                raise ConflictError("bom_code_exists", "BOM code already exists in this project")
            bom = Bom(
                project_id=project.id,
                code=code,
                name=name,
                description=description,
                bom_type=payload.bom_type,
                design_revision=design_revision,
                pcb_revision=pcb_revision,
                git_url=git_url,
                eda_url=eda_url,
                doc_url=doc_url,
                maintainer_id=maintainer.id if maintainer else None,
                created_by=ctx.actor_id,
                status="active",
            )
            session.add(bom)
            _flush(session)
            record_audit(
                session,
                ctx,
                action="bom.create",
                target_type="bom",
                target_id=bom.id,
                summary=f"Created BOM {bom.code}",
                details={
                    "project_id": project.id,
                    "bom_type": bom.bom_type,
                    "maintainer_id": bom.maintainer_id,
                },
            )
            _flush(session)
            loaded = self._load_bom(session, bom.id)
            return self._bom_view(session, loaded, project=loaded.project)

        return self.db.run_write(operation)

    def update_bom(self, ctx: ServiceContext, bom_id: str, payload: BomUpdate) -> BomView:
        def operation(session: Session) -> BomView:
            bom = self._load_bom(session, bom_id)
            self._require_project_active(bom.project)
            self._require_bom_active(bom)
            fields = payload.model_fields_set
            changed: list[str] = []
            if "code" in fields:
                if payload.code is None:
                    raise DomainValidationError("code must not be null", code="invalid_bom_code")
                code = normalize_code(payload.code, field="bom_code")
                if code != bom.code and session.scalar(
                    select(Bom.id).where(
                        Bom.project_id == bom.project_id,
                        Bom.code == code,
                        Bom.id != bom.id,
                    )
                ):
                    raise ConflictError(
                        "bom_code_exists", "BOM code already exists in this project"
                    )
                bom.code = code
                changed.append("code")
            if "name" in fields:
                if payload.name is None:
                    raise DomainValidationError("name must not be null")
                bom.name = _clean_required_text(payload.name, "name", 200)
                changed.append("name")
            if "description" in fields:
                bom.description = _clean_text(payload.description, "description", 10000)
                changed.append("description")
            if "bom_type" in fields:
                if payload.bom_type is None or payload.bom_type not in {
                    "pcb",
                    "board",
                    "module",
                    "system",
                    "generic",
                }:
                    raise DomainValidationError("Invalid BOM type", code="invalid_bom_type")
                bom.bom_type = payload.bom_type
                changed.append("bom_type")
            if "design_revision" in fields:
                bom.design_revision = _clean_text(payload.design_revision, "design_revision", 64)
                changed.append("design_revision")
            if "pcb_revision" in fields:
                bom.pcb_revision = _clean_text(payload.pcb_revision, "pcb_revision", 64)
                changed.append("pcb_revision")
            for field_name, value in (
                ("git_url", payload.git_url),
                ("eda_url", payload.eda_url),
                ("doc_url", payload.doc_url),
            ):
                if field_name in fields:
                    setattr(bom, field_name, _clean_url(value, field_name))
                    changed.append(field_name)
            if "maintainer_id" in fields:
                maintainer = self._validate_owner(session, payload.maintainer_id)
                bom.maintainer_id = maintainer.id if maintainer else None
                changed.append("maintainer_id")
            if changed:
                record_audit(
                    session,
                    ctx,
                    action="bom.update",
                    target_type="bom",
                    target_id=bom.id,
                    summary=f"Updated BOM {bom.code}",
                    details={"fields": sorted(changed)},
                )
                _flush(session)
            loaded = self._load_bom(session, bom.id)
            return self._bom_view(session, loaded, project=loaded.project)

        return self.db.run_write(operation)

    def archive_bom(self, ctx: ServiceContext, bom_id: str) -> BomView:
        def operation(session: Session) -> BomView:
            bom = self._load_bom(session, bom_id)
            self._require_project_active(bom.project)
            if bom.status == "archived":
                raise ConflictError("bom_already_archived", "BOM is already archived")
            bom.status = "archived"
            record_audit(
                session,
                ctx,
                action="bom.archive",
                target_type="bom",
                target_id=bom.id,
                summary=f"Archived BOM {bom.code}",
            )
            _flush(session)
            loaded = self._load_bom(session, bom.id)
            return self._bom_view(session, loaded, project=loaded.project)

        return self.db.run_write(operation)

    def unarchive_bom(self, ctx: ServiceContext, bom_id: str) -> BomView:
        def operation(session: Session) -> BomView:
            bom = self._load_bom(session, bom_id)
            self._require_project_active(bom.project)
            if bom.status != "archived":
                raise ConflictError("bom_not_archived", "BOM is not archived")
            bom.status = "active"
            record_audit(
                session,
                ctx,
                action="bom.unarchive",
                target_type="bom",
                target_id=bom.id,
                summary=f"Restored BOM {bom.code}",
            )
            _flush(session)
            loaded = self._load_bom(session, bom.id)
            return self._bom_view(session, loaded, project=loaded.project)

        return self.db.run_write(operation)

    def copy_bom(self, ctx: ServiceContext, bom_id: str, payload: BomCopyRequest) -> BomView:
        def operation(session: Session) -> BomView:
            source_bom = self._load_bom(session, bom_id)
            target_project = self._load_project(session, payload.project_id)
            self._require_project_active(target_project)
            code = normalize_code(payload.code, field="bom_code")
            name = _clean_required_text(payload.name, "name", 200)
            if session.scalar(
                select(Bom.id).where(Bom.project_id == target_project.id, Bom.code == code)
            ):
                raise ConflictError("bom_code_exists", "BOM code already exists in this project")
            source_version: BomVersion | None
            if payload.source_version_id:
                source_version = self._load_version_with_parts(session, payload.source_version_id)
                if source_version.bom_id != source_bom.id:
                    raise DomainValidationError(
                        "source_version_id must belong to the source BOM",
                        code="bom_version_mismatch",
                    )
            else:
                versions = session.scalars(
                    select(BomVersion)
                    .where(BomVersion.bom_id == source_bom.id)
                    .order_by(BomVersion.created_at.desc(), BomVersion.id.desc())
                ).all()
                current = self._current_version(versions)
                source_version = current
            if source_version is None:
                raise DomainValidationError(
                    "Source BOM has no version to copy",
                    code="bom_version_required",
                )
            version_label = _clean_required_text(payload.version, "version", 32)
            fields = payload.model_fields_set
            maintainer = self._validate_owner(session, payload.maintainer_id)
            new_bom = Bom(
                project_id=target_project.id,
                code=code,
                name=name,
                description=(
                    _clean_text(payload.description, "description", 10000)
                    if "description" in fields
                    else source_bom.description
                ),
                bom_type=(
                    payload.bom_type if payload.bom_type is not None else source_bom.bom_type
                ),
                design_revision=(
                    _clean_text(payload.design_revision, "design_revision", 64)
                    if "design_revision" in fields
                    else source_bom.design_revision
                ),
                pcb_revision=(
                    _clean_text(payload.pcb_revision, "pcb_revision", 64)
                    if "pcb_revision" in fields
                    else source_bom.pcb_revision
                ),
                git_url=(
                    _clean_url(payload.git_url, "git_url")
                    if "git_url" in fields
                    else source_bom.git_url
                ),
                eda_url=(
                    _clean_url(payload.eda_url, "eda_url")
                    if "eda_url" in fields
                    else source_bom.eda_url
                ),
                doc_url=(
                    _clean_url(payload.doc_url, "doc_url")
                    if "doc_url" in fields
                    else source_bom.doc_url
                ),
                maintainer_id=(
                    maintainer.id if "maintainer_id" in fields else source_bom.maintainer_id
                ),
                created_by=ctx.actor_id,
                status="active",
            )
            session.add(new_bom)
            _flush(session)
            new_version = BomVersion(
                bom_id=new_bom.id,
                version=version_label,
                state="draft",
                created_by=ctx.actor_id,
                note=_clean_text(payload.note, "note", 1000),
                previous_version_id=source_version.id,
                design_revision=(
                    _clean_text(
                        payload.version_design_revision,
                        "version_design_revision",
                        64,
                    )
                    if "version_design_revision" in fields
                    else source_version.design_revision
                ),
                doc_url=(
                    _clean_url(payload.version_doc_url, "version_doc_url")
                    if "version_doc_url" in fields
                    else source_version.doc_url
                ),
                revision=1,
            )
            session.add(new_version)
            _flush(session)
            for source_item in source_version.items:
                session.add(self._copy_item_to_version(source_item, new_version.id))
            _flush(session)
            record_audit(
                session,
                ctx,
                action="bom.copy",
                target_type="bom",
                target_id=new_bom.id,
                summary=f"Copied BOM {source_bom.code} to {new_bom.code}",
                details={
                    "source_bom_id": source_bom.id,
                    "source_version_id": source_version.id,
                    "new_version_id": new_version.id,
                    "bom_type": new_bom.bom_type,
                },
            )
            publish_event(
                session,
                event_type="bom.version.created",
                object_type="bom_version",
                object_id=new_version.id,
                data={
                    "project_id": target_project.id,
                    "project_code": target_project.code,
                    "bom_id": new_bom.id,
                    "bom_code": new_bom.code,
                    "bom_version_id": new_version.id,
                    "version": new_version.version,
                    "copy_from_version_id": source_version.id,
                    "source_bom_id": source_bom.id,
                },
                context={"project_id": target_project.id},
                request_id=ctx.request_id,
                enabled=self.db.settings.webhook_enabled,
            )
            _flush(session)
            loaded = self._load_bom(session, new_bom.id)
            return self._bom_view(session, loaded, project=loaded.project)

        return self.db.run_write(operation)

    @staticmethod
    def _copy_item_to_version(item: BomItem, version_id: str) -> BomItem:
        return BomItem(
            bom_version_id=version_id,
            part_id=item.part_id,
            designators=item.designators,
            quantity=item.quantity,
            quantity_scale=item.quantity_scale,
            unit=item.unit,
            raw_internal_code=item.raw_internal_code,
            raw_manufacturer=item.raw_manufacturer,
            raw_mpn=item.raw_mpn,
            raw_name=item.raw_name,
            raw_package=item.raw_package,
            raw_description=item.raw_description,
            raw_supplier=item.raw_supplier,
            raw_supplier_sku=item.raw_supplier_sku,
            note=item.note,
            source=item.source,
            line_no=item.line_no,
            sort_order=item.sort_order,
            dnp=item.dnp,
            enabled=item.enabled,
            origin_item_id=item.origin_item_id or item.id,
            child_bom_version_id=item.child_bom_version_id,
            snapshot_json=(
                copy_module.deepcopy(item.snapshot_json) if item.snapshot_json is not None else None
            ),
            child_snapshot_json=(
                copy_module.deepcopy(item.child_snapshot_json)
                if item.child_snapshot_json is not None
                else None
            ),
        )

    # ------------------------------------------------------------------ versions
    def create_version(
        self, ctx: ServiceContext, bom_id: str, payload: BomVersionCreate
    ) -> BomVersionDetail:
        def operation(session: Session) -> BomVersionDetail:
            bom = self._load_bom(session, bom_id)
            self._require_project_active(bom.project)
            self._require_bom_active(bom)
            version_label = _clean_required_text(payload.version, "version", 32)
            if session.scalar(
                select(BomVersion.id).where(
                    BomVersion.bom_id == bom.id, BomVersion.version == version_label
                )
            ):
                raise ConflictError("bom_version_exists", "BOM version already exists")
            note = _clean_text(payload.note, "note", 1000)
            source: BomVersion | None = None
            if payload.copy_from_version_id:
                source = self._load_version_with_parts(session, payload.copy_from_version_id)
                if source.bom_id != bom.id:
                    raise DomainValidationError(
                        "copy_from_version_id must belong to the same BOM",
                        code="bom_version_mismatch",
                    )
            previous_version_id = payload.previous_version_id
            if previous_version_id is None:
                if source is not None:
                    previous_version_id = source.id
                else:
                    latest = session.scalar(
                        select(BomVersion)
                        .where(BomVersion.bom_id == bom.id)
                        .order_by(BomVersion.created_at.desc(), BomVersion.id.desc())
                        .limit(1)
                    )
                    previous_version_id = latest.id if latest is not None else None
            elif previous_version_id:
                previous = self._load_version(session, previous_version_id)
                if previous.bom_id != bom.id:
                    raise DomainValidationError(
                        "previous_version_id must belong to the same BOM",
                        code="bom_version_mismatch",
                    )
            actor = _require_actor(ctx)
            fields = payload.model_fields_set
            version = BomVersion(
                bom_id=bom.id,
                version=version_label,
                state="draft",
                created_by=actor,
                note=note,
                previous_version_id=previous_version_id,
                design_revision=(
                    _clean_text(payload.design_revision, "design_revision", 64)
                    if "design_revision" in fields
                    else (source.design_revision if source is not None else None)
                ),
                doc_url=(
                    _clean_url(payload.doc_url, "doc_url")
                    if "doc_url" in fields
                    else (source.doc_url if source is not None else None)
                ),
                revision=1,
            )
            session.add(version)
            _flush(session)
            if source is not None:
                for source_item in source.items:
                    session.add(self._copy_item_to_version(source_item, version.id))
                _flush(session)
            record_audit(
                session,
                ctx,
                action="bom_version.create",
                target_type="bom_version",
                target_id=version.id,
                summary=f"Created BOM version {bom.code} {version.version}",
                details={
                    "bom_id": bom.id,
                    "copy_from_version_id": payload.copy_from_version_id,
                    "note": note,
                    "previous_version_id": previous_version_id,
                    "design_revision": version.design_revision,
                },
            )
            publish_event(
                session,
                event_type="bom.version.created",
                object_type="bom_version",
                object_id=version.id,
                data={
                    "project_id": bom.project_id,
                    "project_code": bom.project.code,
                    "bom_id": bom.id,
                    "bom_code": bom.code,
                    "bom_version_id": version.id,
                    "version": version.version,
                    "copy_from_version_id": payload.copy_from_version_id,
                    "previous_version_id": previous_version_id,
                },
                context={"project_id": bom.project_id},
                request_id=ctx.request_id,
                enabled=self.db.settings.webhook_enabled,
            )
            _flush(session)
            return self._version_detail(session, self._load_version(session, version.id))

        return self.db.run_write(operation)

    def update_version(
        self, ctx: ServiceContext, version_id: str, payload: BomVersionUpdate
    ) -> BomVersionDetail:
        def operation(session: Session) -> BomVersionDetail:
            version = self._load_version(session, version_id)
            self._require_version_editable(version)
            if (
                payload.expected_revision is not None
                and payload.expected_revision != version.revision
            ):
                raise ConflictError(
                    "bom_version_conflict",
                    "The BOM version was changed by another request",
                    details={"current_revision": version.revision},
                )
            fields = payload.model_fields_set
            changed: list[str] = []
            if "version" in fields:
                if payload.version is None:
                    raise DomainValidationError(
                        "version must not be null", code="invalid_bom_version"
                    )
                label = _clean_required_text(payload.version, "version", 32)
                if label != version.version and session.scalar(
                    select(BomVersion.id).where(
                        BomVersion.bom_id == version.bom_id,
                        BomVersion.version == label,
                        BomVersion.id != version.id,
                    )
                ):
                    raise ConflictError("bom_version_exists", "BOM version already exists")
                version.version = label
                changed.append("version")
            if "note" in fields:
                note = _clean_text(payload.note, "note", 1000)
                if version.note != note:
                    version.note = note
                    changed.append("note")
            if "design_revision" in fields:
                design_revision = _clean_text(payload.design_revision, "design_revision", 64)
                if version.design_revision != design_revision:
                    version.design_revision = design_revision
                    changed.append("design_revision")
            if "doc_url" in fields:
                doc_url = _clean_url(payload.doc_url, "doc_url")
                if version.doc_url != doc_url:
                    version.doc_url = doc_url
                    changed.append("doc_url")
            if changed:
                version.revision += 1
                record_audit(
                    session,
                    ctx,
                    action="bom_version.update",
                    target_type="bom_version",
                    target_id=version.id,
                    summary=f"Updated BOM version {version.bom.code} {version.version}",
                    details={"fields": sorted(changed)},
                )
                _flush(session)
            return self._version_detail(session, self._load_version(session, version.id))

        return self.db.run_write(operation)

    def get_version(self, version_id: str) -> BomVersionDetail:
        with self.db.session() as session:
            return self._version_detail(session, self._load_version_with_parts(session, version_id))

    def child_version_options(
        self,
        *,
        q: str | None = None,
        limit: int = 50,
        exclude_version_id: str | None = None,
    ) -> list[BomChildVersionRef]:
        with self.db.session() as session:
            conditions = [BomVersion.state.in_(("released", "archived"))]
            if exclude_version_id:
                conditions.append(BomVersion.id != exclude_version_id)
            if q and q.strip():
                pattern = f"%{_escape_like(q.strip().lower())}%"
                conditions.append(
                    or_(
                        func.lower(Project.code).like(pattern, escape="\\"),
                        func.lower(Project.name).like(pattern, escape="\\"),
                        func.lower(Bom.code).like(pattern, escape="\\"),
                        func.lower(Bom.name).like(pattern, escape="\\"),
                        func.lower(BomVersion.version).like(pattern, escape="\\"),
                    )
                )
            versions = session.scalars(
                select(BomVersion)
                .join(Bom, Bom.id == BomVersion.bom_id)
                .join(Project, Project.id == Bom.project_id)
                .options(joinedload(BomVersion.bom).joinedload(Bom.project))
                .where(*conditions)
                .order_by(Project.code, Bom.code, BomVersion.version, BomVersion.id)
                .limit(limit)
            ).all()
            return [self._child_ref(version) for version in versions]

    @staticmethod
    def _diff_designator_signature(item: BomItem) -> frozenset[str]:
        return frozenset(designator_tokens(item.designators))

    @staticmethod
    def _diff_semantic_key(item: BomItem) -> tuple[Any, ...]:
        if item.part_id:
            return ("part", item.part_id)
        if item.child_bom_version_id:
            return ("child", item.child_bom_version_id)
        return (
            "raw",
            item.raw_internal_code,
            item.raw_manufacturer,
            item.raw_mpn,
            item.raw_name,
            item.raw_package,
        )

    @staticmethod
    def _diff_fields(base: BomItem, other: BomItem) -> list[str]:
        changed: list[str] = []
        if base.part_id != other.part_id:
            changed.append("part_id")
        if base.child_bom_version_id != other.child_bom_version_id:
            changed.append("child_bom_version_id")
        base_quantity = Decimal(base.quantity).scaleb(-base.quantity_scale)
        other_quantity = Decimal(other.quantity).scaleb(-other.quantity_scale)
        if base_quantity != other_quantity:
            changed.append("quantity")
        if base.unit != other.unit:
            changed.append("unit")
        if bool(base.dnp) != bool(other.dnp):
            changed.append("dnp")
        if bool(base.enabled) != bool(other.enabled):
            changed.append("enabled")
        if set(designator_tokens(base.designators)) != set(designator_tokens(other.designators)):
            changed.append("designators")
        for field_name in (
            "raw_internal_code",
            "raw_manufacturer",
            "raw_mpn",
            "raw_name",
            "raw_package",
            "raw_description",
            "raw_supplier",
            "raw_supplier_sku",
            "note",
            "source",
            "line_no",
        ):
            if getattr(base, field_name) != getattr(other, field_name):
                changed.append(field_name)
        return changed

    def _diff_parent_references(
        self, session: Session, version_ids: set[str]
    ) -> list[BomDiffParentReferenceView]:
        if not version_ids:
            return []
        rows = session.execute(
            select(BomItem, BomVersion, Bom, Project)
            .join(BomVersion, BomVersion.id == BomItem.bom_version_id)
            .join(Bom, Bom.id == BomVersion.bom_id)
            .join(Project, Project.id == Bom.project_id)
            .where(BomItem.child_bom_version_id.in_(version_ids))
            .order_by(
                Project.code,
                Bom.code,
                BomVersion.version,
                BomItem.sort_order,
                BomItem.id,
            )
        ).all()
        labels = self._version_labels(session, version_ids)
        return [
            BomDiffParentReferenceView(
                parent_bom_version_id=version.id,
                parent_bom_version=version.version,
                parent_bom_state=version.state,
                parent_bom_id=bom.id,
                parent_bom_code=bom.code,
                parent_bom_name=bom.name,
                project_id=project.id,
                project_code=project.code,
                project_name=project.name,
                bom_item_id=item.id,
                designators=item.designators,
                quantity=format_scaled(item.quantity, item.quantity_scale),
                quantity_scale=item.quantity_scale,
                unit=item.unit,
                dnp=bool(item.dnp),
                enabled=bool(item.enabled),
                referenced_version_id=item.child_bom_version_id or "",
                referenced_version=labels.get(item.child_bom_version_id or "", ""),
            )
            for item, version, bom, project in rows
        ]

    def _diff_purchase_requests(
        self, session: Session, version_ids: set[str]
    ) -> list[BomDiffPurchaseRequestView]:
        if not version_ids:
            return []
        requests = session.scalars(
            select(PurchaseRequest)
            .where(PurchaseRequest.bom_version_id.in_(version_ids))
            .order_by(PurchaseRequest.created_at.desc(), PurchaseRequest.id)
        ).all()
        request_ids = [request.id for request in requests]
        allocated: dict[str, int] = {}
        if request_ids:
            allocated = {
                request_id: int(quantity or 0)
                for request_id, quantity in session.execute(
                    select(
                        PurchaseAllocation.purchase_request_id,
                        func.coalesce(func.sum(PurchaseAllocation.allocated_qty), 0),
                    )
                    .where(PurchaseAllocation.purchase_request_id.in_(request_ids))
                    .group_by(PurchaseAllocation.purchase_request_id)
                ).all()
            }
        results: list[BomDiffPurchaseRequestView] = []
        for request in requests:
            part = request.part
            scale = part.quantity_scale
            allocated_qty = allocated.get(request.id, 0)
            results.append(
                BomDiffPurchaseRequestView(
                    request_id=request.id,
                    part_id=part.id,
                    part_internal_code=part.internal_code,
                    part_name=part.name,
                    state=request.state,
                    source_type=request.source_type,
                    project_id=request.project_id,
                    project_code=request.project.code if request.project else None,
                    bom_version_id=request.bom_version_id,
                    bom_version=(
                        request.bom_version.version if request.bom_version is not None else None
                    ),
                    planned_quantity=request.planned_quantity,
                    basis=request.basis,
                    requested_qty=format_scaled(request.requested_qty, scale),
                    allocated_qty=format_scaled(allocated_qty, scale),
                    remaining_qty=format_scaled(
                        max(0, request.requested_qty - allocated_qty), scale
                    ),
                )
            )
        return results

    def _build_diff_impact(
        self,
        session: Session,
        base_version: BomVersion,
        other_version: BomVersion,
        planned_quantity: int,
    ) -> BomVersionDiffImpactView:
        base_shortage = analyze_shortage(session, base_version, planned_quantity)
        other_shortage = analyze_shortage(session, other_version, planned_quantity)
        base_map = {part.part_id: part for part in base_shortage.parts}
        other_map = {part.part_id: part for part in other_shortage.parts}
        parts: list[BomDiffImpactPartView] = []
        new_shortage_part_ids: list[str] = []
        for part_id in sorted(set(base_map) | set(other_map)):
            base = base_map.get(part_id)
            other = other_map.get(part_id)
            source = other or base
            assert source is not None
            scale = source.quantity_scale

            base_requirement = self._impact_requirement(base, scale)
            other_requirement = self._impact_requirement(other, scale)
            base_realtime = self._impact_shortage(base, "realtime_shortage", scale)
            other_realtime = self._impact_shortage(other, "realtime_shortage", scale)
            base_projected = self._impact_shortage(base, "projected_shortage", scale)
            other_projected = self._impact_shortage(other, "projected_shortage", scale)
            if base is None:
                change = "added"
            elif other is None:
                change = "removed"
            elif base_requirement != other_requirement:
                change = "changed"
            else:
                change = "unchanged"
            new_shortage = other_realtime > base_realtime and other_realtime > 0
            if new_shortage:
                new_shortage_part_ids.append(part_id)
            parts.append(
                BomDiffImpactPartView(
                    part_id=part_id,
                    internal_code=source.internal_code,
                    name=source.name,
                    manufacturer_name=source.manufacturer_name,
                    mpn=source.mpn,
                    package=source.package,
                    base_unit=source.base_unit,
                    quantity_scale=scale,
                    change=change,  # type: ignore[arg-type]
                    base_per_unit_quantity=(
                        base.per_unit_quantity if base else format_scaled(0, scale)
                    ),
                    other_per_unit_quantity=(
                        other.per_unit_quantity if other else format_scaled(0, scale)
                    ),
                    base_requirement=format_scaled(base_requirement, scale),
                    other_requirement=format_scaled(other_requirement, scale),
                    delta_requirement=format_scaled(other_requirement - base_requirement, scale),
                    available_stock=source.available_stock,
                    in_transit=source.in_transit,
                    base_realtime_shortage=format_scaled(base_realtime, scale),
                    other_realtime_shortage=format_scaled(other_realtime, scale),
                    base_projected_shortage=format_scaled(base_projected, scale),
                    other_projected_shortage=format_scaled(other_projected, scale),
                    new_shortage=new_shortage,
                )
            )
        version_ids = {base_version.id, other_version.id}
        return BomVersionDiffImpactView(
            planned_quantity=planned_quantity,
            calculated_at=utcnow(),
            parts=parts,
            new_shortage_part_ids=new_shortage_part_ids,
            parent_references=self._diff_parent_references(session, version_ids),
            purchase_requests=self._diff_purchase_requests(session, version_ids),
            base_pending_count=len(base_shortage.pending),
            other_pending_count=len(other_shortage.pending),
            base_excluded_count=len(base_shortage.excluded),
            other_excluded_count=len(other_shortage.excluded),
        )

    @staticmethod
    def _impact_requirement(value: Any, scale: int) -> int:
        return parse_scaled(value.requirement, scale, "quantity") if value else 0

    @staticmethod
    def _impact_shortage(value: Any, field: str, scale: int) -> int:
        return parse_scaled(getattr(value, field), scale, "quantity") if value else 0

    def _build_version_diff(
        self,
        session: Session,
        base_version: BomVersion,
        other_version: BomVersion,
        *,
        planned_quantity: int = 1,
        include_impact: bool = True,
    ) -> BomVersionDiffView:
        base_items = sorted(
            base_version.items,
            key=lambda row: (row.sort_order, row.created_at, row.id),
        )
        other_items = sorted(
            other_version.items,
            key=lambda row: (row.sort_order, row.created_at, row.id),
        )
        base_remaining = list(base_items)
        other_remaining = list(other_items)
        pairs: list[tuple[BomItem, BomItem]] = []

        def take_pair(base_item: BomItem, other_item: BomItem) -> None:
            base_remaining.remove(base_item)
            other_remaining.remove(other_item)
            pairs.append((base_item, other_item))

        # 0. Stable line origin identity (copied versions preserve the root item id).
        other_by_origin: dict[str, list[BomItem]] = {}
        for other_item in other_remaining:
            if other_item.origin_item_id:
                other_by_origin.setdefault(other_item.origin_item_id, []).append(other_item)
        for base_item in list(base_remaining):
            if not base_item.origin_item_id:
                continue
            candidates = other_by_origin.get(base_item.origin_item_id)
            if candidates:
                take_pair(base_item, candidates.pop(0))

        # 1. Same designator set means the same physical BOM line even when other
        #    fields (part, quantity, DNP) changed.
        other_by_signature: dict[frozenset[str], list[BomItem]] = {}
        for other_item in other_remaining:
            signature = self._diff_designator_signature(other_item)
            if signature:
                other_by_signature.setdefault(signature, []).append(other_item)
        for base_item in list(base_remaining):
            signature = self._diff_designator_signature(base_item)
            candidates = other_by_signature.get(signature) if signature else None
            if candidates:
                take_pair(base_item, candidates.pop(0))

        # 2. Designators that changed but still overlap (for example R1 -> R1, R2).
        for base_item in list(base_remaining):
            base_signature = self._diff_designator_signature(base_item)
            if not base_signature:
                continue
            best: BomItem | None = None
            best_score = 0
            for other_item in other_remaining:
                score = len(base_signature & self._diff_designator_signature(other_item))
                if score > best_score:
                    best = other_item
                    best_score = score
            if best is not None:
                take_pair(base_item, best)

        # 3. Same semantic identity (same part, child BOM version, or raw identity).
        other_by_key: dict[tuple[Any, ...], list[BomItem]] = {}
        for other_item in other_remaining:
            other_by_key.setdefault(self._diff_semantic_key(other_item), []).append(other_item)
        for base_item in list(base_remaining):
            candidates = other_by_key.get(self._diff_semantic_key(base_item))
            if candidates:
                take_pair(base_item, candidates.pop(0))

        base_refs = self._child_version_refs(session, base_items)
        other_refs = self._child_version_refs(session, other_items)
        ordered: list[tuple[tuple[Any, ...], BomVersionDiffChange]] = []
        changed_count = 0
        unchanged_count = 0
        for base_item, other_item in pairs:
            changed_fields = self._diff_fields(base_item, other_item)
            if changed_fields:
                changed_count += 1
            else:
                unchanged_count += 1
            if changed_fields:
                ordered.append(
                    (
                        (
                            min(base_item.sort_order, other_item.sort_order),
                            1,
                            base_item.id,
                        ),
                        BomVersionDiffChange(
                            change_type="changed",
                            changed_fields=changed_fields,
                            base=self._item_view(session, base_item, child_refs=base_refs),
                            other=self._item_view(session, other_item, child_refs=other_refs),
                        ),
                    )
                )
        for base_item in base_remaining:
            ordered.append(
                (
                    (base_item.sort_order, 0, base_item.id),
                    BomVersionDiffChange(
                        change_type="removed",
                        changed_fields=[],
                        base=self._item_view(session, base_item, child_refs=base_refs),
                        other=None,
                    ),
                )
            )
        for other_item in other_remaining:
            ordered.append(
                (
                    (other_item.sort_order, 2, other_item.id),
                    BomVersionDiffChange(
                        change_type="added",
                        changed_fields=[],
                        base=None,
                        other=self._item_view(session, other_item, child_refs=other_refs),
                    ),
                )
            )
        ordered.sort(key=lambda row: row[0])
        base_bom = base_version.bom
        other_bom = other_version.bom
        base_project = base_bom.project
        other_project = other_bom.project
        impact = (
            self._build_diff_impact(session, base_version, other_version, planned_quantity)
            if include_impact
            else None
        )
        return BomVersionDiffView(
            base_version_id=base_version.id,
            base_version=base_version.version,
            other_version_id=other_version.id,
            other_version=other_version.version,
            bom_id=base_bom.id,
            bom_code=base_bom.code,
            bom_name=base_bom.name,
            project_id=base_project.id,
            project_code=base_project.code,
            project_name=base_project.name,
            base_bom_id=base_bom.id,
            base_bom_code=base_bom.code,
            base_bom_name=base_bom.name,
            base_project_id=base_project.id,
            base_project_code=base_project.code,
            base_project_name=base_project.name,
            other_bom_id=other_bom.id,
            other_bom_code=other_bom.code,
            other_bom_name=other_bom.name,
            other_project_id=other_project.id,
            other_project_code=other_project.code,
            other_project_name=other_project.name,
            planned_quantity=planned_quantity,
            compared_at=utcnow(),
            summary=BomVersionDiffSummary(
                added=len(other_remaining),
                removed=len(base_remaining),
                changed=changed_count,
                unchanged=unchanged_count,
            ),
            changes=[change for _, change in ordered],
            impact=impact,
        )

    def get_version_diff(
        self,
        version_id: str,
        other_version_id: str,
        planned_quantity: int = 1,
    ) -> BomVersionDiffView:
        if planned_quantity < 1:
            raise DomainValidationError(
                "planned_quantity must be positive", code="invalid_quantity"
            )
        with self.db.session() as session:
            base_version = self._load_version_with_parts(session, version_id)
            other_version = self._load_version_with_parts(session, other_version_id)
            return self._build_version_diff(
                session,
                base_version,
                other_version,
                planned_quantity=planned_quantity,
            )

    @staticmethod
    def _path_step_from(
        project: Project,
        bom: Bom,
        version: BomVersion,
        item: BomItem,
    ) -> BomPathStepView:
        return BomPathStepView(
            project_id=project.id,
            project_code=project.code,
            project_name=project.name,
            bom_id=bom.id,
            bom_code=bom.code,
            bom_name=bom.name,
            bom_version_id=version.id,
            version=version.version,
            state=version.state,
            bom_item_id=item.id,
            designators=item.designators,
            quantity=format_scaled(item.quantity, item.quantity_scale),
            quantity_scale=item.quantity_scale,
            unit=item.unit,
            dnp=bool(item.dnp),
            enabled=bool(item.enabled),
            child_bom_version_id=item.child_bom_version_id,
        )

    @staticmethod
    def _decimal_text(value: Decimal) -> str:
        text = format(value, "f")
        if "." in text:
            text = text.rstrip("0").rstrip(".")
        return text or "0"

    def where_used(
        self,
        part_id: str,
        *,
        page: PageParams,
        project_id: str | None = None,
        bom_id: str | None = None,
        state: str | None = None,
        bom_type: str | None = None,
        version_scope: str | None = None,
        reference_scope: str | None = None,
        include_subassemblies: bool = True,
    ) -> Page[WhereUsedView]:
        if state is not None and state not in {"draft", "released", "archived"}:
            raise DomainValidationError(
                "state must be draft, released, or archived", code="invalid_status"
            )
        if bom_type is not None and bom_type not in {
            "pcb",
            "board",
            "module",
            "system",
            "generic",
        }:
            raise DomainValidationError("Invalid BOM type", code="invalid_bom_type")
        if version_scope is not None and version_scope not in {
            "all",
            "current",
            "history",
        }:
            raise DomainValidationError(
                "version_scope must be all, current, or history",
                code="invalid_version_scope",
            )
        if reference_scope is not None and reference_scope not in {
            "all",
            "direct",
            "indirect",
        }:
            raise DomainValidationError(
                "reference_scope must be all, direct, or indirect",
                code="invalid_reference_scope",
            )
        with self.db.session() as session:
            part = session.get(Part, part_id)
            if part is None:
                raise NotFoundError("Part not found", code="part_not_found")
            direct_rows = session.execute(
                select(BomItem, BomVersion, Bom, Project)
                .join(BomVersion, BomVersion.id == BomItem.bom_version_id)
                .join(Bom, Bom.id == BomVersion.bom_id)
                .join(Project, Project.id == Bom.project_id)
                .where(BomItem.part_id == part.id)
                .order_by(
                    Project.code,
                    Bom.code,
                    BomVersion.version,
                    BomItem.sort_order,
                    BomItem.id,
                )
            ).all()
            parent_map: dict[str, list[tuple[BomItem, BomVersion, Bom, Project]]] = {}
            all_bom_ids: set[str] = {row_bom.id for _, _, row_bom, _ in direct_rows}
            if include_subassemblies:
                parent_rows = session.execute(
                    select(BomItem, BomVersion, Bom, Project)
                    .join(BomVersion, BomVersion.id == BomItem.bom_version_id)
                    .join(Bom, Bom.id == BomVersion.bom_id)
                    .join(Project, Project.id == Bom.project_id)
                    .where(BomItem.child_bom_version_id.is_not(None))
                    .order_by(
                        Project.code,
                        Bom.code,
                        BomVersion.version,
                        BomItem.sort_order,
                        BomItem.id,
                    )
                ).all()
                for row_item, row_version, row_bom, row_project in parent_rows:
                    all_bom_ids.add(row_bom.id)
                    assert row_item.child_bom_version_id is not None
                    parent_map.setdefault(row_item.child_bom_version_id, []).append(
                        (row_item, row_version, row_bom, row_project)
                    )
            current_versions = self._current_version_ids_for_boms(session, all_bom_ids)

            entries: list[WhereUsedView] = []

            def add_entry(
                *,
                root_project: Project,
                root_bom: Bom,
                root_version: BomVersion,
                leaf_item: BomItem,
                leaf_path: list[BomPathStepView],
                direct: bool,
                converted: Decimal | None,
                multiplier: Decimal,
                dnp_effective: bool,
                enabled_effective: bool,
                issue: str | None,
            ) -> None:
                per_root = (
                    self._decimal_text(converted * multiplier) if converted is not None else None
                )
                entries.append(
                    WhereUsedView(
                        part_id=part.id,
                        internal_code=part.internal_code,
                        name=part.name,
                        base_unit=part.base_unit,
                        quantity_scale=part.quantity_scale,
                        project_id=root_project.id,
                        project_code=root_project.code,
                        project_name=root_project.name,
                        bom_id=root_bom.id,
                        bom_code=root_bom.code,
                        bom_name=root_bom.name,
                        bom_type=root_bom.bom_type,  # type: ignore[arg-type]
                        bom_version_id=root_version.id,
                        version=root_version.version,
                        state=root_version.state,
                        is_current_version=(current_versions.get(root_bom.id) == root_version.id),
                        bom_item_id=leaf_item.id,
                        designators=leaf_item.designators,
                        designator_list=designator_list(leaf_item.designators),
                        quantity=format_scaled(leaf_item.quantity, leaf_item.quantity_scale),
                        unit=leaf_item.unit,
                        dnp=dnp_effective,
                        enabled=enabled_effective,
                        direct=direct,
                        level=len(leaf_path),
                        per_root_quantity=per_root,
                        quantity_issue=issue,
                        path=leaf_path,
                    )
                )

            def collect(
                leaf_item: BomItem,
                converted: Decimal | None,
                issue: str | None,
                version_id: str,
                suffix_path: list[BomPathStepView],
                multiplier: Decimal,
                dnp_flag: bool,
                enabled_flag: bool,
                depth: int,
                visited: set[str],
            ) -> None:
                for parent_item, parent_version, parent_bom, parent_project in parent_map.get(
                    version_id, []
                ):
                    if parent_version.id in visited:
                        continue
                    if depth >= MAX_BOM_DEPTH:
                        continue
                    step = self._path_step_from(
                        parent_project, parent_bom, parent_version, parent_item
                    )
                    path = [step, *suffix_path]
                    parent_quantity = Decimal(parent_item.quantity).scaleb(
                        -parent_item.quantity_scale
                    )
                    next_multiplier = multiplier * parent_quantity
                    add_entry(
                        root_project=parent_project,
                        root_bom=parent_bom,
                        root_version=parent_version,
                        leaf_item=leaf_item,
                        leaf_path=path,
                        direct=False,
                        converted=converted,
                        multiplier=next_multiplier,
                        dnp_effective=dnp_flag or bool(parent_item.dnp),
                        enabled_effective=enabled_flag and bool(parent_item.enabled),
                        issue=issue,
                    )
                    collect(
                        leaf_item,
                        converted,
                        issue,
                        parent_version.id,
                        path,
                        next_multiplier,
                        dnp_flag or bool(parent_item.dnp),
                        enabled_flag and bool(parent_item.enabled),
                        depth + 1,
                        visited | {parent_version.id},
                    )

            for leaf_item, leaf_version, leaf_bom, leaf_project in direct_rows:
                leaf_step = self._path_step_from(leaf_project, leaf_bom, leaf_version, leaf_item)
                quantity = Decimal(leaf_item.quantity).scaleb(-leaf_item.quantity_scale)
                try:
                    converted = convert_inventory_decimal(quantity, leaf_item.unit, part.base_unit)
                    issue = None
                except ValueError:
                    converted = None
                    issue = "unit_incompatible"
                add_entry(
                    root_project=leaf_project,
                    root_bom=leaf_bom,
                    root_version=leaf_version,
                    leaf_item=leaf_item,
                    leaf_path=[leaf_step],
                    direct=True,
                    converted=converted,
                    multiplier=Decimal(1),
                    dnp_effective=bool(leaf_item.dnp),
                    enabled_effective=bool(leaf_item.enabled),
                    issue=issue,
                )
                if not include_subassemblies:
                    continue

                collect(
                    leaf_item,
                    converted,
                    issue,
                    leaf_version.id,
                    [leaf_step],
                    Decimal(1),
                    bool(leaf_item.dnp),
                    bool(leaf_item.enabled),
                    0,
                    {leaf_version.id},
                )

            filtered = [
                entry
                for entry in entries
                if (project_id is None or entry.project_id == project_id)
                and (bom_id is None or entry.bom_id == bom_id)
                and (state is None or entry.state == state)
                and (bom_type is None or entry.bom_type == bom_type)
                and (
                    version_scope in {None, "all"}
                    or (version_scope == "current" and entry.is_current_version)
                    or (version_scope == "history" and not entry.is_current_version)
                )
                and (
                    reference_scope in {None, "all"}
                    or (reference_scope == "direct" and entry.direct)
                    or (reference_scope == "indirect" and not entry.direct)
                )
            ]
            filtered.sort(
                key=lambda entry: (
                    entry.project_code,
                    entry.bom_code,
                    entry.version,
                    entry.level,
                    entry.designators or "",
                    entry.bom_item_id,
                    tuple(step.bom_item_id for step in entry.path),
                )
            )
            total = len(filtered)
            items = filtered[page.offset : page.offset + page.page_size]
            return make_page(items, total, page.page, page.page_size)

    def sub_bom_where_used(
        self,
        bom_id: str,
        *,
        version_id: str | None = None,
        page: PageParams,
        project_id: str | None = None,
        state: str | None = None,
        bom_type: str | None = None,
        include_indirect: bool = True,
        outdated_only: bool = False,
    ) -> Page[SubBomUsageView]:
        if state is not None and state not in {"draft", "released", "archived"}:
            raise DomainValidationError(
                "state must be draft, released, or archived", code="invalid_status"
            )
        if bom_type is not None and bom_type not in {
            "pcb",
            "board",
            "module",
            "system",
            "generic",
        }:
            raise DomainValidationError("Invalid BOM type", code="invalid_bom_type")
        with self.db.session() as session:
            target_bom = self._load_bom(session, bom_id)
            target_version: BomVersion | None = None
            if version_id:
                target_version = self._load_version(session, version_id)
                if target_version.bom_id != target_bom.id:
                    raise DomainValidationError(
                        "version_id must belong to the target BOM",
                        code="bom_version_mismatch",
                    )
            target_versions = session.scalars(
                select(BomVersion).where(BomVersion.bom_id == target_bom.id)
            ).all()
            latest_version = self._current_version(target_versions)
            version_labels = {version.id: version.version for version in target_versions}
            target_version_ids = (
                {target_version.id}
                if target_version is not None
                else {version.id for version in target_versions}
            )
            entries: list[SubBomUsageView] = []
            if target_version_ids:
                direct_rows = session.execute(
                    select(BomItem, BomVersion, Bom, Project)
                    .join(BomVersion, BomVersion.id == BomItem.bom_version_id)
                    .join(Bom, Bom.id == BomVersion.bom_id)
                    .join(Project, Project.id == Bom.project_id)
                    .where(BomItem.child_bom_version_id.in_(target_version_ids))
                    .order_by(
                        Project.code,
                        Bom.code,
                        BomVersion.version,
                        BomItem.sort_order,
                        BomItem.id,
                    )
                ).all()
                parent_map: dict[str, list[tuple[BomItem, BomVersion, Bom, Project]]] = {}
                if include_indirect:
                    parent_rows = session.execute(
                        select(BomItem, BomVersion, Bom, Project)
                        .join(BomVersion, BomVersion.id == BomItem.bom_version_id)
                        .join(Bom, Bom.id == BomVersion.bom_id)
                        .join(Project, Project.id == Bom.project_id)
                        .where(BomItem.child_bom_version_id.is_not(None))
                        .order_by(
                            Project.code,
                            Bom.code,
                            BomVersion.version,
                            BomItem.sort_order,
                            BomItem.id,
                        )
                    ).all()
                    for row_item, row_version, row_bom, row_project in parent_rows:
                        parent_map.setdefault(row_item.child_bom_version_id or "", []).append(
                            (row_item, row_version, row_bom, row_project)
                        )

                def add_entry(
                    *,
                    root_project: Project,
                    root_bom: Bom,
                    root_version: BomVersion,
                    ref_item: BomItem,
                    referenced_version_id: str,
                    path: list[BomPathStepView],
                    direct: bool,
                    dnp_effective: bool,
                    enabled_effective: bool,
                ) -> None:
                    entries.append(
                        SubBomUsageView(
                            target_bom_id=target_bom.id,
                            target_bom_code=target_bom.code,
                            target_bom_name=target_bom.name,
                            target_version_id=(target_version.id if target_version else None),
                            target_version=(target_version.version if target_version else None),
                            referenced_version_id=referenced_version_id,
                            referenced_version=version_labels.get(referenced_version_id, ""),
                            latest_version_id=(latest_version.id if latest_version else None),
                            latest_version=(latest_version.version if latest_version else None),
                            outdated=(
                                latest_version is not None
                                and referenced_version_id != latest_version.id
                            ),
                            project_id=root_project.id,
                            project_code=root_project.code,
                            project_name=root_project.name,
                            bom_id=root_bom.id,
                            bom_code=root_bom.code,
                            bom_name=root_bom.name,
                            bom_type=root_bom.bom_type,  # type: ignore[arg-type]
                            bom_version_id=root_version.id,
                            version=root_version.version,
                            state=root_version.state,
                            bom_item_id=ref_item.id,
                            designators=ref_item.designators,
                            quantity=format_scaled(ref_item.quantity, ref_item.quantity_scale),
                            quantity_scale=ref_item.quantity_scale,
                            unit=ref_item.unit,
                            dnp=dnp_effective,
                            enabled=enabled_effective,
                            direct=direct,
                            level=len(path),
                            path=path,
                        )
                    )

                def collect(
                    current_version_id: str,
                    suffix_path: list[BomPathStepView],
                    dnp_flag: bool,
                    enabled_flag: bool,
                    depth: int,
                    visited: set[str],
                    referenced_version_id: str,
                ) -> None:
                    for (
                        parent_item,
                        parent_version,
                        parent_bom,
                        parent_project,
                    ) in parent_map.get(current_version_id, []):
                        if parent_version.id in visited:
                            continue
                        if depth >= MAX_BOM_DEPTH:
                            continue
                        step = self._path_step_from(
                            parent_project, parent_bom, parent_version, parent_item
                        )
                        path = [step, *suffix_path]
                        dnp_effective = dnp_flag or bool(parent_item.dnp)
                        enabled_effective = enabled_flag and bool(parent_item.enabled)
                        add_entry(
                            root_project=parent_project,
                            root_bom=parent_bom,
                            root_version=parent_version,
                            ref_item=parent_item,
                            referenced_version_id=referenced_version_id,
                            path=path,
                            direct=False,
                            dnp_effective=dnp_effective,
                            enabled_effective=enabled_effective,
                        )
                        collect(
                            parent_version.id,
                            path,
                            dnp_effective,
                            enabled_effective,
                            depth + 1,
                            visited | {parent_version.id},
                            referenced_version_id,
                        )

                for (
                    ref_item,
                    ref_version,
                    ref_bom,
                    ref_project,
                ) in direct_rows:
                    referenced_version_id = ref_item.child_bom_version_id or ""
                    step = self._path_step_from(ref_project, ref_bom, ref_version, ref_item)
                    add_entry(
                        root_project=ref_project,
                        root_bom=ref_bom,
                        root_version=ref_version,
                        ref_item=ref_item,
                        referenced_version_id=referenced_version_id,
                        path=[step],
                        direct=True,
                        dnp_effective=bool(ref_item.dnp),
                        enabled_effective=bool(ref_item.enabled),
                    )
                    if include_indirect:
                        collect(
                            ref_version.id,
                            [step],
                            bool(ref_item.dnp),
                            bool(ref_item.enabled),
                            0,
                            {ref_version.id},
                            referenced_version_id,
                        )
            filtered = [
                entry
                for entry in entries
                if (project_id is None or entry.project_id == project_id)
                and (state is None or entry.state == state)
                and (bom_type is None or entry.bom_type == bom_type)
                and (not outdated_only or entry.outdated)
            ]
            filtered.sort(
                key=lambda entry: (
                    entry.project_code,
                    entry.bom_code,
                    entry.version,
                    entry.level,
                    entry.bom_item_id,
                    tuple(step.bom_item_id for step in entry.path),
                )
            )
            total = len(filtered)
            items = filtered[page.offset : page.offset + page.page_size]
            return make_page(items, total, page.page, page.page_size)

    def get_tree(self, version_id: str, planned_quantity: int | None = None) -> BomTreeView:
        with self.db.session() as session:
            root_version = self._load_version_with_parts(session, version_id)
            issues: list[BomTreeIssueView] = []
            node_count = 0
            max_depth = 0
            truncated = False
            version_cache: dict[str, BomVersion] = {root_version.id: root_version}

            def load_version(child_version_id: str) -> BomVersion | None:
                if child_version_id in version_cache:
                    return version_cache[child_version_id]
                child = session.scalar(
                    select(BomVersion)
                    .options(
                        joinedload(BomVersion.bom).joinedload(Bom.project),
                        selectinload(BomVersion.items)
                        .joinedload(BomItem.part)
                        .joinedload(Part.manufacturer),
                    )
                    .where(BomVersion.id == child_version_id)
                    .execution_options(populate_existing=True)
                )
                if child is not None:
                    version_cache[child.id] = child
                return child

            def build_node(
                current_version: BomVersion,
                depth: int,
                multiplier: Decimal,
                ancestors: set[str],
                path_prefix: list[BomPathStepView],
            ) -> BomTreeNodeView:
                nonlocal node_count, max_depth, truncated
                node_count += 1
                max_depth = max(max_depth, depth)
                bom = current_version.bom
                project = bom.project
                if node_count > MAX_BOM_TREE_NODES:
                    truncated = True
                    issues.append(
                        BomTreeIssueView(
                            code="bom_tree_too_large",
                            message="BOM tree exceeded the configured node limit",
                            bom_version_id=current_version.id,
                            path=path_prefix,
                        )
                    )
                    return BomTreeNodeView(
                        bom_version_id=current_version.id,
                        bom_id=bom.id,
                        bom_code=bom.code,
                        bom_name=bom.name,
                        bom_type=bom.bom_type,  # type: ignore[arg-type]
                        project_id=project.id,
                        project_code=project.code,
                        project_name=project.name,
                        version=current_version.version,
                        state=current_version.state,
                        depth=depth,
                        items=[],
                    )
                tree_items: list[BomTreeItemView] = []
                ordered_items = sorted(
                    current_version.items,
                    key=lambda row: (row.sort_order, row.created_at, row.id),
                )
                for item in ordered_items:
                    step = self._path_step_from(project, bom, current_version, item)
                    item_path = [*path_prefix, step]
                    node_count += 1
                    if node_count > MAX_BOM_TREE_NODES:
                        truncated = True
                        issues.append(
                            BomTreeIssueView(
                                code="bom_tree_too_large",
                                message="BOM tree exceeded the configured node limit",
                                bom_version_id=current_version.id,
                                path=item_path,
                            )
                        )
                        break
                    child_node: BomTreeNodeView | None = None
                    child_version: BomChildVersionRef | None = None
                    if item.child_bom_version_id is not None:
                        child = load_version(item.child_bom_version_id)
                        if child is None:
                            issues.append(
                                BomTreeIssueView(
                                    code="child_bom_version_missing",
                                    message="Referenced child BOM version no longer exists",
                                    bom_version_id=current_version.id,
                                    path=item_path,
                                )
                            )
                        else:
                            child_version = self._child_ref(child)
                            if child.id in ancestors:
                                issues.append(
                                    BomTreeIssueView(
                                        code="subassembly_cycle",
                                        message="Sub-BOM reference creates a cycle",
                                        bom_version_id=current_version.id,
                                        path=item_path,
                                    )
                                )
                            elif child.state not in {"released", "archived"}:
                                issues.append(
                                    BomTreeIssueView(
                                        code="child_bom_version_not_locked",
                                        message=(
                                            "Referenced child BOM version is not released "
                                            "or archived"
                                        ),
                                        bom_version_id=current_version.id,
                                        path=item_path,
                                    )
                                )
                            elif depth >= MAX_BOM_DEPTH:
                                issues.append(
                                    BomTreeIssueView(
                                        code="subassembly_depth_exceeded",
                                        message="Sub-BOM nesting exceeds the supported depth",
                                        bom_version_id=current_version.id,
                                        path=item_path,
                                    )
                                )
                            else:
                                child_quantity = Decimal(item.quantity).scaleb(-item.quantity_scale)
                                child_node = build_node(
                                    child,
                                    depth + 1,
                                    multiplier * child_quantity,
                                    ancestors | {child.id},
                                    item_path,
                                )
                    quantity = Decimal(item.quantity).scaleb(-item.quantity_scale)
                    per_root = quantity * multiplier
                    unit_issue = None
                    if item.part is not None:
                        try:
                            converted = convert_inventory_decimal(
                                per_root, item.unit, item.part.base_unit
                            )
                            per_root_text = self._decimal_text(converted)
                        except ValueError:
                            per_root_text = self._decimal_text(per_root)
                            unit_issue = "unit_incompatible"
                    else:
                        per_root_text = self._decimal_text(per_root)
                    tree_items.append(
                        BomTreeItemView(
                            id=item.id,
                            sort_order=item.sort_order,
                            designators=item.designators,
                            designator_list=designator_list(item.designators),
                            designator_count=len(designator_list(item.designators)),
                            dnp=bool(item.dnp),
                            enabled=bool(item.enabled),
                            note=item.note,
                            quantity=format_scaled(item.quantity, item.quantity_scale),
                            quantity_scale=item.quantity_scale,
                            unit=item.unit,
                            raw_internal_code=item.raw_internal_code,
                            raw_manufacturer=item.raw_manufacturer,
                            raw_mpn=item.raw_mpn,
                            raw_name=item.raw_name,
                            raw_package=item.raw_package,
                            raw_description=item.raw_description,
                            raw_supplier=item.raw_supplier,
                            raw_supplier_sku=item.raw_supplier_sku,
                            part=(_part_reference(item.part) if item.part is not None else None),
                            child_version=child_version,
                            root_multiplier=self._decimal_text(multiplier),
                            per_root_quantity=per_root_text,
                            unit_issue=unit_issue,
                            warnings=self._item_warnings(item),
                            child=child_node,
                        )
                    )
                return BomTreeNodeView(
                    bom_version_id=current_version.id,
                    bom_id=bom.id,
                    bom_code=bom.code,
                    bom_name=bom.name,
                    bom_type=bom.bom_type,  # type: ignore[arg-type]
                    project_id=project.id,
                    project_code=project.code,
                    project_name=project.name,
                    version=current_version.version,
                    state=current_version.state,
                    depth=depth,
                    items=tree_items,
                )

            root_node = build_node(root_version, 0, Decimal(1), {root_version.id}, [])
            return BomTreeView(
                root=root_node,
                planned_quantity=planned_quantity,
                node_count=node_count,
                max_depth=max_depth,
                truncated=truncated,
                issues=issues,
                calculated_at=utcnow(),
            )

    def get_bom_item_ai_context(self, item_id: str) -> dict[str, Any]:
        with self.db.session() as session:
            item = session.get(BomItem, item_id)
            if item is None:
                raise NotFoundError("BOM item not found", code="bom_item_not_found")
            part = item.part
            return {
                "item_id": item.id,
                "bom_version_id": item.bom_version_id,
                "part_id": item.part_id,
                "part_mpn": part.mpn if part is not None else None,
                "raw_mpn": item.raw_mpn,
                "raw_supplier_sku": item.raw_supplier_sku,
                "raw_manufacturer": item.raw_manufacturer,
                "raw_name": item.raw_name,
                "raw_description": item.raw_description,
                "raw_package": item.raw_package,
            }

    def get_subassembly_upgrades(self, version_id: str) -> list[SubassemblyUpgradeView]:
        with self.db.session() as session:
            parent = self._load_version_with_parts(session, version_id)
            results: list[SubassemblyUpgradeView] = []
            cache: dict[str, BomVersion] = {parent.id: parent}
            for item in sorted(
                parent.items, key=lambda row: (row.sort_order, row.created_at, row.id)
            ):
                if item.child_bom_version_id is None:
                    continue

                def load(version_id_value: str) -> BomVersion | None:
                    if version_id_value in cache:
                        return cache[version_id_value]
                    loaded = self._load_version_with_parts(session, version_id_value)
                    cache[loaded.id] = loaded
                    return loaded

                try:
                    current_child = load(item.child_bom_version_id)
                except NotFoundError:
                    current_child = None
                if current_child is None:
                    continue
                candidates_versions = session.scalars(
                    select(BomVersion)
                    .where(
                        BomVersion.bom_id == current_child.bom_id,
                        BomVersion.state == "released",
                        BomVersion.id != current_child.id,
                        BomVersion.created_at > current_child.created_at,
                    )
                    .order_by(BomVersion.created_at.desc(), BomVersion.id.desc())
                    .limit(10)
                ).all()
                candidates: list[SubassemblyUpgradeCandidateView] = []
                for candidate in candidates_versions:
                    loaded_candidate = load(candidate.id)
                    if loaded_candidate is None:
                        continue
                    diff = self._build_version_diff(
                        session,
                        current_child,
                        loaded_candidate,
                        include_impact=False,
                    )
                    candidates.append(
                        SubassemblyUpgradeCandidateView(
                            bom_version_id=candidate.id,
                            version=candidate.version,
                            state=candidate.state,  # type: ignore[arg-type]
                            created_at=candidate.created_at,
                            released_at=candidate.released_at,
                            diff_summary=diff.summary,
                        )
                    )
                results.append(
                    SubassemblyUpgradeView(
                        bom_item_id=item.id,
                        designators=item.designators,
                        quantity=format_scaled(item.quantity, item.quantity_scale),
                        quantity_scale=item.quantity_scale,
                        unit=item.unit,
                        dnp=bool(item.dnp),
                        enabled=bool(item.enabled),
                        current_child=self._child_ref(current_child),
                        candidates=candidates,
                    )
                )
            return results

    def analyze_plan(self, payload: BomPlanRequest) -> BomPlanAnalysisView:
        with self.db.session() as session:
            roots: list[tuple[BomVersion, int]] = []
            for root in payload.roots:
                version = load_version_for_shortage(session, root.bom_version_id)
                roots.append((version, root.planned_quantity))
            return analyze_plan(session, roots, confirm_overlap=payload.confirm_overlap)

    def get_shortage(self, version_id: str, planned_quantity: int):
        with self.db.session() as session:
            version = load_version_for_shortage(session, version_id)
            return analyze_shortage(session, version, planned_quantity)

    def validate_version(self, version_id: str) -> BomVersionValidationView:
        with self.db.session() as session:
            version = self._load_version_with_parts(session, version_id)
            return self._validate_version(session, version)

    def _validate_version(self, session: Session, version: BomVersion) -> BomVersionValidationView:
        errors: list[BomValidationIssueView] = []
        warnings: list[BomValidationIssueView] = []
        if version.bom.project.status != "active":
            errors.append(
                BomValidationIssueView(
                    severity="error",
                    code="project_archived",
                    message="The project is archived and cannot release BOM versions",
                )
            )
        if version.bom.status != "active":
            errors.append(
                BomValidationIssueView(
                    severity="error",
                    code="bom_archived",
                    message="The BOM is archived and cannot release versions",
                )
            )
        if not version.items:
            errors.append(
                BomValidationIssueView(
                    severity="error",
                    code="bom_version_empty",
                    message="A BOM version needs at least one item before release",
                )
            )
        seen_tokens: set[str] = set()
        for item in sorted(version.items, key=lambda row: (row.sort_order, row.created_at, row.id)):
            try:
                validate_designators(item.designators)
            except DomainValidationError as exc:
                errors.append(
                    BomValidationIssueView(
                        severity="error",
                        code=exc.code,
                        message=str(exc),
                        bom_item_id=item.id,
                        designators=item.designators,
                    )
                )
            tokens = set(designator_tokens(item.designators))
            overlap = tokens & seen_tokens
            if overlap:
                errors.append(
                    BomValidationIssueView(
                        severity="error",
                        code="duplicate_bom_designator",
                        message="Designators are already used in this BOM version",
                        bom_item_id=item.id,
                        designators=item.designators,
                        details={"duplicate": sorted(overlap)},
                    )
                )
            seen_tokens.update(tokens)
            if item.part_id is not None and item.child_bom_version_id is not None:
                errors.append(
                    BomValidationIssueView(
                        severity="error",
                        code="bom_item_part_and_child_conflict",
                        message="A BOM item cannot reference both a part and a sub-BOM version",
                        bom_item_id=item.id,
                        designators=item.designators,
                    )
                )
                continue
            if item.child_bom_version_id is not None:
                try:
                    self._validate_child_version(session, version, item.child_bom_version_id)
                except DomainValidationError as exc:
                    errors.append(
                        BomValidationIssueView(
                            severity="error",
                            code=exc.code,
                            message=str(exc),
                            bom_item_id=item.id,
                            designators=item.designators,
                        )
                    )
                try:
                    validate_child_bom_unit(item.unit)
                except DomainValidationError as exc:
                    errors.append(
                        BomValidationIssueView(
                            severity="error",
                            code=exc.code,
                            message=str(exc),
                            bom_item_id=item.id,
                            designators=item.designators,
                        )
                    )
                continue
            if item.part_id is None:
                warnings.append(
                    BomValidationIssueView(
                        severity="warning",
                        code="unmatched_part",
                        message="No part is matched to this BOM row",
                        bom_item_id=item.id,
                        designators=item.designators,
                    )
                )
            for code in self._item_warnings(item):
                if code in {
                    "unit_incompatible",
                    "quantity_precision",
                    "designator_quantity_mismatch",
                }:
                    warnings.append(
                        BomValidationIssueView(
                            severity="warning",
                            code=code,
                            message={
                                "unit_incompatible": (
                                    "The BOM unit cannot be converted to the part base unit"
                                ),
                                "quantity_precision": (
                                    "The converted quantity cannot be represented at the "
                                    "part's fixed precision"
                                ),
                                "designator_quantity_mismatch": (
                                    "The designator count differs from the row quantity"
                                ),
                            }[code],
                            bom_item_id=item.id,
                            designators=item.designators,
                        )
                    )
        return BomVersionValidationView(
            bom_version_id=version.id,
            state=version.state,
            ok=not errors,
            checked_at=utcnow(),
            errors=errors,
            warnings=warnings,
        )

    def release_version(self, ctx: ServiceContext, version_id: str) -> BomVersionDetail:
        def operation(session: Session) -> BomVersionDetail:
            version = self._load_version_with_parts(session, version_id)
            self._require_project_active(version.bom.project)
            self._require_bom_active(version.bom)
            if version.state != "draft":
                raise ConflictError(
                    "bom_version_not_draft",
                    "Only draft BOM versions can be released",
                    details={"state": version.state},
                )
            validation = self._validate_version(session, version)
            if validation.errors:
                first = validation.errors[0]
                raise DomainValidationError(
                    first.message,
                    code=first.code,
                    details={
                        "bom_item_id": first.bom_item_id,
                        "designators": first.designators,
                        **first.details,
                    },
                )
            actor = _require_actor(ctx)
            for item in version.items:
                if item.child_bom_version_id is not None:
                    child = self._validate_child_version(
                        session, version, item.child_bom_version_id
                    )
                    assert child is not None
                    item.snapshot_json = None
                    item.child_snapshot_json = self._build_child_snapshot(session, child)
                elif item.part_id is not None:
                    item.snapshot_json = build_part_snapshot(session, item.part_id)
                    item.child_snapshot_json = None
                else:
                    item.snapshot_json = None
                    item.child_snapshot_json = None
            version.state = "released"
            version.released_by = actor
            version.released_at = utcnow()
            version.revision += 1
            record_audit(
                session,
                ctx,
                action="bom_version.release",
                target_type="bom_version",
                target_id=version.id,
                summary=f"Released BOM version {version.bom.code} {version.version}",
                details={"item_count": len(version.items)},
            )
            publish_event(
                session,
                event_type="bom.published",
                object_type="bom_version",
                object_id=version.id,
                data={
                    "project_id": version.bom.project_id,
                    "project_code": version.bom.project.code,
                    "bom_id": version.bom_id,
                    "bom_code": version.bom.code,
                    "bom_version_id": version.id,
                    "version": version.version,
                    "item_count": len(version.items),
                    "change_summary": version.note,
                    "design_revision": version.design_revision,
                    "child_bom_version_ids": sorted(
                        {
                            item.child_bom_version_id
                            for item in version.items
                            if item.child_bom_version_id is not None
                        }
                    ),
                },
                context={"project_id": version.bom.project_id},
                request_id=ctx.request_id,
                enabled=self.db.settings.webhook_enabled,
            )
            _flush(session)
            return self._version_detail(session, self._load_version(session, version.id))

        return self.db.run_write(operation)

    def archive_version(self, ctx: ServiceContext, version_id: str) -> BomVersionDetail:
        def operation(session: Session) -> BomVersionDetail:
            version = self._load_version(session, version_id)
            self._require_project_active(version.bom.project)
            self._require_bom_active(version.bom)
            if version.state == "archived":
                raise ConflictError(
                    "bom_version_already_archived", "BOM version is already archived"
                )
            version.state = "archived"
            version.archived_at = utcnow()
            version.revision += 1
            record_audit(
                session,
                ctx,
                action="bom_version.archive",
                target_type="bom_version",
                target_id=version.id,
                summary=f"Archived BOM version {version.bom.code} {version.version}",
            )
            publish_event(
                session,
                event_type="bom.version.archived",
                object_type="bom_version",
                object_id=version.id,
                data={
                    "project_id": version.bom.project_id,
                    "project_code": version.bom.project.code,
                    "bom_id": version.bom_id,
                    "bom_code": version.bom.code,
                    "bom_version_id": version.id,
                    "version": version.version,
                    "change_summary": version.note,
                },
                context={"project_id": version.bom.project_id},
                request_id=ctx.request_id,
                enabled=self.db.settings.webhook_enabled,
            )
            _flush(session)
            return self._version_detail(session, self._load_version(session, version.id))

        return self.db.run_write(operation)

    # ------------------------------------------------------------------ items
    def _version_tree_contains(
        self,
        session: Session,
        version_id: str,
        target_version_id: str,
        *,
        visited: set[str] | None = None,
        depth: int = 0,
    ) -> bool:
        if version_id == target_version_id:
            return True
        if depth >= MAX_BOM_DEPTH:
            return False
        seen = visited if visited is not None else set()
        if version_id in seen:
            return False
        seen.add(version_id)
        child_ids = session.scalars(
            select(BomItem.child_bom_version_id).where(
                BomItem.bom_version_id == version_id,
                BomItem.child_bom_version_id.is_not(None),
            )
        ).all()
        for child_id in child_ids:
            if child_id is not None and self._version_tree_contains(
                session,
                child_id,
                target_version_id,
                visited=seen,
                depth=depth + 1,
            ):
                return True
        return False

    def _validate_child_version(
        self, session: Session, parent_version: BomVersion, child_version_id: str | None
    ) -> BomVersion | None:
        if child_version_id is None:
            return None
        if child_version_id == parent_version.id:
            raise DomainValidationError(
                "A BOM version cannot reference itself as a sub-BOM",
                code="child_bom_cycle",
            )
        child = session.scalar(
            select(BomVersion)
            .options(joinedload(BomVersion.bom).joinedload(Bom.project))
            .where(BomVersion.id == child_version_id)
            .execution_options(populate_existing=True)
        )
        if child is None:
            raise DomainValidationError(
                "Child BOM version not found",
                code="child_bom_version_not_found",
            )
        if child.state not in {"released", "archived"}:
            raise DomainValidationError(
                "Sub-BOM versions must be released or archived before use",
                code="child_bom_version_not_locked",
                details={"state": child.state, "child_bom_version_id": child.id},
            )
        if self._version_tree_contains(session, child.id, parent_version.id):
            raise DomainValidationError(
                "Sub-BOM reference would create a cycle",
                code="child_bom_cycle",
                details={"child_bom_version_id": child.id},
            )
        return child

    def _build_child_snapshot(self, session: Session, child: BomVersion) -> dict[str, Any]:
        item_count = (
            session.scalar(
                select(func.count()).select_from(BomItem).where(BomItem.bom_version_id == child.id)
            )
            or 0
        )
        return BomSubassemblySnapshot(
            captured_at=utcnow(),
            child_project_id=child.bom.project.id,
            child_project_code=child.bom.project.code,
            child_project_name=child.bom.project.name,
            child_bom_id=child.bom.id,
            child_bom_code=child.bom.code,
            child_bom_name=child.bom.name,
            child_bom_version_id=child.id,
            version=child.version,
            state=child.state,
            item_count=item_count,
        ).model_dump(mode="json")

    def _validate_item_part(self, session: Session, part_id: str | None) -> Part | None:
        if part_id is None:
            return None
        part = session.scalar(
            select(Part).options(joinedload(Part.manufacturer)).where(Part.id == part_id)
        )
        if part is None:
            raise NotFoundError("Part not found", code="part_not_found")
        if part.status == "archived":
            raise DomainValidationError(
                "Archived parts cannot be linked to BOM items", code="part_archived"
            )
        return part

    def _designator_tokens_excluding(
        self, version: BomVersion, *, exclude_item_id: str | None = None
    ) -> set[str]:
        tokens: set[str] = set()
        for item in version.items:
            if item.id == exclude_item_id:
                continue
            tokens.update(designator_tokens(item.designators))
        return tokens

    def _validate_item_identification(
        self,
        *,
        part_id: str | None,
        designators: str | None,
        raw_internal_code: str | None,
        raw_mpn: str | None,
        raw_name: str | None,
        child_bom_version_id: str | None = None,
    ) -> None:
        if not any(
            (part_id, designators, raw_internal_code, raw_mpn, raw_name, child_bom_version_id)
        ):
            raise DomainValidationError(
                "A BOM item needs a matched part, a sub-BOM version, or at least one raw "
                "identifying field",
                code="bom_item_identification_required",
            )

    def _next_sort_order(self, version: BomVersion) -> int:
        return max((item.sort_order for item in version.items), default=-1) + 1

    def _validate_designator_set(self, items: list[BomItem]) -> None:
        seen: set[str] = set()
        for item in items:
            validate_designators(item.designators)
            tokens = set(designator_tokens(item.designators))
            overlap = tokens & seen
            if overlap:
                raise DomainValidationError(
                    "Designators are already used in this BOM version",
                    code="duplicate_bom_designator",
                    details={"duplicate": sorted(overlap)},
                )
            seen.update(tokens)

    def _validate_item_final_state(self, item: BomItem) -> None:
        if item.part_id is not None and item.child_bom_version_id is not None:
            raise DomainValidationError(
                "A BOM item cannot reference both a part and a sub-BOM version",
                code="bom_item_part_and_child_conflict",
            )
        if item.child_bom_version_id is not None:
            validate_child_bom_unit(item.unit)
        self._validate_item_identification(
            part_id=item.part_id,
            designators=item.designators,
            raw_internal_code=item.raw_internal_code,
            raw_mpn=item.raw_mpn,
            raw_name=item.raw_name,
            child_bom_version_id=item.child_bom_version_id,
        )

    def _create_item_object(
        self,
        session: Session,
        version: BomVersion,
        payload: BomItemCreate,
        *,
        sort_order: int,
    ) -> BomItem:
        part = self._validate_item_part(session, payload.part_id)
        child = self._validate_child_version(session, version, payload.child_bom_version_id)
        if part is not None and child is not None:
            raise DomainValidationError(
                "A BOM item cannot reference both a part and a sub-BOM version",
                code="bom_item_part_and_child_conflict",
            )
        quantity, scale = parse_bom_quantity(payload.quantity, payload.quantity_scale)
        unit = clean_unit(payload.unit)
        if child is not None:
            unit = unit or "pcs"
            validate_child_bom_unit(unit)
        elif unit is None:
            unit = part.base_unit if part is not None else "pcs"
        designators = normalize_designators(payload.designators)
        raw_internal_code = _clean_text(payload.raw_internal_code, "raw_internal_code", 64)
        raw_manufacturer = _clean_text(payload.raw_manufacturer, "raw_manufacturer", 160)
        raw_mpn = _clean_text(payload.raw_mpn, "raw_mpn", 200)
        raw_name = _clean_text(payload.raw_name, "raw_name", 500)
        raw_package = _clean_text(payload.raw_package, "raw_package", 200)
        raw_description = _clean_text(payload.raw_description, "raw_description", 1000)
        raw_supplier = _clean_text(payload.raw_supplier, "raw_supplier", 160)
        raw_supplier_sku = _clean_text(payload.raw_supplier_sku, "raw_supplier_sku", 200)
        note = _clean_text(payload.note, "note", 2000)
        source = _clean_text(payload.source, "source", 64)
        item = BomItem(
            bom_version_id=version.id,
            part_id=part.id if part else None,
            designators=designators,
            quantity=quantity,
            quantity_scale=scale,
            unit=unit,
            raw_internal_code=raw_internal_code,
            raw_manufacturer=raw_manufacturer,
            raw_mpn=raw_mpn,
            raw_name=raw_name,
            raw_package=raw_package,
            raw_description=raw_description,
            raw_supplier=raw_supplier,
            raw_supplier_sku=raw_supplier_sku,
            note=note,
            source=source,
            line_no=payload.line_no,
            sort_order=sort_order,
            dnp=bool(payload.dnp),
            enabled=bool(payload.enabled),
            origin_item_id=None,
            child_bom_version_id=child.id if child is not None else None,
            snapshot_json=None,
            child_snapshot_json=None,
        )
        self._validate_item_final_state(item)
        return item

    def _apply_item_update(
        self,
        session: Session,
        version: BomVersion,
        item: BomItem,
        payload: BomItemUpdate,
    ) -> list[str]:
        fields = payload.model_fields_set
        changed: list[str] = []

        if "part_id" in fields:
            part = self._validate_item_part(session, payload.part_id)
            if item.part_id != (part.id if part else None):
                item.part_id = part.id if part else None
                item.part = part
                changed.append("part_id")
        if "child_bom_version_id" in fields:
            child_id = payload.child_bom_version_id
            if item.child_bom_version_id != child_id:
                if child_id is not None:
                    self._validate_child_version(session, version, child_id)
                item.child_bom_version_id = child_id
                changed.append("child_bom_version_id")
        if "dnp" in fields:
            if payload.dnp is None:
                raise DomainValidationError("dnp must not be null", code="invalid_dnp")
            if bool(item.dnp) != bool(payload.dnp):
                item.dnp = bool(payload.dnp)
                changed.append("dnp")
        if "enabled" in fields:
            if payload.enabled is None:
                raise DomainValidationError("enabled must not be null", code="invalid_enabled")
            if bool(item.enabled) != bool(payload.enabled):
                item.enabled = bool(payload.enabled)
                changed.append("enabled")
        if "designators" in fields:
            designators = normalize_designators(payload.designators)
            if item.designators != designators:
                item.designators = designators
                changed.append("designators")
        if "quantity" in fields or "quantity_scale" in fields:
            if "quantity" in fields and payload.quantity is None:
                raise DomainValidationError("quantity must not be null", code="invalid_quantity")
            if "quantity_scale" in fields and payload.quantity_scale is None:
                raise DomainValidationError(
                    "quantity_scale must not be null", code="invalid_quantity"
                )
            if "quantity" in fields:
                assert payload.quantity is not None
                quantity, scale = parse_bom_quantity(
                    payload.quantity,
                    payload.quantity_scale if "quantity_scale" in fields else None,
                )
            else:
                assert payload.quantity_scale is not None
                quantity, scale = parse_bom_quantity(
                    format_scaled(item.quantity, item.quantity_scale),
                    payload.quantity_scale,
                )
            if item.quantity != quantity or item.quantity_scale != scale:
                item.quantity = quantity
                item.quantity_scale = scale
                changed.append("quantity")
        if "unit" in fields:
            if payload.unit is None:
                raise DomainValidationError("unit must not be null")
            unit = clean_unit(payload.unit)
            assert unit is not None
            if item.unit != unit:
                item.unit = unit
                changed.append("unit")
        for field_name, field_value, max_length in (
            ("raw_internal_code", payload.raw_internal_code, 64),
            ("raw_manufacturer", payload.raw_manufacturer, 160),
            ("raw_mpn", payload.raw_mpn, 200),
            ("raw_name", payload.raw_name, 500),
            ("raw_package", payload.raw_package, 200),
            ("raw_description", payload.raw_description, 1000),
            ("raw_supplier", payload.raw_supplier, 160),
            ("raw_supplier_sku", payload.raw_supplier_sku, 200),
            ("note", payload.note, 2000),
            ("source", payload.source, 64),
        ):
            if field_name in fields:
                cleaned = _clean_text(field_value, field_name, max_length)
                if getattr(item, field_name) != cleaned:
                    setattr(item, field_name, cleaned)
                    changed.append(field_name)
        if "line_no" in fields and item.line_no != payload.line_no:
            item.line_no = payload.line_no
            changed.append("line_no")
        if "sort_order" in fields:
            if payload.sort_order is None:
                raise DomainValidationError("sort_order must not be null")
            if item.sort_order != payload.sort_order:
                item.sort_order = payload.sort_order
                changed.append("sort_order")
        self._validate_item_final_state(item)
        if changed:
            item.snapshot_json = None
            item.child_snapshot_json = None
        return changed

    def create_item(
        self, ctx: ServiceContext, version_id: str, payload: BomItemCreate
    ) -> BomItemView:
        def operation(session: Session) -> BomItemView:
            version = self._load_version(session, version_id)
            self._require_version_editable(version)
            if (
                payload.expected_revision is not None
                and payload.expected_revision != version.revision
            ):
                raise ConflictError(
                    "bom_version_conflict",
                    "The BOM version was changed by another request",
                    details={"current_revision": version.revision},
                )
            sort_order = (
                payload.sort_order
                if payload.sort_order is not None
                else self._next_sort_order(version)
            )
            item = self._create_item_object(session, version, payload, sort_order=sort_order)
            self._validate_designator_set([*version.items, item])
            session.add(item)
            _flush(session)
            item.origin_item_id = item.id
            version.revision += 1
            record_audit(
                session,
                ctx,
                action="bom_item.create",
                target_type="bom_item",
                target_id=item.id,
                summary=f"Created BOM item in {version.bom.code} {version.version}",
                details={
                    "bom_version_id": version.id,
                    "part_id": item.part_id,
                    "designators": item.designators,
                    "dnp": item.dnp,
                    "enabled": item.enabled,
                    "child_bom_version_id": item.child_bom_version_id,
                },
            )
            _flush(session)
            session.refresh(item)
            # Reload through the version so all item relationships are consistent.
            reloaded = self._load_version(session, version.id)
            target = next(row for row in reloaded.items if row.id == item.id)
            return self._item_view(
                session,
                target,
                child_refs=self._child_version_refs(session, reloaded.items),
            )

        return self.db.run_write(operation)

    def update_item(
        self,
        ctx: ServiceContext,
        version_id: str,
        item_id: str,
        payload: BomItemUpdate,
    ) -> BomItemView:
        def operation(session: Session) -> BomItemView:
            version = self._load_version(session, version_id)
            self._require_version_editable(version)
            if (
                payload.expected_revision is not None
                and payload.expected_revision != version.revision
            ):
                raise ConflictError(
                    "bom_version_conflict",
                    "The BOM version was changed by another request",
                    details={"current_revision": version.revision},
                )
            item = next((row for row in version.items if row.id == item_id), None)
            if item is None:
                raise NotFoundError("BOM item not found", code="bom_item_not_found")
            changed = self._apply_item_update(session, version, item, payload)
            if changed:
                version.revision += 1
                self._validate_designator_set(version.items)
                record_audit(
                    session,
                    ctx,
                    action="bom_item.update",
                    target_type="bom_item",
                    target_id=item.id,
                    summary=f"Updated BOM item in {version.bom.code} {version.version}",
                    details={"bom_version_id": version.id, "fields": sorted(changed)},
                )
                _flush(session)
            reloaded = self._load_version(session, version.id)
            target = next(row for row in reloaded.items if row.id == item.id)
            return self._item_view(
                session,
                target,
                child_refs=self._child_version_refs(session, reloaded.items),
            )

        return self.db.run_write(operation)

    def batch_update_items(
        self, ctx: ServiceContext, version_id: str, payload: BomItemBatchRequest
    ) -> BomItemBatchResult:
        if payload.operation_count() == 0:
            raise DomainValidationError(
                "A BOM batch edit needs at least one create, update, or delete operation",
                code="bom_batch_empty",
            )

        def operation(session: Session) -> BomItemBatchResult:
            version = self._load_version(session, version_id)
            self._require_version_editable(version)
            if (
                payload.expected_revision is not None
                and payload.expected_revision != version.revision
            ):
                raise ConflictError(
                    "bom_version_conflict",
                    "The BOM version was changed by another request",
                    details={"current_revision": version.revision},
                )
            items_by_id = {item.id: item for item in version.items}
            delete_ids = list(payload.deletes)
            if len(set(delete_ids)) != len(delete_ids):
                raise DomainValidationError(
                    "Duplicate BOM item id in batch delete", code="bom_batch_duplicate_item"
                )
            update_ids = [update.item_id for update in payload.updates]
            if len(set(update_ids)) != len(update_ids):
                raise DomainValidationError(
                    "Duplicate BOM item id in batch update", code="bom_batch_duplicate_item"
                )
            if set(delete_ids) & set(update_ids):
                raise DomainValidationError(
                    "A BOM item cannot be updated and deleted in the same batch",
                    code="bom_batch_conflict",
                )
            for item_id in [*delete_ids, *update_ids]:
                if item_id not in items_by_id:
                    raise NotFoundError(
                        "BOM item not found",
                        code="bom_item_not_found",
                        details={"item_id": item_id},
                    )

            changed_any = False
            for update in payload.updates:
                item = items_by_id[update.item_id]
                if self._apply_item_update(session, version, item, update):
                    changed_any = True

            next_sort_order = self._next_sort_order(version)
            created_items: list[BomItem] = []
            for create in payload.creates:
                sort_order = create.sort_order if create.sort_order is not None else next_sort_order
                item = self._create_item_object(session, version, create, sort_order=sort_order)
                session.add(item)
                created_items.append(item)
                if create.sort_order is None:
                    next_sort_order += 1

            delete_set = set(delete_ids)
            for item_id in delete_ids:
                session.delete(items_by_id[item_id])
            final_items = [
                item for item in version.items if item.id not in delete_set
            ] + created_items
            self._validate_designator_set(final_items)
            if created_items:
                _flush(session)
                for created_item in created_items:
                    created_item.origin_item_id = created_item.id
            if created_items or delete_ids or changed_any:
                version.revision += 1
            record_audit(
                session,
                ctx,
                action="bom_items.bulk_update",
                target_type="bom_version",
                target_id=version.id,
                summary=f"Batch edited BOM {version.bom.code} {version.version}",
                details={
                    "bom_version_id": version.id,
                    "created": len(created_items),
                    "updated": len(payload.updates),
                    "deleted": len(delete_ids),
                    "updated_item_ids": update_ids,
                    "deleted_item_ids": delete_ids,
                },
            )
            publish_event(
                session,
                event_type="bom.items.changed",
                object_type="bom_version",
                object_id=version.id,
                data={
                    "project_id": version.bom.project_id,
                    "project_code": version.bom.project.code,
                    "bom_id": version.bom_id,
                    "bom_code": version.bom.code,
                    "bom_version_id": version.id,
                    "version": version.version,
                    "created": len(created_items),
                    "updated": len(payload.updates),
                    "deleted": len(delete_ids),
                },
                context={"project_id": version.bom.project_id},
                request_id=ctx.request_id,
                enabled=self.db.settings.webhook_enabled,
            )
            _flush(session)
            detail = self._version_detail(session, self._load_version(session, version.id))
            return BomItemBatchResult(
                created=len(created_items),
                updated=len(payload.updates),
                deleted=len(delete_ids),
                version=detail,
            )

        return self.db.run_write(operation)

    def delete_item(self, ctx: ServiceContext, version_id: str, item_id: str) -> None:
        def operation(session: Session) -> None:
            version = self._load_version(session, version_id)
            self._require_version_editable(version)
            item = next((row for row in version.items if row.id == item_id), None)
            if item is None:
                raise NotFoundError("BOM item not found", code="bom_item_not_found")
            session.delete(item)
            version.revision += 1
            record_audit(
                session,
                ctx,
                action="bom_item.delete",
                target_type="bom_item",
                target_id=item.id,
                summary=f"Deleted BOM item from {version.bom.code} {version.version}",
                details={"bom_version_id": version.id},
            )
            _flush(session)

        self.db.run_write(operation)
