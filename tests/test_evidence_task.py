from open_deep_research.configuration import Configuration
from open_deep_research.dag import ResearchTask
from open_deep_research.retrieval import (
    decide_evidence_round,
    evidence_round_limit,
    is_evidence_centric_task_enabled,
)


def _task(**overrides) -> ResearchTask:
    values = {
        "task_id": "T_EVIDENCE",
        "title": "Evidence task",
        "task_type": "research",
        "objective": "Verify evidence-centric RAG behavior.",
        "query": "evidence centric RAG",
        "priority": "high",
        "coverage_ids": ["COV_A"],
    }
    values.update(overrides)
    return ResearchTask(**values)


def _row(*, evidence_id: int, document_id: str, chunk_id: str) -> dict:
    return {
        "id": evidence_id,
        "title": f"Document {document_id}",
        "source_url": f"https://example.com/{document_id}",
        "chunk_text": "Evidence-centric retrieval improves traceability.",
        "metadata": {
            "document_id": document_id,
            "chunk_id": chunk_id,
            "source_constraint_score": 1.0,
        },
    }


def _config(**overrides) -> Configuration:
    payload = {
        "rag_profile": "dag_fulltext",
        "enable_iterative_task_retrieval": True,
        "enable_evidence_sufficiency_judge": True,
        "min_independent_documents_for_high_risk": 2,
        "max_retrieval_rounds": 3,
    }
    payload.update(overrides)
    return Configuration.from_runnable_config({"configurable": payload})


def test_evidence_centric_task_enablement_and_round_limit():
    configurable = _config()
    task = _task()

    assert is_evidence_centric_task_enabled(
        configurable=configurable,
        task=task,
    )
    assert evidence_round_limit(
        configurable=configurable,
        evidence_centric_enabled=True,
        adaptive_enabled=False,
    ) == 3
    assert not is_evidence_centric_task_enabled(
        configurable=configurable,
        task=_task(task_type="synthesis"),
    )


def test_evidence_round_repairs_weak_independence_with_source_hints():
    task = _task()

    decision = decide_evidence_round(
        task=task,
        configurable=_config(),
        evidence_rows=[_row(evidence_id=1, document_id="DOC_1", chunk_id="CHUNK_1")],
        current_query=task.query,
        attempted_queries=[task.query],
        round_number=1,
        max_rounds=3,
        task_source_text="Use only peer-reviewed journal articles.",
    )

    assert decision.sufficiency.label == "weak"
    assert decision.should_continue is True
    assert decision.next_query
    assert "DOI" in decision.next_query
    assert decision.repair_plan is not None
    assert decision.to_round_metadata()["query_repair"]["should_repair"] is True


def test_evidence_round_stops_when_sufficient_or_budget_exhausted():
    task = _task()
    rows = [
        _row(evidence_id=1, document_id="DOC_1", chunk_id="CHUNK_1"),
        _row(evidence_id=2, document_id="DOC_2", chunk_id="CHUNK_2"),
    ]

    sufficient = decide_evidence_round(
        task=task,
        configurable=_config(),
        evidence_rows=rows,
        current_query=task.query,
        attempted_queries=[task.query],
        round_number=1,
        max_rounds=3,
    )
    exhausted = decide_evidence_round(
        task=task,
        configurable=_config(),
        evidence_rows=rows[:1],
        current_query=task.query,
        attempted_queries=[task.query],
        round_number=3,
        max_rounds=3,
    )

    assert sufficient.sufficiency.label == "sufficient"
    assert sufficient.should_continue is False
    assert sufficient.stop_reason == "evidence_sufficient"
    assert exhausted.sufficiency.label == "weak"
    assert exhausted.should_continue is False
    assert exhausted.stop_reason == "max_rounds_reached"
