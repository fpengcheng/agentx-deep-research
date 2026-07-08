from __future__ import annotations

from pathlib import Path

import pytest

from open_deep_research_app.core.errors import AppError
from open_deep_research_app.db.migrations import run_migrations
from open_deep_research_app.workspace.application.access_guard import (
    WorkspaceAccessGuard,
)
from open_deep_research_app.workspace.application.lifecycle_service import (
    WorkspaceLifecycleService,
)
from open_deep_research_app.workspace.application.source_service import (
    WorkspaceSourceService,
)
from open_deep_research_app.workspace.domain.settings import WorkspaceSettingsPayload
from open_deep_research_app.workspace.infrastructure.evidence_store_factory import (
    WorkspaceEvidenceStoreFactory,
)
from open_deep_research_app.workspace.infrastructure.path_resolver import (
    WorkspacePathResolver,
)
from open_deep_research_app.workspace.infrastructure.repositories import (
    IngestionEventRepository,
    IngestionJobRepository,
    SourceAssetRepository,
    WorkspaceRepository,
    WorkspaceSettingsVersionRepository,
    WorkspaceSourceRepository,
)
from open_deep_research_app.workspace.infrastructure.storage import LocalStorageAdapter


class _FailingEvidenceStoreFactory:
    def initialize(self, workspace_id: str):
        raise RuntimeError("boom")

    def health_check(self, workspace_id: str):
        raise RuntimeError("boom")

    def delete(self, workspace_id: str):
        return None


class _FailingStorageAdapter(LocalStorageAdapter):
    def write_text(self, key: str, data: str) -> None:
        raise RuntimeError("manifest write failed")


class _FlakyDeleteEvidenceStoreFactory:
    def __init__(self) -> None:
        self.delete_calls = 0

    def initialize(self, workspace_id: str):
        from open_deep_research.evidence.evidence_store import EvidenceStore

        return EvidenceStore(":memory:")

    def health_check(self, workspace_id: str):
        class _Health:
            exists = True
            readable = True
            writable = True
            schema_version = 1

        return _Health()

    def delete(self, workspace_id: str):
        self.delete_calls += 1
        if self.delete_calls == 1:
            raise RuntimeError("transient delete failure")


def _service(tmp_path: Path, *, storage=None, evidence_factory=None) -> WorkspaceLifecycleService:
    db_path = tmp_path / "app.db"
    run_migrations(db_path)
    storage = storage or LocalStorageAdapter(tmp_path / "data")
    path_resolver = WorkspacePathResolver()
    workspace_repo = WorkspaceRepository(db_path)
    settings_repo = WorkspaceSettingsVersionRepository(db_path)
    evidence_factory = evidence_factory or WorkspaceEvidenceStoreFactory(
        storage=storage,
        path_resolver=path_resolver,
    )
    access_guard = WorkspaceAccessGuard(workspace_repo)
    return WorkspaceLifecycleService(
        db_path=db_path,
        workspace_repo=workspace_repo,
        settings_repo=settings_repo,
        storage=storage,
        path_resolver=path_resolver,
        evidence_factory=evidence_factory,
        access_guard=access_guard,
    )


def test_workspace_create_compensates_when_evidence_init_fails(tmp_path: Path):
    service = _service(
        tmp_path,
        evidence_factory=_FailingEvidenceStoreFactory(),
    )
    with pytest.raises(AppError) as exc:
        service.create_workspace(
            title="Broken Workspace",
            description=None,
            slug="broken-workspace",
            settings=WorkspaceSettingsPayload(),
        )
    assert exc.value.code == "WORKSPACE_INIT_FAILED"
    assert service.workspace_repo.list_all() == []


def test_workspace_create_compensates_when_manifest_write_fails(tmp_path: Path):
    storage = _FailingStorageAdapter(tmp_path / "data")
    service = _service(tmp_path, storage=storage)
    with pytest.raises(AppError):
        service.create_workspace(
            title="Broken Manifest",
            description=None,
            slug="broken-manifest",
            settings=WorkspaceSettingsPayload(),
        )
    assert service.workspace_repo.list_all() == []
    workspace_root = tmp_path / "data" / "workspaces"
    assert not workspace_root.exists() or not any(workspace_root.iterdir())


def test_workspace_delete_is_retryable_from_deleting_state(tmp_path: Path):
    storage = LocalStorageAdapter(tmp_path / "data")
    evidence_factory = _FlakyDeleteEvidenceStoreFactory()
    service = _service(tmp_path, storage=storage, evidence_factory=evidence_factory)
    workspace = service.create_workspace(
        title="Retry Delete",
        description=None,
        slug="retry-delete",
        settings=WorkspaceSettingsPayload(),
    )

    with pytest.raises(AppError) as exc:
        service.delete_workspace(workspace["workspace_id"])
    assert exc.value.code == "STORAGE_OPERATION_FAILED"
    deleting_row = service.workspace_repo.get_by_id(workspace["workspace_id"])
    assert deleting_row is not None
    assert deleting_row["status"] == "deleting"

    deleted_row = service.delete_workspace(workspace["workspace_id"])
    assert deleted_row["status"] == "deleted"


def test_reingest_rejected_when_source_already_ingesting(tmp_path: Path):
    storage = LocalStorageAdapter(tmp_path / "data")
    service = _service(tmp_path, storage=storage)
    workspace = service.create_workspace(
        title="Workspace",
        description=None,
        slug="workspace",
        settings=WorkspaceSettingsPayload(),
    )

    source_repo = WorkspaceSourceRepository(tmp_path / "app.db")
    asset_repo = SourceAssetRepository(tmp_path / "app.db")
    job_repo = IngestionJobRepository(tmp_path / "app.db")
    event_repo = IngestionEventRepository(tmp_path / "app.db")
    settings_repo = WorkspaceSettingsVersionRepository(tmp_path / "app.db")

    asset = asset_repo.create(
        asset_id="asset-1",
        source_type="text",
        content_hash="hash-1",
        storage_key="source-assets/asset-1/original",
        mime_type="text/plain",
        size_bytes=4,
        original_filename=None,
        canonical_url=None,
        acquired_at="2025-01-01T00:00:00Z",
        metadata={},
        created_at="2025-01-01T00:00:00Z",
    )
    source = source_repo.create(
        workspace_source_id="source-1",
        workspace_id=workspace["workspace_id"],
        current_asset_id=asset["asset_id"],
        title="Busy Source",
        source_type="text",
        source_locator={"display_name": "Busy Source"},
        ingestion_status="ingesting",
        business_status="active",
        document_id=None,
        chunk_count=0,
        error_code=None,
        error_message=None,
        created_at="2025-01-01T00:00:00Z",
        updated_at="2025-01-01T00:00:00Z",
    )
    source_service = WorkspaceSourceService(
        access_guard=service.access_guard,
        settings_repo=settings_repo,
        source_repo=source_repo,
        asset_repo=asset_repo,
        job_repo=job_repo,
        event_repo=event_repo,
        storage=storage,
        path_resolver=WorkspacePathResolver(),
        evidence_factory=service.evidence_factory,
    )

    with pytest.raises(AppError) as exc:
        source_service.reingest_source(
            workspace["workspace_id"],
            source["workspace_source_id"],
        )
    assert exc.value.code == "INGESTION_ALREADY_RUNNING"
