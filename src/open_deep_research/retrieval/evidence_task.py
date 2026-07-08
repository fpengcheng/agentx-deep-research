"""Evidence-centric retrieval-round decisions for DAG tasks."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

from open_deep_research.configuration import Configuration
from open_deep_research.dag.task_schema import ResearchTask
from open_deep_research.evidence.sufficiency import (
    SufficiencyResult,
    check_task_sufficiency,
)
from open_deep_research.retrieval.query_repair import (
    QueryRepairPlan,
    QueryRepairPlanner,
)


@dataclass
class EvidenceRoundDecision:
    """Decision after one evidence-centric retrieval round."""

    sufficiency: SufficiencyResult
    repair_plan: QueryRepairPlan | None
    should_continue: bool
    next_query: str | None
    stop_reason: str | None

    def to_round_metadata(self) -> dict[str, Any]:
        payload: dict[str, Any] = {"sufficiency": self.sufficiency.to_dict()}
        if self.repair_plan is not None:
            payload["query_repair"] = self.repair_plan.to_dict()
        return payload

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["sufficiency"] = self.sufficiency.to_dict()
        payload["repair_plan"] = (
            self.repair_plan.to_dict() if self.repair_plan is not None else None
        )
        return payload


def is_evidence_centric_task_enabled(
    *,
    configurable: Configuration,
    task: ResearchTask,
) -> bool:
    """Return whether a DAG task should use bounded full-text repair rounds."""

    return bool(
        configurable.enable_iterative_task_retrieval
        and configurable.enable_fulltext_ingestion
        and configurable.enable_chunk_level_evidence
        and task.task_type != "synthesis"
    )


def evidence_round_limit(
    *,
    configurable: Configuration,
    evidence_centric_enabled: bool,
    adaptive_enabled: bool,
) -> int:
    """Choose the retrieval-round budget for a task."""

    if evidence_centric_enabled:
        return max(1, configurable.max_retrieval_rounds)
    return configurable.max_task_search_rounds if adaptive_enabled else 1


def decide_evidence_round(
    *,
    task: ResearchTask,
    configurable: Configuration,
    evidence_rows: list[dict[str, Any]],
    current_query: str,
    attempted_queries: list[str],
    round_number: int,
    max_rounds: int,
    task_source_text: str = "",
    repair_planner: QueryRepairPlanner | None = None,
) -> EvidenceRoundDecision:
    """Judge one retrieval round and plan a bounded repair query when needed."""

    sufficiency = check_task_sufficiency(
        evidence_rows=evidence_rows,
        min_evidence_count=1,
        min_independent_documents=(
            configurable.min_independent_documents_for_high_risk
            if configurable.enable_evidence_sufficiency_judge
            else 1
        ),
        high_risk=task.priority == "high",
    )
    if sufficiency.label == "sufficient":
        return EvidenceRoundDecision(
            sufficiency=sufficiency,
            repair_plan=None,
            should_continue=False,
            next_query=None,
            stop_reason="evidence_sufficient",
        )
    if round_number >= max_rounds:
        return EvidenceRoundDecision(
            sufficiency=sufficiency,
            repair_plan=None,
            should_continue=False,
            next_query=None,
            stop_reason="max_rounds_reached",
        )

    planner = repair_planner or QueryRepairPlanner()
    repair_plan = planner.plan(
        task=task,
        current_query=current_query,
        sufficiency=sufficiency,
        attempted_queries=attempted_queries,
        task_source_text=task_source_text,
    )
    if repair_plan.should_repair and repair_plan.query:
        return EvidenceRoundDecision(
            sufficiency=sufficiency,
            repair_plan=repair_plan,
            should_continue=True,
            next_query=repair_plan.query,
            stop_reason=None,
        )
    return EvidenceRoundDecision(
        sufficiency=sufficiency,
        repair_plan=repair_plan,
        should_continue=False,
        next_query=None,
        stop_reason="repair_query_unavailable",
    )
