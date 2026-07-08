import json

from open_deep_research.configuration import Configuration
from open_deep_research.dag import ResearchTask
from open_deep_research.deep_researcher import _persist_fulltext_evidence
from open_deep_research.evidence import EvidenceStore
from open_deep_research.evidence.schema import SearchResult
from open_deep_research.ingestion import IngestionResult


def test_fetch_observability_writes_events_and_summary(tmp_path, monkeypatch):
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
            "thread_id": "run-fetch-observability",
            "evidence_store_path": str(tmp_path / "evidence.db"),
            "max_documents_to_fetch_per_task": 1,
            "snippet_fallback_enabled": True,
            "fetch_observability_enabled": True,
        }
    }
    configurable = Configuration.from_runnable_config(config)
    store = EvidenceStore(configurable.evidence_store_path)
    task = ResearchTask(
        task_id="T_FETCH_OBS",
        title="Fetch observability",
        task_type="research",
        objective="Verify fetch logs.",
        query="fetch logs",
        coverage_ids=["C1"],
    )

    _persist_fulltext_evidence(
        task=task,
        retrieval_query=task.query,
        filtered_results=[
            SearchResult(
                title="Snippet source",
                url="https://medium.com/example",
                snippet="fallback snippet",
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

    events_path = tmp_path / "fetch_events.jsonl"
    summary_path = tmp_path / "fetch_summary.json"

    assert events_path.exists()
    assert summary_path.exists()

    events = [
        json.loads(line)
        for line in events_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    summary = json.loads(summary_path.read_text(encoding="utf-8"))

    assert events[0]["event"] == "fetch_attempt"
    assert events[-1]["event"] == "fetch_result"
    assert events[-1]["fallback_next"] == "snippet_fallback"
    assert summary["total_urls"] == 1
    assert summary["snippet_fallback"] == 1
    assert summary["total_connect_timeout_ms"] == 1234


def test_fetch_observability_writes_empty_summary_when_no_candidates(tmp_path):
    config = {
        "configurable": {
            "thread_id": "run-fetch-observability-empty",
            "evidence_store_path": str(tmp_path / "evidence.db"),
            "fetch_observability_enabled": True,
        }
    }
    configurable = Configuration.from_runnable_config(config)
    store = EvidenceStore(configurable.evidence_store_path)
    task = ResearchTask(
        task_id="T_FETCH_EMPTY",
        title="Fetch empty",
        task_type="research",
        objective="Verify empty fetch summary.",
        query="fetch empty",
        coverage_ids=["C1"],
    )

    written = _persist_fulltext_evidence(
        task=task,
        retrieval_query=task.query,
        filtered_results=[],
        retrieval_status="failed",
        configurable=configurable,
        config=config,
        store=store,
        retrieval_broker_trace=None,
        source_constraint_metadata={},
        round_number=1,
    )

    summary_path = tmp_path / "fetch_summary.json"
    assert written == 0
    assert summary_path.exists()
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    assert summary["total_urls"] == 0
    assert summary["reason"] == "no_filtered_results"
