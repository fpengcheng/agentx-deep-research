"""Workspace runtime context objects."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class WorkspaceContext:
    workspace_id: str
    evidence_store_key: str
    source_root_key: str
    run_root_key: str
    active_settings_version_id: str | None

