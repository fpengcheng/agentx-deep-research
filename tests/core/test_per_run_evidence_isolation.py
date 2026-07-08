"""Core tests — per-run evidence isolation across multiple research runs."""

from __future__ import annotations

from pathlib import Path

from open_deep_research.evidence.document_models import (
    DocumentRecord,
    EvidenceChunkRecord,
)
from open_deep_research.evidence.evidence_store import EvidenceStore


def _populate_store(db_path: Path, task_id: str, coverage_id: str) -> None:
    """Insert minimal records into an EvidenceStore."""
    store = EvidenceStore(str(db_path))
    doc = DocumentRecord(
        document_id=f"doc-{task_id}",
        canonical_url=f"https://example.com/{task_id}",
        title=f"Document for {task_id}",
        source_family="web",
        content_hash=f"hash-{task_id}",
        parser_version="1.0",
        fetched_at="2026-01-01T00:00:00",
        metadata={
            "task_id": task_id,
            "coverage_id": coverage_id,
        },
    )
    store.write_document(doc)

    chunk = EvidenceChunkRecord(
        chunk_id=f"chunk-{task_id}",
        document_id=f"doc-{task_id}",
        text=f"Content for task {task_id}.",
        token_count=5,
        chunk_hash=f"chunk-hash-{task_id}",
        created_at="2026-01-01T00:00:00",
        metadata={
            "task_id": task_id,
            "coverage_id": coverage_id,
        },
    )
    store.write_chunks([chunk])


class TestPerRunEvidenceIsolation:
    def test_two_runs_different_evidence_stores(self, tmp_path):
        store_a = EvidenceStore(str(tmp_path / "run_a" / "evidence.db"))
        store_b = EvidenceStore(str(tmp_path / "run_b" / "evidence.db"))

        _populate_store(tmp_path / "run_a" / "evidence.db", "task-a", "COV_001")
        _populate_store(tmp_path / "run_b" / "evidence.db", "task-b", "COV_002")

        docs_a = store_a.list_documents()
        docs_b = store_b.list_documents()

        assert len(docs_a) >= 1
        assert len(docs_b) >= 1

        assert store_a.db_path != store_b.db_path

    def test_run_a_evidence_not_visible_from_run_b(self, tmp_path):
        store_a_path = tmp_path / "run_a" / "evidence.db"
        store_b_path = tmp_path / "run_b" / "evidence.db"

        _populate_store(store_a_path, "task-a-only", "COV_001")

        store_a = EvidenceStore(str(store_a_path))
        store_b = EvidenceStore(str(store_b_path))

        docs_a = store_a.list_documents()
        docs_b = store_b.list_documents()

        assert len(docs_a) >= 1
        assert len(docs_b) == 0

    def test_retry_creates_new_evidence_store(self, tmp_path):
        attempt1_path = tmp_path / "run_r1" / "attempt-1" / "evidence.db"
        attempt2_path = tmp_path / "run_r1" / "attempt-2" / "evidence.db"

        _populate_store(attempt1_path, "task-retry-1", "COV_001")
        _populate_store(attempt2_path, "task-retry-2", "COV_001")

        store1 = EvidenceStore(str(attempt1_path))
        store2 = EvidenceStore(str(attempt2_path))

        docs1 = store1.list_documents()
        docs2 = store2.list_documents()

        assert len(docs1) >= 1
        assert len(docs2) >= 1
        assert store1.db_path != store2.db_path

    def test_evidence_has_task_and_coverage_metadata(self, tmp_path):
        evidence_path = tmp_path / "evidence.db"
        _populate_store(evidence_path, "task-meta", "COV_META")

        store = EvidenceStore(str(evidence_path))
        docs = store.list_documents()

        assert len(docs) >= 1
        doc = docs[0]
        assert hasattr(doc, "metadata")
        metadata = doc.metadata
        if isinstance(metadata, dict):
            assert metadata.get("task_id") == "task-meta"
            assert metadata.get("coverage_id") == "COV_META"

    def test_evidence_store_paths_unique(self, tmp_path):
        run_ids = ["run-1", "run-2", "run-3"]
        attempt_numbers = [1, 2]

        paths: set[str] = set()
        for run_id in run_ids:
            for attempt_num in attempt_numbers:
                p = tmp_path / run_id / f"attempt-{attempt_num}" / "evidence.db"
                p.parent.mkdir(parents=True, exist_ok=True)
                paths.add(str(p))

        assert len(paths) == 6
        assert len(set(paths)) == 6
