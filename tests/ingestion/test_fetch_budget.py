from open_deep_research.configuration import Configuration
from open_deep_research.dag import ResearchTask
from open_deep_research.deep_researcher import _persist_fulltext_evidence
from open_deep_research.evidence import EvidenceStore
from open_deep_research.evidence.document_models import DocumentRecord, EvidenceChunkRecord
from open_deep_research.evidence.schema import SearchResult
from open_deep_research.ingestion import IngestionResult


def _doc(doc_id: str) -> DocumentRecord:
    return DocumentRecord(
        document_id=doc_id,
        canonical_url=f"https://example.com/{doc_id}",
        original_url=f"https://example.com/{doc_id}",
        title=doc_id,
        domain="example.com",
        source_family="web",
        fetched_at="2026-06-13T00:00:00+00:00",
        content_type="text/plain",
        content_hash=f"hash-{doc_id}",
        parser_version="test",
        metadata={},
    )


def _chunk(chunk_id: str, doc_id: str) -> EvidenceChunkRecord:
    return EvidenceChunkRecord(
        chunk_id=chunk_id,
        document_id=doc_id,
        text=f"text for {chunk_id}",
        token_count=10,
        chunk_hash=f"hash-{chunk_id}",
        created_at="2026-06-13T00:00:00+00:00",
        metadata={},
    )


def test_fetch_budget_stops_after_max_fetch_urls(tmp_path, monkeypatch):
    class CountingPipeline:
        def __init__(self):
            self.calls = 0

        def ingest_candidate(self, candidate, *, store, source_family=None):
            self.calls += 1
            doc = _doc(f"DOC_{self.calls}")
            chunk = _chunk(f"CHUNK_{self.calls}", doc.document_id)
            return IngestionResult(document=doc, chunks=[chunk], metadata={"fetch_trace": {}})

    pipeline = CountingPipeline()
    monkeypatch.setattr(
        "open_deep_research.deep_researcher._build_document_ingestion_pipeline",
        lambda configurable: pipeline,
    )
    config = {
        "configurable": {
            "thread_id": "run-fetch-budget-urls",
            "evidence_store_path": str(tmp_path / "evidence.db"),
            "max_documents_to_fetch_per_task": 10,
            "max_fetch_urls_per_task": 2,
            "max_successful_docs_per_task": 10,
            "task_fetch_budget_seconds": 90,
            "enable_task_fetch_early_stop": True,
        }
    }
    configurable = Configuration.from_runnable_config(config)
    store = EvidenceStore(configurable.evidence_store_path)
    task = ResearchTask(
        task_id="T_FETCH_URLS",
        title="fetch url budget",
        task_type="research",
        objective="Verify url cap.",
        query="url budget",
    )

    written = _persist_fulltext_evidence(
        task=task,
        retrieval_query=task.query,
        filtered_results=[
            SearchResult(title=f"R{i}", url=f"https://example.com/{i}", snippet="s", provider="unit", score=0.1)
            for i in range(5)
        ],
        retrieval_status="success",
        configurable=configurable,
        config=config,
        store=store,
        retrieval_broker_trace=None,
        source_constraint_metadata={},
        round_number=1,
    )

    assert pipeline.calls == 2
    assert written == 2


def test_fetch_budget_stops_after_successful_docs(tmp_path, monkeypatch):
    class CountingPipeline:
        def __init__(self):
            self.calls = 0

        def ingest_candidate(self, candidate, *, store, source_family=None):
            self.calls += 1
            doc = _doc(f"DOC_{self.calls}")
            chunk = _chunk(f"CHUNK_{self.calls}", doc.document_id)
            return IngestionResult(document=doc, chunks=[chunk], metadata={"fetch_trace": {}})

    pipeline = CountingPipeline()
    monkeypatch.setattr(
        "open_deep_research.deep_researcher._build_document_ingestion_pipeline",
        lambda configurable: pipeline,
    )
    config = {
        "configurable": {
            "thread_id": "run-fetch-budget-success",
            "evidence_store_path": str(tmp_path / "evidence.db"),
            "max_documents_to_fetch_per_task": 10,
            "max_fetch_urls_per_task": 10,
            "max_successful_docs_per_task": 2,
            "task_fetch_budget_seconds": 90,
            "enable_task_fetch_early_stop": True,
        }
    }
    configurable = Configuration.from_runnable_config(config)
    store = EvidenceStore(configurable.evidence_store_path)
    task = ResearchTask(
        task_id="T_FETCH_SUCCESS",
        title="fetch success budget",
        task_type="research",
        objective="Verify success cap.",
        query="success budget",
    )

    written = _persist_fulltext_evidence(
        task=task,
        retrieval_query=task.query,
        filtered_results=[
            SearchResult(title=f"R{i}", url=f"https://example.com/{i}", snippet="s", provider="unit", score=0.1)
            for i in range(5)
        ],
        retrieval_status="success",
        configurable=configurable,
        config=config,
        store=store,
        retrieval_broker_trace=None,
        source_constraint_metadata={},
        round_number=1,
    )

    assert pipeline.calls == 2
    assert written == 2
