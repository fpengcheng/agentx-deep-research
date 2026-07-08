"""Coverage validation and DAG binding helpers."""

from __future__ import annotations

from open_deep_research.coverage.schemas import CoveragePlan, CoveragePriority
from open_deep_research.dag.task_schema import DAGPlan


def validate_coverage_plan(coverage_plan: CoveragePlan) -> None:
    """Validate coverage ids, priorities, and required fields."""

    coverage_ids = [item.coverage_id for item in coverage_plan.coverage_items]
    if len(coverage_ids) != len(set(coverage_ids)):
        raise ValueError("Coverage plan contains duplicate coverage ids.")
    for item in coverage_plan.coverage_items:
        if not item.coverage_id.startswith("COV_"):
            raise ValueError(
                f"Invalid coverage id '{item.coverage_id}'. Expected COV_###."
            )
        if not item.description.strip():
            raise ValueError(f"Coverage item '{item.coverage_id}' has no description.")
        if not item.expected_evidence_type.strip():
            raise ValueError(
                f"Coverage item '{item.coverage_id}' has no expected evidence type."
            )
        if not item.required_source_families:
            raise ValueError(
                f"Coverage item '{item.coverage_id}' has no required source families."
            )


def attach_coverage_to_dag_plan(
    dag_plan: DAGPlan,
    coverage_plan: CoveragePlan,
) -> DAGPlan:
    """Ensure every DAG task and high-priority coverage item has a stable binding."""

    validate_coverage_plan(coverage_plan)
    coverage_ids = [item.coverage_id for item in coverage_plan.coverage_items]
    high_priority_ids = [
        item.coverage_id
        for item in coverage_plan.coverage_items
        if item.priority == CoveragePriority.HIGH
    ]
    non_synthesis_tasks = [
        task for task in dag_plan.tasks if task.task_type.value != "synthesis"
    ]
    assignable_tasks = non_synthesis_tasks or list(dag_plan.tasks)

    for index, task in enumerate(assignable_tasks):
        if not task.coverage_ids:
            task.coverage_ids = [coverage_ids[index % len(coverage_ids)]]

    synthesis_tasks = [task for task in dag_plan.tasks if task.task_type.value == "synthesis"]
    for synthesis_task in synthesis_tasks:
        synthesis_task.coverage_ids = list(dict.fromkeys([*synthesis_task.coverage_ids, *high_priority_ids]))

    assigned_by_coverage: dict[str, list[str]] = {coverage_id: [] for coverage_id in coverage_ids}
    source_families_by_coverage = {
        item.coverage_id: list(item.required_source_families)
        for item in coverage_plan.coverage_items
    }
    for task in dag_plan.tasks:
        for coverage_id in task.coverage_ids:
            if coverage_id in assigned_by_coverage:
                assigned_by_coverage[coverage_id].append(task.task_id)
                task.preferred_source_families = list(
                    dict.fromkeys(
                        [
                            *task.preferred_source_families,
                            *source_families_by_coverage.get(coverage_id, []),
                        ]
                    )
                )

    for index, coverage_id in enumerate(high_priority_ids):
        if assigned_by_coverage.get(coverage_id):
            continue
        target_task = assignable_tasks[index % len(assignable_tasks)]
        target_task.coverage_ids = list(
            dict.fromkeys([*target_task.coverage_ids, coverage_id])
        )
        assigned_by_coverage[coverage_id].append(target_task.task_id)

    for item in coverage_plan.coverage_items:
        item.assigned_task_ids = sorted(set(assigned_by_coverage.get(item.coverage_id, [])))

    return dag_plan
