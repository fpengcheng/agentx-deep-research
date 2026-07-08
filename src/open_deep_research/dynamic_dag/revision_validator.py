"""Validation helpers for DynamicResearchDAG revisions."""

from __future__ import annotations

from open_deep_research.configuration import Configuration
from open_deep_research.coverage.schemas import CoveragePlan
from open_deep_research.dag import DAGBuilder
from open_deep_research.dag.task_schema import ResearchTask
from open_deep_research.dynamic_dag.schemas import DAGRevision


def validate_revision(
    *,
    revision: DAGRevision,
    existing_tasks: list[ResearchTask],
    coverage_plan: CoveragePlan,
    configurable: Configuration,
    dynamic_tasks_created: int,
) -> dict[str, object]:
    new_tasks = [
        task
        for action in revision.actions
        for task in action.new_tasks
    ]
    builder = DAGBuilder(
        max_tasks=configurable.max_total_tasks,
        max_retries=configurable.max_task_retries,
    )
    return builder.validate_dynamic_runtime_tasks(
        existing_tasks=existing_tasks,
        new_tasks=new_tasks,
        valid_coverage_ids={item.coverage_id for item in coverage_plan.coverage_items},
        max_total_tasks=configurable.max_total_tasks,
        max_dynamic_tasks=max(configurable.max_total_dynamic_tasks - dynamic_tasks_created, 0),
    )

