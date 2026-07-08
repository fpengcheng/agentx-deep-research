from open_deep_research.dag.task_schema import ResearchTask
from open_deep_research.evidence import SufficiencyResult
from open_deep_research.retrieval import QueryRepairPlanner


def test_query_repair_planner_adds_source_hints_and_avoids_duplicate_query():
    task = ResearchTask(
        task_id="T_REPAIR",
        title="Journal-only task",
        task_type="literature_review",
        objective="Find peer reviewed evidence about RAG support rates.",
        query="RAG support rates",
        coverage_ids=["COV_SUPPORT"],
        preferred_source_families=["academic"],
    )
    sufficiency = SufficiencyResult(
        label="weak",
        reason="Only 1 independent document; requires 2.",
        evidence_count=1,
        independent_document_count=1,
    )

    plan = QueryRepairPlanner().plan(
        task=task,
        current_query=task.query,
        sufficiency=sufficiency,
        attempted_queries=[task.query],
        task_source_text="Only cite peer-reviewed journal articles.",
    )

    assert plan.should_repair is True
    assert plan.query
    assert "peer-reviewed journal article" in plan.query
    assert "DOI" in plan.query
    assert plan.gap_label == "weak"
