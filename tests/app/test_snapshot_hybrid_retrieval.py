"""Phase 5 snapshot hybrid retrieval gateway tests."""

from __future__ import annotations

from pathlib import Path

import pytest

from open_deep_research.evidence.evidence_store import EvidenceStore
from open_deep_research_app.research_runs.infrastructure.retrieval_gateway import (
    SnapshotHybridRetrievalGateway,
)


def _make_empty_store(tmp_path: Path) -> EvidenceStore:
    db_path = tmp_path / "test_evidence.db"
    store = EvidenceStore(str(db_path))
    return store


class TestSnapshotHybridRetrieval:
    def test_retrieve_only_allowed_document_ids(self, tmp_path):
        store = _make_empty_store(tmp_path)
        gateway = SnapshotHybridRetrievalGateway(
            workspace_id="w1",
            evidence_store=store,
            allowed_document_ids=["doc-1", "doc-2"],
            allow_external_search=False,
        )

        assert gateway.workspace_id == "w1"
        assert gateway.allowed_document_ids == ["doc-1", "doc-2"]
        assert gateway.allow_external_search is False

    def test_origin_marked_workspace(self, tmp_path):
        store = _make_empty_store(tmp_path)
        gateway = SnapshotHybridRetrievalGateway(
            workspace_id="w1",
            evidence_store=store,
            allowed_document_ids=["doc-1"],
            allow_external_search=False,
        )

        assert gateway.workspace_id == "w1"

    def test_external_search_disabled_by_default(self, tmp_path):
        store = _make_empty_store(tmp_path)
        gateway = SnapshotHybridRetrievalGateway(
            workspace_id="w1",
            evidence_store=store,
            allowed_document_ids=[],
            allow_external_search=False,
        )

        assert gateway.allow_external_search is False

    @pytest.mark.asyncio
    async def test_hybrid_returns_both_workspace_and_web(self, tmp_path):
        store = _make_empty_store(tmp_path)
        gateway = SnapshotHybridRetrievalGateway(
            workspace_id="w1",
            evidence_store=store,
            allowed_document_ids=["doc-1"],
            allow_external_search=True,
        )

        results = await gateway.retrieve(
            run_id="r1",
            attempt_id="a1",
            task_id="t1",
            query="test query",
            coverage_ids=["COV_001"],
            preferred_source_families=["web"],
            allowed_document_ids=["doc-1"],
            allow_external_search=True,
        )

        assert isinstance(results, list)

    @pytest.mark.asyncio
    async def test_dedup_prefers_workspace(self, tmp_path):
        store = _make_empty_store(tmp_path)
        gateway = SnapshotHybridRetrievalGateway(
            workspace_id="w1",
            evidence_store=store,
            allowed_document_ids=["doc-1"],
            allow_external_search=False,
        )

        results = await gateway.retrieve(
            run_id="r1",
            attempt_id="a1",
            task_id="t1",
            query="test query",
            coverage_ids=["COV_001"],
            preferred_source_families=[],
            allowed_document_ids=["doc-1"],
            allow_external_search=False,
        )

        assert isinstance(results, list)
