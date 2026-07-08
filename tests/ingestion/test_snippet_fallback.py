
from open_deep_research.configuration import Configuration
from open_deep_research.dag import ResearchTask
from open_deep_research.deep_researcher import _persist_fulltext_evidence
from open_deep_research.evidence import EvidenceStore
from open_deep_research.evidence.schema import SearchResult
from open_deep_research.ingestion import IngestionResult


def test_write_snippet_fallback_persists_weak_evidence(tmp_path, monkeypatch):
    class FailingPipeline:
        def ingest_candidate(self, candidate, *, store, source_family=None):
            return IngestionResult(
                document=None,
                chunks=[],
                error="timeout",
                metadata={
                    "fetch_trace": {
                        "url": candidate.url,
                        "failure_reason": "direct:timeout",
                        "fetch_channel": "direct",
                        "error_type": "connect_timeout",
                        "fetch_time_ms": 1234,
                    }
                },
            )

    monkeypatch.setattr(
        "open_deep_research.deep_researcher._build_document_ingestion_pipeline",
        lambda configurable: FailingPipeline(),
    )
    config = {
        "configurable": {
            "thread_id": "run-snippet-fallback",
            "evidence_store_path": str(tmp_path / "evidence.db"),
            "max_documents_to_fetch_per_task": 1,
            "snippet_fallback_enabled": True,
        }
    }
    configurable = Configuration.from_runnable_config(config)
    store = EvidenceStore(configurable.evidence_store_path)
    task = ResearchTask(
        task_id="T_SNIPPET",
        title="Snippet fallback",
        task_type="research",
        objective="Verify snippet fallback.",
        query="snippet fallback",
        coverage_ids=["C1"],
    )

    written = _persist_fulltext_evidence(
        task=task,
        retrieval_query=task.query,
        filtered_results=[
            SearchResult(
                title="Snippet source",
                url="https://youtube.com/watch?v=abc",
                snippet="A weak but useful fallback snippet.",
                provider="unit",
                score=0.4,
            )
        ],
        retrieval_status="failed",
        configurable=configurable,
        config=config,
        store=store,
        retrieval_broker_trace=None,
        source_constraint_metadata={},
        round_number=1,
    )

    rows = store.search_by_task(task.task_id)
    assert written == 0
    assert len(rows) == 1
    assert rows[0]["selected_stage"] == "snippet_fallback"
    assert rows[0]["metadata"]["evidence_source"] == "search_snippet"
    assert rows[0]["metadata"]["evidence_level"] == 1
    assert rows[0]["metadata"]["claim_bindable"] is False
    assert rows[0]["metadata"]["is_snippet_fallback"] is True


def test_no_snippet_means_drop_on_fetch_failure(tmp_path, monkeypatch):
    class FailingPipeline:
        def ingest_candidate(self, candidate, *, store, source_family=None):
            return IngestionResult(
                document=None,
                chunks=[],
                error="timeout",
                metadata={"fetch_trace": {"failure_reason": "direct:timeout"}},
            )

    monkeypatch.setattr(
        "open_deep_research.deep_researcher._build_document_ingestion_pipeline",
        lambda configurable: FailingPipeline(),
    )
    config = {
        "configurable": {
            "thread_id": "run-snippet-drop",
            "evidence_store_path": str(tmp_path / "evidence.db"),
            "max_documents_to_fetch_per_task": 1,
            "snippet_fallback_enabled": True,
        }
    }
    configurable = Configuration.from_runnable_config(config)
    store = EvidenceStore(configurable.evidence_store_path)
    task = ResearchTask(
        task_id="T_SNIPPET_DROP",
        title="Snippet drop",
        task_type="research",
        objective="Verify no-snippet drop.",
        query="snippet drop",
        coverage_ids=["C1"],
    )

    _persist_fulltext_evidence(
        task=task,
        retrieval_query=task.query,
        filtered_results=[
            SearchResult(
                title="No snippet",
                url="https://example.com/fail",
                snippet="",
                provider="unit",
                score=0.2,
            )
        ],
        retrieval_status="failed",
        configurable=configurable,
        config=config,
        store=store,
        retrieval_broker_trace=None,
        source_constraint_metadata={},
        round_number=1,
    )

    rows = store.search_by_task(task.task_id)
    assert rows == []
