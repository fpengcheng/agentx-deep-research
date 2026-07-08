"""Workspace access and state guards."""

from __future__ import annotations

import logging

from open_deep_research_app.core.errors import AppError
from open_deep_research_app.core.request_context import request_log_extra
from open_deep_research_app.workspace.domain.enums import WorkspaceStatus
from open_deep_research_app.workspace.domain.errors import (
    WORKSPACE_ARCHIVED,
    WORKSPACE_DELETING,
    WORKSPACE_NOT_FOUND,
)
from open_deep_research_app.workspace.infrastructure.repositories import (
    WorkspaceRepository,
)

logger = logging.getLogger(__name__)


class WorkspaceAccessGuard:
    def __init__(self, workspace_repo: WorkspaceRepository) -> None:
        self.workspace_repo = workspace_repo

    def require_existing_workspace(
        self,
        workspace_id_or_slug: str,
        *,
        allow_deleting: bool = False,
    ) -> dict:
        workspace = self.workspace_repo.get_by_id(workspace_id_or_slug)
        if workspace is None:
            workspace = self.workspace_repo.get_by_slug(workspace_id_or_slug)
        if workspace is None:
            raise AppError(
                code=WORKSPACE_NOT_FOUND,
                message="Workspace was not found.",
                status_code=404,
            )
        status = workspace["status"]
        if status == WorkspaceStatus.DELETING.value and not allow_deleting:
            logger.warning(
                "workspace_access_blocked",
                extra=request_log_extra(
                    workspace_id=workspace.get("workspace_id"),
                    operation="require_workspace",
                    error_code=WORKSPACE_DELETING,
                ),
            )
            raise AppError(
                code=WORKSPACE_DELETING,
                message="Workspace is being deleted.",
                status_code=409,
            )
        if status == WorkspaceStatus.DELETED.value:
            raise AppError(
                code=WORKSPACE_NOT_FOUND,
                message="Workspace was deleted.",
                status_code=404,
            )
        return workspace

    def require_workspace(self, workspace_id_or_slug: str) -> dict:
        return self.require_existing_workspace(workspace_id_or_slug)

    def require_readable_workspace(self, workspace_id: str) -> dict:
        workspace = self.require_workspace(workspace_id)
        status = workspace["status"]
        if status == WorkspaceStatus.DELETING.value:
            logger.warning(
                "workspace_access_blocked",
                extra=request_log_extra(
                    workspace_id=workspace.get("workspace_id"),
                    operation="require_readable_workspace",
                    error_code=WORKSPACE_DELETING,
                ),
            )
            raise AppError(
                code=WORKSPACE_DELETING,
                message="Workspace is being deleted.",
                status_code=409,
            )
        if status == WorkspaceStatus.DELETED.value:
            raise AppError(
                code=WORKSPACE_NOT_FOUND,
                message="Workspace was deleted.",
                status_code=404,
            )
        return workspace

    def require_mutable_workspace(self, workspace_id: str) -> dict:
        workspace = self.require_workspace(workspace_id)
        status = workspace["status"]
        if status == WorkspaceStatus.ARCHIVED.value:
            logger.warning(
                "workspace_access_blocked",
                extra=request_log_extra(
                    workspace_id=workspace.get("workspace_id"),
                    operation="require_mutable_workspace",
                    error_code=WORKSPACE_ARCHIVED,
                ),
            )
            raise AppError(
                code=WORKSPACE_ARCHIVED,
                message="Archived workspaces are read-only.",
                status_code=409,
            )
        return workspace
