from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends

from open_deep_research_app.core.errors import AppError
from open_deep_research_app.db.app_db import get_app_db_path
from open_deep_research_app.schemas.common import ErrorResponse
from open_deep_research_app.storage.paths import get_data_dir
from open_deep_research_app.workspace.application.access_guard import (
    WorkspaceAccessGuard,
)
from open_deep_research_app.workspace.application.lifecycle_service import (
    WorkspaceLifecycleService,
)
from open_deep_research_app.workspace.domain.errors import (
    WORKSPACE_STORAGE_INCONSISTENT,
)
from open_deep_research_app.workspace.domain.schemas import (
    SettingsVersionResponse,
    WorkspaceCreateRequest,
    WorkspaceHealthResponse,
    WorkspaceListResponse,
    WorkspaceResponse,
    WorkspaceSettingsResponse,
    WorkspaceSettingsUpdateRequest,
    WorkspaceSettingsVersionsResponse,
    WorkspaceUpdateRequest,
)
from open_deep_research_app.workspace.infrastructure.evidence_store_factory import (
    WorkspaceEvidenceStoreFactory,
)
from open_deep_research_app.workspace.infrastructure.path_resolver import (
    WorkspacePathResolver,
)
from open_deep_research_app.workspace.infrastructure.repositories import (
    WorkspaceRepository,
    WorkspaceSettingsVersionRepository,
)
from open_deep_research_app.workspace.infrastructure.storage import LocalStorageAdapter

router = APIRouter(prefix="/workspaces", tags=["workspaces"])


def _service() -> WorkspaceLifecycleService:
    workspace_repo = WorkspaceRepository(get_app_db_path())
    settings_repo = WorkspaceSettingsVersionRepository(get_app_db_path())
    storage = LocalStorageAdapter(get_data_dir())
    path_resolver = WorkspacePathResolver()
    evidence_factory = WorkspaceEvidenceStoreFactory(
        storage=storage,
        path_resolver=path_resolver,
    )
    access_guard = WorkspaceAccessGuard(workspace_repo)
    return WorkspaceLifecycleService(
        db_path=get_app_db_path(),
        workspace_repo=workspace_repo,
        settings_repo=settings_repo,
        storage=storage,
        path_resolver=path_resolver,
        evidence_factory=evidence_factory,
        access_guard=access_guard,
    )


def _settings_repo() -> WorkspaceSettingsVersionRepository:
    return WorkspaceSettingsVersionRepository(get_app_db_path())


def _workspace_repo() -> WorkspaceRepository:
    return WorkspaceRepository(get_app_db_path())


@router.post(
    "",
    response_model=WorkspaceResponse,
    responses={400: {"model": ErrorResponse}, 409: {"model": ErrorResponse}},
)
def create_workspace(
    request: WorkspaceCreateRequest,
    service: Annotated[WorkspaceLifecycleService, Depends(_service)],
) -> WorkspaceResponse:
    workspace = service.create_workspace(
        title=request.title,
        description=request.description,
        slug=request.slug,
        settings=request.settings,
    )
    return WorkspaceResponse.model_validate(workspace)


@router.get("", response_model=WorkspaceListResponse)
def list_workspaces(
    workspace_repo: Annotated[WorkspaceRepository, Depends(_workspace_repo)],
) -> WorkspaceListResponse:
    items = [
        WorkspaceResponse.model_validate(item)
        for item in workspace_repo.list_all()
    ]
    return WorkspaceListResponse(items=items)


@router.get("/{workspace_id_or_slug}", response_model=WorkspaceResponse)
def get_workspace(
    workspace_id_or_slug: str,
    service: Annotated[WorkspaceLifecycleService, Depends(_service)],
) -> WorkspaceResponse:
    workspace = service.access_guard.require_workspace(workspace_id_or_slug)
    return WorkspaceResponse.model_validate(workspace)


@router.patch("/{workspace_id}", response_model=WorkspaceResponse)
def update_workspace(
    workspace_id: str,
    request: WorkspaceUpdateRequest,
    service: Annotated[WorkspaceLifecycleService, Depends(_service)],
) -> WorkspaceResponse:
    workspace = service.update_workspace(
        workspace_id,
        title=request.title,
        description=request.description,
    )
    return WorkspaceResponse.model_validate(workspace)


@router.post("/{workspace_id}/archive", response_model=WorkspaceResponse)
def archive_workspace(
    workspace_id: str,
    service: Annotated[WorkspaceLifecycleService, Depends(_service)],
) -> WorkspaceResponse:
    workspace = service.archive_workspace(workspace_id)
    return WorkspaceResponse.model_validate(workspace)


@router.post("/{workspace_id}/restore", response_model=WorkspaceResponse)
def restore_workspace(
    workspace_id: str,
    service: Annotated[WorkspaceLifecycleService, Depends(_service)],
) -> WorkspaceResponse:
    workspace = service.restore_workspace(workspace_id)
    return WorkspaceResponse.model_validate(workspace)


@router.post("/{workspace_id}/protect", response_model=WorkspaceResponse)
def protect_workspace(
    workspace_id: str,
    service: Annotated[WorkspaceLifecycleService, Depends(_service)],
) -> WorkspaceResponse:
    workspace = service.protect_workspace(workspace_id)
    return WorkspaceResponse.model_validate(workspace)


@router.post("/{workspace_id}/unprotect", response_model=WorkspaceResponse)
def unprotect_workspace(
    workspace_id: str,
    service: Annotated[WorkspaceLifecycleService, Depends(_service)],
) -> WorkspaceResponse:
    workspace = service.unprotect_workspace(workspace_id)
    return WorkspaceResponse.model_validate(workspace)


@router.delete("/{workspace_id}", response_model=WorkspaceResponse)
def delete_workspace(
    workspace_id: str,
    service: Annotated[WorkspaceLifecycleService, Depends(_service)],
) -> WorkspaceResponse:
    workspace = service.delete_workspace(workspace_id)
    return WorkspaceResponse.model_validate(workspace)


@router.get("/{workspace_id}/health", response_model=WorkspaceHealthResponse)
def workspace_health(
    workspace_id: str,
    service: Annotated[WorkspaceLifecycleService, Depends(_service)],
) -> WorkspaceHealthResponse:
    return service.health_check_workspace(workspace_id)


@router.get("/{workspace_id}/settings", response_model=WorkspaceSettingsResponse)
def get_workspace_settings(
    workspace_id: str,
    service: Annotated[WorkspaceLifecycleService, Depends(_service)],
    settings_repo: Annotated[
        WorkspaceSettingsVersionRepository, Depends(_settings_repo)
    ],
) -> WorkspaceSettingsResponse:
    workspace = service.access_guard.require_workspace(workspace_id)
    active_settings = settings_repo.get_active_for_workspace(workspace["workspace_id"])
    if active_settings is None:
        raise AppError(
            code=WORKSPACE_STORAGE_INCONSISTENT,
            message="Workspace does not have an active settings version.",
            status_code=500,
        )
    return WorkspaceSettingsResponse(
        workspace_id=workspace["workspace_id"],
        active_settings_version_id=active_settings["settings_version_id"],
        active_version=active_settings["version"],
        settings=active_settings["settings"],
    )


@router.put("/{workspace_id}/settings", response_model=SettingsVersionResponse)
def update_workspace_settings(
    workspace_id: str,
    request: WorkspaceSettingsUpdateRequest,
    service: Annotated[WorkspaceLifecycleService, Depends(_service)],
) -> SettingsVersionResponse:
    row = service.update_settings(
        workspace_id,
        settings=request.settings,
    )
    return SettingsVersionResponse.model_validate(row)


@router.get(
    "/{workspace_id}/settings/versions",
    response_model=WorkspaceSettingsVersionsResponse,
)
def list_workspace_settings_versions(
    workspace_id: str,
    service: Annotated[WorkspaceLifecycleService, Depends(_service)],
    settings_repo: Annotated[
        WorkspaceSettingsVersionRepository, Depends(_settings_repo)
    ],
) -> WorkspaceSettingsVersionsResponse:
    workspace = service.access_guard.require_workspace(workspace_id)
    rows = settings_repo.list_for_workspace(workspace["workspace_id"])
    return WorkspaceSettingsVersionsResponse(
        items=[SettingsVersionResponse.model_validate(row) for row in rows]
    )
