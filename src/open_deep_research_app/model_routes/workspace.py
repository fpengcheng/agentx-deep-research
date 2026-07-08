"""Workspace-backed model route helpers."""

from __future__ import annotations

import logging
from pathlib import Path

from open_deep_research_app.model_routes.resolver import (
    DEFAULT_BASE_MODEL,
    model_for_route,
    resolve_model_matrix,
)
from open_deep_research_app.workspace.domain.settings import WorkspaceSettingsPayload
from open_deep_research_app.workspace.infrastructure.repositories import (
    WorkspaceSettingsVersionRepository,
)

logger = logging.getLogger(__name__)


def resolve_workspace_model_route(
    *,
    workspace_id: str,
    route: str,
    db_path: str | Path | None = None,
    fallback_model: str = DEFAULT_BASE_MODEL,
) -> str:
    settings_repo = WorkspaceSettingsVersionRepository(
        Path(db_path) if db_path is not None else None
    )
    settings_version = settings_repo.get_active_for_workspace(workspace_id)
    if not settings_version:
        return fallback_model
    try:
        payload = WorkspaceSettingsPayload(**(settings_version.get("settings") or {}))
        compact, resolved = resolve_model_matrix(payload.research_defaults.model_matrix)
        return model_for_route(resolved, route, compact["base_model"])
    except Exception:
        logger.warning(
            "Failed to resolve workspace model route",
            extra={"workspace_id": workspace_id, "route": route},
            exc_info=True,
        )
        return fallback_model
