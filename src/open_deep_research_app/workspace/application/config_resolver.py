"""Workspace settings resolution."""

from __future__ import annotations

from open_deep_research_app.workspace.domain.settings import (
    EffectiveWorkspaceConfig,
    WorkspaceSettingsPayload,
)


class WorkspaceConfigResolver:
    def resolve(
        self,
        *,
        active_settings: WorkspaceSettingsPayload,
        override: WorkspaceSettingsPayload | None = None,
    ) -> EffectiveWorkspaceConfig:
        merged = active_settings.model_dump(mode="json")
        if override is not None:
            override_payload = override.model_dump(mode="json", exclude_none=True)
            for key, value in override_payload.items():
                if isinstance(value, dict) and isinstance(merged.get(key), dict):
                    merged[key] = {**merged[key], **value}
                else:
                    merged[key] = value
        return EffectiveWorkspaceConfig.model_validate(merged)

