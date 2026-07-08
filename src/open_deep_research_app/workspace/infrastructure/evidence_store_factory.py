"""Workspace-scoped EvidenceStore factory."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from pathlib import Path

from open_deep_research.evidence.evidence_store import EvidenceStore
from open_deep_research_app.workspace.infrastructure.path_resolver import (
    WorkspacePathResolver,
)
from open_deep_research_app.workspace.infrastructure.storage import (
    LocalStorageAdapter,
)


@dataclass(frozen=True)
class WorkspaceEvidenceHealth:
    exists: bool
    readable: bool
    writable: bool
    schema_version: int | None


class WorkspaceEvidenceStoreFactory:
    """Adapter around the shared EvidenceStore class for workspace isolation."""

    def __init__(
        self,
        *,
        storage: LocalStorageAdapter,
        path_resolver: WorkspacePathResolver,
    ) -> None:
        self.storage = storage
        self.path_resolver = path_resolver

    def initialize(self, workspace_id: str) -> EvidenceStore:
        path = self._path_for(workspace_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        return EvidenceStore(str(path))

    def open(self, workspace_id: str) -> EvidenceStore:
        return EvidenceStore(str(self._path_for(workspace_id)))

    def archive(self, workspace_id: str) -> None:
        # Reserved for future storage backends. Local MVP does not move the DB.
        self._path_for(workspace_id)

    def delete(self, workspace_id: str) -> None:
        self.storage.delete_prefix(self.path_resolver.workspace_root_key(workspace_id))

    def health_check(self, workspace_id: str) -> WorkspaceEvidenceHealth:
        path = self._path_for(workspace_id)
        if not path.exists():
            return WorkspaceEvidenceHealth(
                exists=False,
                readable=False,
                writable=False,
                schema_version=None,
            )
        readable = False
        writable = False
        try:
            with sqlite3.connect(path) as conn:
                conn.execute("SELECT name FROM sqlite_master LIMIT 1")
                readable = True
                conn.execute("PRAGMA user_version")
                writable = True
        except sqlite3.DatabaseError:
            return WorkspaceEvidenceHealth(
                exists=True,
                readable=False,
                writable=False,
                schema_version=None,
            )
        return WorkspaceEvidenceHealth(
            exists=True,
            readable=readable,
            writable=writable,
            schema_version=1,
        )

    def _path_for(self, workspace_id: str) -> Path:
        return self.storage.resolve_path(
            self.path_resolver.workspace_evidence_store_key(workspace_id)
        )

