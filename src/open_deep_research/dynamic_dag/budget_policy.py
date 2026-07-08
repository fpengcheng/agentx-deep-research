"""Budget accounting for DynamicResearchDAG P0."""

from __future__ import annotations

from typing import Any

from open_deep_research.configuration import Configuration
from open_deep_research.dag.task_schema import ResearchTask
from open_deep_research.dynamic_dag.schemas import BudgetState


def build_budget_state(
    *,
    run_id: str,
    configurable: Configuration,
    existing_tasks: list[ResearchTask],
    revision_count: int,
    dynamic_tasks_created: int,
    queries_by_coverage: dict[str, int],
    new_evidence_by_coverage: dict[str, int],
) -> BudgetState:
    reasons: list[str] = []
    total_tasks = len(existing_tasks) + dynamic_tasks_created
    if revision_count >= configurable.max_dynamic_revisions:
        reasons.append("max_dynamic_revisions reached")
    if dynamic_tasks_created >= configurable.max_total_dynamic_tasks:
        reasons.append("max_total_dynamic_tasks reached")
    if total_tasks >= configurable.max_total_tasks:
        reasons.append("max_total_tasks reached")
    for coverage_id, count in queries_by_coverage.items():
        if count >= configurable.max_queries_per_coverage:
            reasons.append(f"max_queries_per_coverage reached for {coverage_id}")
    for coverage_id, count in new_evidence_by_coverage.items():
        if count >= configurable.max_new_evidence_per_coverage:
            reasons.append(f"max_new_evidence_per_coverage reached for {coverage_id}")
    return BudgetState(
        run_id=run_id,
        dynamic_revisions_used=revision_count,
        gap_repair_rounds_used=revision_count,
        dynamic_tasks_created=dynamic_tasks_created,
        total_tasks=total_tasks,
        queries_by_coverage=dict(queries_by_coverage),
        new_evidence_by_coverage=dict(new_evidence_by_coverage),
        budget_exhausted=bool(reasons),
        reasons=reasons,
    )


def budget_allows_coverage_repair(
    *,
    coverage_id: str,
    budget_state: BudgetState,
    configurable: Configuration,
) -> bool:
    if not configurable.dynamic_repair_require_budget:
        return True
    if budget_state.budget_exhausted:
        return False
    if budget_state.queries_by_coverage.get(coverage_id, 0) >= configurable.max_queries_per_coverage:
        return False
    if (
        budget_state.new_evidence_by_coverage.get(coverage_id, 0)
        >= configurable.max_new_evidence_per_coverage
    ):
        return False
    return True


def count_new_dynamic_evidence(
    evidence_rows: list[dict[str, Any]],
) -> dict[str, int]:
    counts: dict[str, int] = {}
    for row in evidence_rows:
        metadata = row.get("metadata") or {}
        if not metadata.get("repair_revision_id"):
            continue
        for coverage_id in metadata.get("coverage_ids", []):
            counts[str(coverage_id)] = counts.get(str(coverage_id), 0) + 1
    return counts

