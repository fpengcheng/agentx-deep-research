"""Workspace lifecycle orchestration."""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from open_deep_research_app.core.errors import AppError
from open_deep_research_app.core.request_context import request_log_extra
from open_deep_research_app.db.app_db import get_connection
from open_deep_research_app.workspace.application.access_guard import (
    WorkspaceAccessGuard,
)
from open_deep_research_app.workspace.application.context import WorkspaceContext
from open_deep_research_app.workspace.domain.enums import (
    WorkspaceStatus,
    WorkspaceVisibility,
)
from open_deep_research_app.workspace.domain.errors import (
    EVIDENCE_STORE_INIT_FAILED,
    INVALID_STATE_TRANSITION,
    STORAGE_OPERATION_FAILED,
    WORKSPACE_INIT_FAILED,
    WORKSPACE_PROTECTED,
    WORKSPACE_SLUG_CONFLICT,
)
from open_deep_research_app.workspace.domain.schemas import WorkspaceHealthResponse
from open_deep_research_app.workspace.domain.settings import WorkspaceSettingsPayload
from open_deep_research_app.workspace.domain.transitions import (
    ensure_workspace_transition,
)
from open_deep_research_app.workspace.infrastructure.evidence_store_factory import (
    WorkspaceEvidenceStoreFactory,
)
from open_deep_research_app.workspace.infrastructure.ids import uuid7_str
from open_deep_research_app.workspace.infrastructure.path_resolver import (
    WorkspacePathResolver,
)
from open_deep_research_app.workspace.infrastructure.repositories import (
    WorkspaceRepository,
    WorkspaceSettingsVersionRepository,
)
from open_deep_research_app.workspace.infrastructure.slugs import slugify
from open_deep_research_app.workspace.infrastructure.storage import LocalStorageAdapter


def utc_now_iso() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace(
        "+00:00", "Z"
    )


logger = logging.getLogger(__name__)


class WorkspaceLifecycleService:
    def __init__(
        self,
        *,
        db_path: Path | None,
        workspace_repo: WorkspaceRepository,
        settings_repo: WorkspaceSettingsVersionRepository,
        storage: LocalStorageAdapter,
        path_resolver: WorkspacePathResolver,
        evidence_factory: WorkspaceEvidenceStoreFactory,
        access_guard: WorkspaceAccessGuard,
    ) -> None:
        self.db_path = db_path
        self.workspace_repo = workspace_repo
        self.settings_repo = settings_repo
        self.storage = storage
        self.path_resolver = path_resolver
        self.evidence_factory = evidence_factory
        self.access_guard = access_guard

    def create_workspace(
        self,
        *,
        title: str,
        description: str | None,
        slug: str | None,
        settings: WorkspaceSettingsPayload,
    ) -> dict[str, Any]:
        base_slug = slugify(slug or title)
        if slug and self.workspace_repo.get_by_slug(base_slug) is not None:
            raise AppError(
                code=WORKSPACE_SLUG_CONFLICT,
                message="Workspace slug is already in use.",
                status_code=409,
            )
        final_slug = self._ensure_unique_slug(base_slug)
        workspace_id = uuid7_str()
        settings_version_id = uuid7_str()
        timestamp = utc_now_iso()
        manifest_key = self.path_resolver.workspace_manifest_key(workspace_id)
        manifest_payload = {
            "workspace_id": workspace_id,
            "workspace_format_version": 1,
            "evidence_schema_version": 1,
            "created_at": timestamp,
            "status": "ready",
        }

        try:
            self.evidence_factory.initialize(workspace_id)
            evidence_health = self.evidence_factory.health_check(workspace_id)
            if not (
                evidence_health.exists
                and evidence_health.readable
                and evidence_health.writable
            ):
                raise AppError(
                    code=EVIDENCE_STORE_INIT_FAILED,
                    message="Workspace evidence store is unhealthy after initialization.",
                    status_code=500,
                )
            self.storage.write_text(
                manifest_key,
                json.dumps(manifest_payload, ensure_ascii=False, indent=2),
            )
        except AppError:
            self._cleanup_workspace_storage(workspace_id)
            raise
        except Exception as exc:
            self._cleanup_workspace_storage(workspace_id)
            raise AppError(
                code=WORKSPACE_INIT_FAILED,
                message="Workspace initialization failed before database commit.",
                status_code=500,
                details={"reason": str(exc)},
            ) from exc

        try:
            with get_connection(self.db_path) as conn:
                workspace = self.workspace_repo.create(
                    workspace_id=workspace_id,
                    slug=final_slug,
                    title=title,
                    description=description,
                    status=WorkspaceStatus.ACTIVE.value,
                    active_settings_version_id=settings_version_id,
                    visibility=WorkspaceVisibility.PRIVATE.value,
                    protected_at=None,
                    archived_at=None,
                    deleted_at=None,
                    created_at=timestamp,
                    updated_at=timestamp,
                    conn=conn,
                )
                self.settings_repo.create(
                    settings_version_id=settings_version_id,
                    workspace_id=workspace_id,
                    version=1,
                    settings=settings,
                    created_at=timestamp,
                    activated_at=timestamp,
                    conn=conn,
                )
                conn.commit()
                logger.info(
                    "workspace_created",
                    extra=request_log_extra(
                        workspace_id=workspace_id,
                        operation="create_workspace",
                        slug=final_slug,
                    ),
                )
                return workspace
        except Exception as exc:
            self._cleanup_workspace_storage(workspace_id)
            raise AppError(
                code=WORKSPACE_INIT_FAILED,
                message="Workspace creation failed during database commit.",
                status_code=500,
                details={"reason": str(exc)},
            ) from exc

    def update_workspace(
        self,
        workspace_id: str,
        *,
        title: str | None,
        description: str | None,
    ) -> dict[str, Any]:
        workspace = self.access_guard.require_mutable_workspace(workspace_id)
        updates = {"updated_at": utc_now_iso()}
        if title is not None:
            updates["title"] = title
        if description is not None:
            updates["description"] = description
        return self.workspace_repo.update_fields(workspace["workspace_id"], fields=updates)

    def archive_workspace(self, workspace_id: str) -> dict[str, Any]:
        workspace = self.access_guard.require_mutable_workspace(workspace_id)
        if workspace["status"] == WorkspaceStatus.ARCHIVED.value:
            return workspace
        ensure_workspace_transition(
            workspace["status"], WorkspaceStatus.ARCHIVED.value
        )
        logger.info(
            "workspace_archived",
            extra=request_log_extra(
                workspace_id=workspace["workspace_id"], operation="archive"
            ),
        )
        return self.workspace_repo.update_fields(
            workspace["workspace_id"],
            fields={
                "status": WorkspaceStatus.ARCHIVED.value,
                "archived_at": utc_now_iso(),
                "updated_at": utc_now_iso(),
            },
        )

    def restore_workspace(self, workspace_id: str) -> dict[str, Any]:
        workspace = self.access_guard.require_workspace(workspace_id)
        if workspace["status"] == WorkspaceStatus.DELETED.value:
            raise AppError(
                code=INVALID_STATE_TRANSITION,
                message="Deleted workspaces cannot be restored.",
                status_code=409,
            )
        ensure_workspace_transition(workspace["status"], WorkspaceStatus.ACTIVE.value)
        logger.info(
            "workspace_restored",
            extra=request_log_extra(
                workspace_id=workspace["workspace_id"], operation="restore"
            ),
        )
        return self.workspace_repo.update_fields(
            workspace["workspace_id"],
            fields={
                "status": WorkspaceStatus.ACTIVE.value,
                "archived_at": None,
                "updated_at": utc_now_iso(),
            },
        )

    def protect_workspace(self, workspace_id: str) -> dict[str, Any]:
        workspace = self.access_guard.require_workspace(workspace_id)
        if workspace["protected_at"]:
            return workspace
        logger.info(
            "workspace_protected",
            extra=request_log_extra(
                workspace_id=workspace["workspace_id"], operation="protect"
            ),
        )
        return self.workspace_repo.update_fields(
            workspace["workspace_id"],
            fields={"protected_at": utc_now_iso(), "updated_at": utc_now_iso()},
        )

    def unprotect_workspace(self, workspace_id: str) -> dict[str, Any]:
        workspace = self.access_guard.require_workspace(workspace_id)
        if not workspace["protected_at"]:
            return workspace
        logger.info(
            "workspace_unprotected",
            extra=request_log_extra(
                workspace_id=workspace["workspace_id"], operation="unprotect"
            ),
        )
        return self.workspace_repo.update_fields(
            workspace["workspace_id"],
            fields={"protected_at": None, "updated_at": utc_now_iso()},
        )

    def delete_workspace(self, workspace_id: str) -> dict[str, Any]:
        workspace = self.access_guard.require_existing_workspace(
            workspace_id,
            allow_deleting=True,
        )
        if workspace["protected_at"]:
            raise AppError(
                code=WORKSPACE_PROTECTED,
                message="Protected workspaces cannot be deleted.",
                status_code=409,
            )
        current_status = workspace["status"]
        if current_status == WorkspaceStatus.DELETED.value:
            raise AppError(
                code=INVALID_STATE_TRANSITION,
                message="Deleted workspaces cannot be deleted again.",
                status_code=409,
            )
        if current_status != WorkspaceStatus.DELETING.value:
            ensure_workspace_transition(
                current_status, WorkspaceStatus.DELETING.value
            )
            self.workspace_repo.update_fields(
                workspace["workspace_id"],
                fields={
                    "status": WorkspaceStatus.DELETING.value,
                    "updated_at": utc_now_iso(),
                },
            )
        try:
            self.evidence_factory.delete(workspace["workspace_id"])
        except Exception as exc:
            logger.exception(
                "workspace_delete_storage_failed",
                extra=request_log_extra(
                    workspace_id=workspace["workspace_id"],
                    operation="delete_workspace",
                ),
            )
            raise AppError(
                code=STORAGE_OPERATION_FAILED,
                message="Workspace deletion could not clean up storage.",
                status_code=500,
                details={"reason": str(exc)},
            ) from exc
        logger.info(
            "workspace_deleted",
            extra=request_log_extra(
                workspace_id=workspace["workspace_id"], operation="delete"
            ),
        )
        return self.workspace_repo.update_fields(
            workspace["workspace_id"],
            fields={
                "status": WorkspaceStatus.DELETED.value,
                "deleted_at": utc_now_iso(),
                "updated_at": utc_now_iso(),
            },
        )

    def health_check_workspace(self, workspace_id: str) -> WorkspaceHealthResponse:
        workspace = self.access_guard.require_workspace(workspace_id)
        active_settings = self.settings_repo.get_active_for_workspace(
            workspace["workspace_id"]
        )
        manifest_key = self.path_resolver.workspace_manifest_key(
            workspace["workspace_id"]
        )
        root_key = self.path_resolver.workspace_root_key(workspace["workspace_id"])
        manifest_ok = False
        issues: list[str] = []
        if self.storage.exists(manifest_key):
            try:
                manifest = json.loads(self.storage.read_text(manifest_key))
                manifest_ok = (
                    str(manifest.get("workspace_id")) == workspace["workspace_id"]
                )
                if not manifest_ok:
                    issues.append("manifest_workspace_id_mismatch")
            except json.JSONDecodeError:
                issues.append("manifest_invalid_json")
        else:
            issues.append("manifest_missing")
        evidence_health = self.evidence_factory.health_check(workspace["workspace_id"])
        if not evidence_health.exists:
            issues.append("evidence_store_missing")
        elif not evidence_health.readable:
            issues.append("evidence_store_unreadable")
        elif not evidence_health.writable:
            issues.append("evidence_store_unwritable")
        status = "healthy"
        if issues:
            status = "degraded"
        if not manifest_ok or not active_settings:
            status = "unhealthy"
        if status != "healthy":
            logger.warning(
                "workspace_health_failed",
                extra=request_log_extra(
                    workspace_id=workspace["workspace_id"],
                    operation="workspace_health_check",
                    status=status,
                    issues=list(issues),
                ),
            )
        return WorkspaceHealthResponse.model_validate(
            {
                "workspace_id": workspace["workspace_id"],
                "status": status,
                "database": {
                    "workspace_row": True,
                    "active_settings": bool(active_settings),
                },
                "storage": {
                    "manifest": manifest_ok,
                    "root_readable": self.storage.resolve_path(root_key).exists(),
                    "root_writable": self.storage.resolve_path(
                        self.path_resolver.workspace_root_key(workspace["workspace_id"])
                    ).parent.exists(),
                },
                "evidence_store": {
                    "exists": evidence_health.exists,
                    "readable": evidence_health.readable,
                    "writable": evidence_health.writable,
                    "schema_version": evidence_health.schema_version,
                },
                "issues": issues,
            }
        )

    def build_context(self, workspace_id: str) -> WorkspaceContext:
        workspace = self.access_guard.require_workspace(workspace_id)
        return WorkspaceContext(
            workspace_id=workspace["workspace_id"],
            evidence_store_key=self.path_resolver.workspace_evidence_store_key(
                workspace["workspace_id"]
            ),
            source_root_key=self.path_resolver.workspace_source_root_key(
                workspace["workspace_id"]
            ),
            run_root_key=self.path_resolver.workspace_run_root_key(
                workspace["workspace_id"]
            ),
            active_settings_version_id=workspace["active_settings_version_id"],
        )

    def update_settings(
        self,
        workspace_id: str,
        *,
        settings: WorkspaceSettingsPayload,
    ) -> dict[str, Any]:
        workspace = self.access_guard.require_mutable_workspace(workspace_id)
        next_version = self.settings_repo.get_next_version(workspace["workspace_id"])
        settings_version_id = uuid7_str()
        timestamp = utc_now_iso()
        with get_connection(self.db_path) as conn:
            row = self.settings_repo.create(
                settings_version_id=settings_version_id,
                workspace_id=workspace["workspace_id"],
                version=next_version,
                settings=settings,
                created_at=timestamp,
                activated_at=timestamp,
                conn=conn,
            )
            self.workspace_repo.update_fields(
                workspace["workspace_id"],
                fields={
                    "active_settings_version_id": settings_version_id,
                    "updated_at": timestamp,
                },
                conn=conn,
            )
            conn.commit()
            logger.info(
                "workspace_settings_updated",
                extra=request_log_extra(
                    workspace_id=workspace["workspace_id"],
                    operation="update_settings",
                    settings_version_id=settings_version_id,
                    version=next_version,
                ),
            )
            return row

    def _ensure_unique_slug(self, base_slug: str) -> str:
        candidate = base_slug
        index = 2
        while self.workspace_repo.get_by_slug(candidate) is not None:
            candidate = f"{base_slug}-{index}"
            index += 1
        return candidate

    def _cleanup_workspace_storage(self, workspace_id: str) -> None:
        try:
            self.evidence_factory.delete(workspace_id)
        except Exception:
            pass
