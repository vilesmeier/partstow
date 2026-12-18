from __future__ import annotations

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, joinedload, selectinload

from app.core.codes import normalize_code
from app.core.context import ServiceContext
from app.core.db import Database
from app.core.errors import ConflictError, DomainValidationError, NotFoundError
from app.core.pagination import PageParams, resolve_sort
from app.core.schemas import Page, make_page
from app.core.types import utcnow
from app.core.units import format_scaled
from app.models import Bom, BomItem, BomVersion, Part, Project, User
from app.modules.audit.service import record_audit
from app.modules.material.service import (
    _clean_required_text,
    _clean_text,
    _clean_url,
    _escape_like,
    _flush,
)
from app.modules.project.matching import (
    candidates_for_unmatched_item,
    clean_unit,
    designator_tokens,
    normalize_designators,
    parse_bom_quantity,
    validate_designators,
)
from app.modules.project.schemas import (
    BomCreate,
    BomItemCreate,
    BomItemSnapshot,
    BomItemUpdate,
    BomItemView,
    BomUpdate,
    BomVersionCreate,
    BomVersionDetail,
    BomVersionSummary,
    BomView,
    PartReferenceView,
    ProjectCreate,
    ProjectDetail,
    ProjectOwnerOptionView,
    ProjectUpdate,
    ProjectView,
)
from app.modules.project.shortage import analyze_shortage, load_version_for_shortage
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

    def _require_version_editable(self, version: BomVersion) -> None:
        project = version.bom.project
        self._require_project_active(project)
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

    def _version_summary(
        self,
        version: BomVersion,
        *,
        item_count: int,
        usernames: dict[str, str],
    ) -> BomVersionSummary:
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
        usernames = self._usernames(
            session,
            {
                user_id
                for version in versions
                for user_id in (version.created_by, version.released_by)
                if user_id
            },
        )
        summaries = [
            self._version_summary(
                version,
                item_count=counts.get(version.id, 0),
                usernames=usernames,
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
            version_count=len(summaries),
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

    def _item_view(self, session: Session, item: BomItem) -> BomItemView:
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
                )
            ]
        )
        snapshot = (
            BomItemSnapshot.model_validate(item.snapshot_json)
            if item.snapshot_json is not None
            else None
        )
        return BomItemView(
            id=item.id,
            bom_version_id=item.bom_version_id,
            sort_order=item.sort_order,
            designators=item.designators,
            quantity=format_scaled(item.quantity, item.quantity_scale),
            quantity_scale=item.quantity_scale,
            unit=item.unit,
            raw_internal_code=item.raw_internal_code,
            raw_manufacturer=item.raw_manufacturer,
            raw_mpn=item.raw_mpn,
            raw_name=item.raw_name,
            raw_package=item.raw_package,
            part=_part_reference(part) if part is not None else None,
            candidates=candidates,
            snapshot=snapshot,
            created_at=item.created_at,
            updated_at=item.updated_at,
        )

    def _version_detail(self, session: Session, version: BomVersion) -> BomVersionDetail:
        bom = version.bom
        project = bom.project
        usernames = self._usernames(
            session,
            {user_id for user_id in (version.created_by, version.released_by) if user_id},
        )
        items = [
            self._item_view(session, item)
            for item in sorted(
                version.items,
                key=lambda row: (row.sort_order, row.created_at, row.id),
            )
        ]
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
            if session.scalar(select(Bom.id).where(Bom.project_id == project.id, Bom.code == code)):
                raise ConflictError("bom_code_exists", "BOM code already exists in this project")
            bom = Bom(project_id=project.id, code=code, name=name)
            session.add(bom)
            _flush(session)
            record_audit(
                session,
                ctx,
                action="bom.create",
                target_type="bom",
                target_id=bom.id,
                summary=f"Created BOM {bom.code}",
                details={"project_id": project.id},
            )
            _flush(session)
            loaded = self._load_bom(session, bom.id)
            return self._bom_view(session, loaded, project=loaded.project)

        return self.db.run_write(operation)

    def update_bom(self, ctx: ServiceContext, bom_id: str, payload: BomUpdate) -> BomView:
        def operation(session: Session) -> BomView:
            bom = self._load_bom(session, bom_id)
            self._require_project_active(bom.project)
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

    # ------------------------------------------------------------------ versions
    def create_version(
        self, ctx: ServiceContext, bom_id: str, payload: BomVersionCreate
    ) -> BomVersionDetail:
        def operation(session: Session) -> BomVersionDetail:
            bom = self._load_bom(session, bom_id)
            self._require_project_active(bom.project)
            version_label = _clean_required_text(payload.version, "version", 32)
            if session.scalar(
                select(BomVersion.id).where(
                    BomVersion.bom_id == bom.id, BomVersion.version == version_label
                )
            ):
                raise ConflictError("bom_version_exists", "BOM version already exists")
            actor = _require_actor(ctx)
            version = BomVersion(
                bom_id=bom.id,
                version=version_label,
                state="draft",
                created_by=actor,
            )
            session.add(version)
            _flush(session)
            if payload.copy_from_version_id:
                source = self._load_version(session, payload.copy_from_version_id)
                if source.bom_id != bom.id:
                    raise DomainValidationError(
                        "copy_from_version_id must belong to the same BOM",
                        code="bom_version_mismatch",
                    )
                for source_item in source.items:
                    session.add(
                        BomItem(
                            bom_version_id=version.id,
                            part_id=source_item.part_id,
                            designators=source_item.designators,
                            quantity=source_item.quantity,
                            quantity_scale=source_item.quantity_scale,
                            unit=source_item.unit,
                            raw_internal_code=source_item.raw_internal_code,
                            raw_manufacturer=source_item.raw_manufacturer,
                            raw_mpn=source_item.raw_mpn,
                            raw_name=source_item.raw_name,
                            raw_package=source_item.raw_package,
                            sort_order=source_item.sort_order,
                            snapshot_json=None,
                        )
                    )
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
                },
            )
            _flush(session)
            return self._version_detail(session, self._load_version(session, version.id))

        return self.db.run_write(operation)

    def get_version(self, version_id: str) -> BomVersionDetail:
        with self.db.session() as session:
            return self._version_detail(session, self._load_version_with_parts(session, version_id))

    def get_shortage(self, version_id: str, planned_quantity: int):
        with self.db.session() as session:
            version = load_version_for_shortage(session, version_id)
            return analyze_shortage(session, version, planned_quantity)

    def release_version(self, ctx: ServiceContext, version_id: str) -> BomVersionDetail:
        def operation(session: Session) -> BomVersionDetail:
            version = self._load_version_with_parts(session, version_id)
            self._require_project_active(version.bom.project)
            if version.state != "draft":
                raise ConflictError(
                    "bom_version_not_draft",
                    "Only draft BOM versions can be released",
                    details={"state": version.state},
                )
            if not version.items:
                raise DomainValidationError(
                    "A BOM version needs at least one item before release",
                    code="bom_version_empty",
                )
            actor = _require_actor(ctx)
            seen_tokens: set[str] = set()
            for item in version.items:
                tokens = set(designator_tokens(item.designators))
                if tokens & seen_tokens:
                    raise DomainValidationError(
                        "BOM version contains duplicate designators",
                        code="duplicate_bom_designator",
                    )
                seen_tokens.update(tokens)
                if item.part_id is not None:
                    item.snapshot_json = build_part_snapshot(session, item.part_id)
                else:
                    item.snapshot_json = None
            version.state = "released"
            version.released_by = actor
            version.released_at = utcnow()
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
            if version.state == "archived":
                raise ConflictError(
                    "bom_version_already_archived", "BOM version is already archived"
                )
            version.state = "archived"
            version.archived_at = utcnow()
            record_audit(
                session,
                ctx,
                action="bom_version.archive",
                target_type="bom_version",
                target_id=version.id,
                summary=f"Archived BOM version {version.bom.code} {version.version}",
            )
            _flush(session)
            return self._version_detail(session, self._load_version(session, version.id))

        return self.db.run_write(operation)

    # ------------------------------------------------------------------ items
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
    ) -> None:
        if not any((part_id, designators, raw_internal_code, raw_mpn, raw_name)):
            raise DomainValidationError(
                "A BOM item needs a matched part or at least one raw identifying field",
                code="bom_item_identification_required",
            )

    def _next_sort_order(self, version: BomVersion) -> int:
        return max((item.sort_order for item in version.items), default=-1) + 1

    def create_item(
        self, ctx: ServiceContext, version_id: str, payload: BomItemCreate
    ) -> BomItemView:
        def operation(session: Session) -> BomItemView:
            version = self._load_version(session, version_id)
            self._require_version_editable(version)
            part = self._validate_item_part(session, payload.part_id)
            quantity, scale = parse_bom_quantity(payload.quantity, payload.quantity_scale)
            unit = clean_unit(payload.unit)
            if unit is None:
                unit = part.base_unit if part is not None else "pcs"
            designators = normalize_designators(payload.designators)
            raw_internal_code = _clean_text(payload.raw_internal_code, "raw_internal_code", 64)
            raw_manufacturer = _clean_text(payload.raw_manufacturer, "raw_manufacturer", 160)
            raw_mpn = _clean_text(payload.raw_mpn, "raw_mpn", 200)
            raw_name = _clean_text(payload.raw_name, "raw_name", 500)
            raw_package = _clean_text(payload.raw_package, "raw_package", 200)
            self._validate_item_identification(
                part_id=part.id if part else None,
                designators=designators,
                raw_internal_code=raw_internal_code,
                raw_mpn=raw_mpn,
                raw_name=raw_name,
            )
            validate_designators(
                designators,
                exclude_tokens=self._designator_tokens_excluding(version),
            )
            sort_order = (
                payload.sort_order
                if payload.sort_order is not None
                else self._next_sort_order(version)
            )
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
                sort_order=sort_order,
                snapshot_json=None,
            )
            session.add(item)
            _flush(session)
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
                },
            )
            _flush(session)
            session.refresh(item)
            # Reload through the version so all item relationships are consistent.
            reloaded = self._load_version(session, version.id)
            target = next(row for row in reloaded.items if row.id == item.id)
            return self._item_view(session, target)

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
            item = next((row for row in version.items if row.id == item_id), None)
            if item is None:
                raise NotFoundError("BOM item not found", code="bom_item_not_found")
            fields = payload.model_fields_set
            changed: list[str] = []

            if "part_id" in fields:
                part = self._validate_item_part(session, payload.part_id)
                if item.part_id != (part.id if part else None):
                    item.part_id = part.id if part else None
                    item.part = part
                    changed.append("part_id")
            if "designators" in fields:
                designators = normalize_designators(payload.designators)
                validate_designators(
                    designators,
                    exclude_tokens=self._designator_tokens_excluding(
                        version, exclude_item_id=item.id
                    ),
                )
                if item.designators != designators:
                    item.designators = designators
                    changed.append("designators")
            if "quantity" in fields or "quantity_scale" in fields:
                if "quantity" in fields and payload.quantity is None:
                    raise DomainValidationError(
                        "quantity must not be null", code="invalid_quantity"
                    )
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
            ):
                if field_name in fields:
                    cleaned = _clean_text(field_value, field_name, max_length)
                    if getattr(item, field_name) != cleaned:
                        setattr(item, field_name, cleaned)
                        changed.append(field_name)
            if "sort_order" in fields:
                if payload.sort_order is None:
                    raise DomainValidationError("sort_order must not be null")
                if item.sort_order != payload.sort_order:
                    item.sort_order = payload.sort_order
                    changed.append("sort_order")
            self._validate_item_identification(
                part_id=item.part_id,
                designators=item.designators,
                raw_internal_code=item.raw_internal_code,
                raw_mpn=item.raw_mpn,
                raw_name=item.raw_name,
            )
            if changed:
                item.snapshot_json = None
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
            return self._item_view(session, target)

        return self.db.run_write(operation)

    def delete_item(self, ctx: ServiceContext, version_id: str, item_id: str) -> None:
        def operation(session: Session) -> None:
            version = self._load_version(session, version_id)
            self._require_version_editable(version)
            item = next((row for row in version.items if row.id == item_id), None)
            if item is None:
                raise NotFoundError("BOM item not found", code="bom_item_not_found")
            session.delete(item)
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
