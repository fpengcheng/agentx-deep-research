"""Deterministic P0 dynamic DAG revision planner."""

from __future__ import annotations

from open_deep_research.configuration import Configuration
from open_deep_research.coverage.schemas import CoveragePlan
from open_deep_research.dag.task_schema import ResearchTask
from open_deep_research.dynamic_dag.schemas import (
    DAGRevision,
    DynamicDAGAction,
    DynamicDAGActionType,
    RepairPolicyOutput,
    TaskDependency,
    next_revision_id,
    utc_now,
)


def generate_targeted_repair_revision(
    *,
    revision_number: int,
    parent_revision_id: str,
    policy_output: RepairPolicyOutput,
    coverage_plan: CoveragePlan,
    configurable: Configuration,
    existing_task_ids: set[str],
) -> tuple[DAGRevision, list[TaskDependency]]:
    revision_id = next_revision_id(revision_number)
    coverage_items = {item.coverage_id: item for item in coverage_plan.coverage_items}
    new_tasks: list[ResearchTask] = []
    edges: list[TaskDependency] = []
    task_index = 1
    for event in policy_output.selected_events:
        for coverage_id in event.affected_coverage_ids:
            coverage_item = coverage_items.get(coverage_id)
            if coverage_item is None:
                continue
            task_id = _next_gap_task_id(existing_task_ids, task_index)
            task_index += 1
            existing_task_ids.add(task_id)
            parent_task_ids = event.affected_task_ids or list(coverage_item.assigned_task_ids)
            if not parent_task_ids:
                parent_task_ids = ["T_SYN"] if "T_SYN" in existing_task_ids else []
            source_families = _source_families_for_repair(
                coverage_item.required_source_families,
                configurable.gap_repair_source_families,
                event.metadata,
            )
            task = ResearchTask(
                task_id=task_id,
                title=f"Gap repair for {coverage_id}",
                task_type="gap_repair",
                objective=(
                    f"Find additional high-quality evidence for coverage item {coverage_id}: "
                    f"{coverage_item.description}"
                ),
                query=" ".join(
                    [
                        coverage_item.description,
                        coverage_item.category,
                        str(event.reason),
                        "credible evidence sources",
                    ]
                ).strip(),
                dependencies=list(parent_task_ids),
                dependency_reason=f"Repair task depends on affected task(s): {', '.join(parent_task_ids)}",
                expected_output={
                    "summary": f"Additional evidence for {coverage_id}",
                    "must_include": [coverage_item.description],
                    "output_format": "gap_repair_evidence_summary",
                },
                priority="high",
                coverage_ids=[coverage_id],
                preferred_source_families=source_families,
                allow_memory_recall=True,
                allow_gap_repair=False,
                parent_task_ids=list(parent_task_ids),
                triggered_by=event.event_id,
                dynamic_revision_id=revision_id,
                metadata={
                    "dynamic_event_id": event.event_id,
                    "dynamic_event_type": event.event_type.value,
                    "repair_reason": event.reason,
                    "source_switch": "SOURCE_SWITCH" in policy_output.recommended_actions,
                },
            )
            new_tasks.append(task)
            for parent_task_id in parent_task_ids:
                edges.append(
                    TaskDependency(
                        source_task_id=parent_task_id,
                        target_task_id=task_id,
                        dependency_type="gap_repair_dependency",
                        weight=1.0,
                        reason=task.dependency_reason,
                    )
                )

    action = DynamicDAGAction(
        action_id=f"DYN_ACT_{revision_number:03d}",
        action_type=DynamicDAGActionType.ADD_TASK,
        reason=policy_output.reason,
        triggered_by="repair_policy",
        target_task_ids=[],
        affected_coverage_ids=list(
            dict.fromkeys(
                coverage_id
                for event in policy_output.selected_events
                for coverage_id in event.affected_coverage_ids
            )
        ),
        new_tasks=new_tasks,
        budget_impact={"new_task_count": len(new_tasks)},
        metadata={"recommended_actions": policy_output.recommended_actions},
    )
    revision = DAGRevision(
        revision_id=revision_id,
        parent_revision_id=parent_revision_id,
        trigger_events=policy_output.selected_events,
        actions=[action],
        reason=policy_output.reason,
        created_at=utc_now(),
        budget_impact={"new_task_count": len(new_tasks)},
    )
    return revision, edges


def _next_gap_task_id(existing_task_ids: set[str], task_index: int) -> str:
    index = task_index
    while True:
        task_id = f"T_GAP_{index:03d}"
        if task_id not in existing_task_ids:
            return task_id
        index += 1


def _source_families_for_repair(
    required_source_families: list[str],
    fallback_source_families: list[str],
    event_metadata: dict,
) -> list[str]:
    families = list(required_source_families or fallback_source_families or ["memory", "web"])
    if event_metadata.get("actual_source_families"):
        for family in event_metadata["actual_source_families"]:
            if family in families:
                families.remove(family)
                families.append(family)
    return list(dict.fromkeys(families))

