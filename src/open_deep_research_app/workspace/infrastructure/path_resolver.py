"""Workspace key resolver for all logical storage locations."""

from __future__ import annotations


class WorkspacePathResolver:
    def workspace_manifest_key(self, workspace_id: str) -> str:
        return f"workspaces/{workspace_id}/manifest.json"

    def workspace_evidence_store_key(self, workspace_id: str) -> str:
        return f"workspaces/{workspace_id}/evidence.db"

    def workspace_source_root_key(self, workspace_id: str) -> str:
        return f"workspaces/{workspace_id}/sources"

    def workspace_run_root_key(self, workspace_id: str) -> str:
        return f"workspaces/{workspace_id}/runs"

    def workspace_root_key(self, workspace_id: str) -> str:
        return f"workspaces/{workspace_id}"

    def source_asset_key(self, asset_id: str) -> str:
        return f"source-assets/{asset_id}/original"

