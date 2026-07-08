from __future__ import annotations

from pathlib import Path

import pytest

from open_deep_research_app.core.errors import AppError
from open_deep_research_app.qa.domain import errors as qa_errors
from open_deep_research_app.workspace.application.access_guard import (
    WorkspaceAccessGuard,
)
from open_deep_research_app.workspace.application.config_resolver import (
    WorkspaceConfigResolver,
)
from open_deep_research_app.workspace.domain import errors as workspace_errors
from open_deep_research_app.workspace.domain.errors import (
    INVALID_STATE_TRANSITION,
    WORKSPACE_DELETING,
)
from open_deep_research_app.workspace.domain.settings import WorkspaceSettingsPayload
from open_deep_research_app.workspace.domain.transitions import (
    ensure_conversation_transition,
    ensure_workspace_source_business_transition,
    ensure_workspace_source_ingestion_transition,
    ensure_workspace_transition,
)
from open_deep_research_app.workspace.infrastructure.ids import uuid7
from open_deep_research_app.workspace.infrastructure.path_resolver import (
    WorkspacePathResolver,
)
from open_deep_research_app.workspace.infrastructure.slugs import slugify
from open_deep_research_app.workspace.infrastructure.storage import LocalStorageAdapter


class _FakeWorkspaceRepo:
    def __init__(self, rows: dict[str, dict]) -> None:
        self.rows = rows

    def get_by_id(self, workspace_id: str):
        return self.rows.get(workspace_id)

    def get_by_slug(self, slug: str):
        for row in self.rows.values():
            if row["slug"] == slug:
                return row
        return None


def test_uuid7_helper_sets_version_and_variant_bits():
    generated = uuid7()
    assert generated.version == 7
    assert generated.variant == "specified in RFC 4122"


def test_slugify_normalizes_and_strips_noise():
    assert slugify("AgentX Research Workspace!!") == "agentx-research-workspace"
    assert slugify("  中文 标题  ") == "workspace"


def test_path_resolver_uses_workspace_scoped_keys():
    resolver = WorkspacePathResolver()
    assert resolver.workspace_manifest_key("w1") == "workspaces/w1/manifest.json"
    assert resolver.workspace_evidence_store_key("w1") == "workspaces/w1/evidence.db"
    assert resolver.source_asset_key("a1") == "source-assets/a1/original"


def test_storage_adapter_blocks_path_escape(tmp_path: Path):
    storage = LocalStorageAdapter(tmp_path)
    with pytest.raises(AppError):
        storage.write_text("../escape.txt", "nope")


def test_config_resolver_merges_override_without_dropping_defaults():
    resolver = WorkspaceConfigResolver()
    active = WorkspaceSettingsPayload()
    override = WorkspaceSettingsPayload.model_validate(
        {
            "general": {"default_language": "en-US"},
            "retrieval_policy": {"top_k": 16, "rerank_enabled": False},
        }
    )
    effective = resolver.resolve(active_settings=active, override=override)
    assert effective.general.default_language == "en-US"
    assert effective.retrieval_policy.top_k == 16
    assert effective.research_defaults.depth == "deep"
    assert effective.research_defaults.model_matrix.base_model == (
        "deepseek:deepseek-v4-flash"
    )


def test_access_guard_blocks_archived_mutations():
    repo = _FakeWorkspaceRepo(
        {
            "w1": {
                "workspace_id": "w1",
                "slug": "workspace-a",
                "status": "archived",
            }
        }
    )
    guard = WorkspaceAccessGuard(repo)  # type: ignore[arg-type]
    with pytest.raises(AppError) as exc:
        guard.require_mutable_workspace("w1")
    assert exc.value.code == "WORKSPACE_ARCHIVED"


def test_access_guard_blocks_deleting_reads():
    repo = _FakeWorkspaceRepo(
        {
            "w1": {
                "workspace_id": "w1",
                "slug": "workspace-a",
                "status": "deleting",
            }
        }
    )
    guard = WorkspaceAccessGuard(repo)  # type: ignore[arg-type]
    with pytest.raises(AppError) as exc:
        guard.require_workspace("w1")
    assert exc.value.code == WORKSPACE_DELETING


def test_workspace_transition_helpers_reject_invalid_edges():
    with pytest.raises(AppError) as exc:
        ensure_workspace_transition("deleted", "active")
    assert exc.value.code == INVALID_STATE_TRANSITION

    with pytest.raises(AppError):
        ensure_workspace_source_ingestion_transition("ready", "failed")

    with pytest.raises(AppError):
        ensure_workspace_source_business_transition("deleted", "active")

    with pytest.raises(AppError):
        ensure_conversation_transition("active", "active")


def test_phase3_error_code_contract_matches_execution_doc():
    doc_path = (
        Path(__file__).resolve().parents[2]
        / "AgentX Research Workspace Phase 3 编程指导技术文档.md"
    )
    text = doc_path.read_text(encoding="utf-8")
    marker = "# 28. 错误码"
    start = text.index(marker)
    snippet = text[start : text.index("# 29. Observability", start)]
    lines = [
        line.strip()
        for line in snippet.splitlines()
        if line.strip() and line.strip().isupper() and "_" in line.strip()
    ]
    expected = set(lines)
    actual = {
        name
        for name in dir(workspace_errors)
        if name.isupper() and "_" in name
    }
    actual |= {
        name
        for name in dir(qa_errors)
        if name.isupper() and "_" in name
    }
    assert expected <= actual
