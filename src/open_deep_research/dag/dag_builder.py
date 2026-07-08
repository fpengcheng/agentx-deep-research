"""Validation and runtime conversion for research DAG plans."""

from __future__ import annotations

from collections import defaultdict, deque

from open_deep_research.coverage.schemas import CoveragePlan, CoveragePriority
from open_deep_research.dag.task_schema import DAGPlan, ResearchTask
from open_deep_research.retrieval.schemas import (
    SourceFamily,
    normalize_source_family_labels,
)


class DAGBuilder:
    """Validate planner output and convert it into runtime tasks."""

    def __init__(self, *, max_tasks: int = 8, max_retries: int = 2):
        self.max_tasks = max_tasks
        self.max_retries = max_retries

    def build_runtime_tasks(
        self,
        dag_plan: DAGPlan,
        coverage_plan: CoveragePlan | None = None,
    ) -> list[ResearchTask]:
        """Validate the DAG and return runtime task objects."""

        self.validate(dag_plan, coverage_plan=coverage_plan)
        runtime_tasks: list[ResearchTask] = []
        for task in dag_plan.tasks:
            runtime_tasks.append(
                ResearchTask(
                    task_id=task.task_id,
                    title=task.title,
                    task_type=task.task_type.value,
                    objective=task.objective,
                    query=task.query,
                    dependencies=list(task.dependencies),
                    dependency_reason=task.dependency_reason,
                    expected_output=task.expected_output.model_dump(),
                    priority=task.priority.value,
                    coverage_ids=list(task.coverage_ids),
                    preferred_source_families=self._normalize_task_source_families(
                        task.preferred_source_families
                    ),
                    max_retries=self.max_retries,
                )
            )
        return runtime_tasks

    def validate(
        self,
        dag_plan: DAGPlan,
        coverage_plan: CoveragePlan | None = None,
    ) -> None:
        """Validate task ids, dependencies, required nodes, and cycles."""

        tasks = dag_plan.tasks
        if not tasks:
            raise ValueError("DAG plan must include at least one task.")
        if len(tasks) > self.max_tasks:
            raise ValueError(
                f"DAG plan contains {len(tasks)} tasks, exceeding max of {self.max_tasks}."
            )

        task_ids = [task.task_id for task in tasks]
        if len(task_ids) != len(set(task_ids)):
            raise ValueError("DAG plan contains duplicate task ids.")

        task_map = {task.task_id: task for task in tasks}
        if "T_SYN" not in task_map:
            raise ValueError("DAG plan must include a T_SYN synthesis task.")

        allowed_prefixes = {"T"}
        for task in tasks:
            if not task.task_id or not any(
                task.task_id.startswith(prefix) for prefix in allowed_prefixes
            ):
                raise ValueError(
                    f"Invalid task id '{task.task_id}'. Expected identifiers like T1 or T_SYN."
                )
            for dependency in task.dependencies:
                if dependency not in task_map:
                    raise ValueError(
                        f"Task '{task.task_id}' depends on unknown task '{dependency}'."
                    )
                if dependency == task.task_id:
                    raise ValueError(
                        f"Task '{task.task_id}' cannot depend on itself."
                    )
            if task.task_type.value != "synthesis":
                self._validate_task_source_families(
                    task.task_id,
                    self._normalize_task_source_families(
                        task.preferred_source_families
                    ),
                )

        if not any(
            task.task_type.value == "research" and not task.dependencies for task in tasks
        ):
            raise ValueError(
                "DAG plan must include at least one dependency-free research task."
            )

        synthesis_task = task_map["T_SYN"]
        if synthesis_task.task_type.value != "synthesis":
            raise ValueError("T_SYN must have task_type='synthesis'.")
        if not synthesis_task.dependencies:
            raise ValueError("T_SYN must depend on at least one upstream task.")

        if coverage_plan is not None:
            self._validate_coverage_bindings(dag_plan, coverage_plan)

        self._validate_acyclic(tasks)

    def _validate_coverage_bindings(
        self,
        dag_plan: DAGPlan,
        coverage_plan: CoveragePlan,
    ) -> None:
        """Validate coverage ids and high-priority coverage assignment."""

        valid_coverage_ids = {
            item.coverage_id for item in coverage_plan.coverage_items
        }
        high_priority_ids = {
            item.coverage_id
            for item in coverage_plan.coverage_items
            if item.priority == CoveragePriority.HIGH
        }
        assigned_high_priority_ids: set[str] = set()
        for task in dag_plan.tasks:
            if not task.coverage_ids:
                raise ValueError(f"Task '{task.task_id}' has no coverage_ids.")
            unknown_ids = set(task.coverage_ids) - valid_coverage_ids
            if unknown_ids:
                raise ValueError(
                    f"Task '{task.task_id}' references unknown coverage ids: "
                    + ", ".join(sorted(unknown_ids))
                )
            assigned_high_priority_ids.update(set(task.coverage_ids) & high_priority_ids)

        missing_high_priority = high_priority_ids - assigned_high_priority_ids
        if missing_high_priority:
            raise ValueError(
                "High-priority coverage items are not assigned to any DAG task: "
                + ", ".join(sorted(missing_high_priority))
            )

        synthesis_task = {task.task_id: task for task in dag_plan.tasks}["T_SYN"]
        synthesis_missing = high_priority_ids - set(synthesis_task.coverage_ids)
        if synthesis_missing:
            raise ValueError(
                "T_SYN must cover all high-priority coverage items: "
                + ", ".join(sorted(synthesis_missing))
            )

    def build_runtime_tasks_from_plans(
        self,
        task_plans: list,
    ) -> list[ResearchTask]:
        """Convert fallback/ad-hoc DAGTaskPlan objects to runtime tasks without full validation."""
        runtime_tasks: list[ResearchTask] = []
        for task in task_plans:
            task_type_val = (
                task.task_type.value if hasattr(task.task_type, "value") else str(task.task_type)
            )
            priority_val = (
                task.priority.value if hasattr(task.priority, "value") else str(task.priority)
            )
            runtime_tasks.append(
                ResearchTask(
                    task_id=task.task_id,
                    title=task.title,
                    task_type=task_type_val,
                    objective=task.objective,
                    query=task.query,
                    dependencies=list(task.dependencies),
                    dependency_reason=task.dependency_reason,
                    expected_output=(
                        task.expected_output.model_dump()
                        if hasattr(task.expected_output, "model_dump")
                        else (task.expected_output or {})
                    ),
                    priority=priority_val,
                    coverage_ids=list(task.coverage_ids),
                    preferred_source_families=self._normalize_task_source_families(
                        task.preferred_source_families
                    ),
                    max_retries=self.max_retries,
                )
            )
        return runtime_tasks

    def validate_dynamic_runtime_tasks(
        self,
        *,
        existing_tasks: list[ResearchTask],
        new_tasks: list[ResearchTask],
        valid_coverage_ids: set[str] | None = None,
        max_total_tasks: int | None = None,
        max_dynamic_tasks: int | None = None,
    ) -> dict[str, object]:
        """Validate runtime dynamic task additions without requiring a new DAGPlan."""

        errors: list[str] = []
        warnings: list[str] = []
        existing_ids = {task.task_id for task in existing_tasks}
        new_ids = [task.task_id for task in new_tasks]
        all_ids = existing_ids | set(new_ids)

        if len(new_ids) != len(set(new_ids)):
            errors.append("duplicate dynamic task ids")
        duplicated_existing = sorted(set(new_ids) & existing_ids)
        if duplicated_existing:
            errors.append("dynamic task ids already exist: " + ", ".join(duplicated_existing))
        if max_dynamic_tasks is not None and len(new_tasks) > max_dynamic_tasks:
            errors.append(
                f"dynamic task count {len(new_tasks)} exceeds max_total_dynamic_tasks {max_dynamic_tasks}"
            )
        total_task_count = len(existing_tasks) + len(new_tasks)
        if max_total_tasks is not None and total_task_count > max_total_tasks:
            errors.append(
                f"total task count {total_task_count} exceeds max_total_tasks {max_total_tasks}"
            )

        invalid_dependencies: list[str] = []
        invalid_coverage_ids: list[str] = []
        for task in new_tasks:
            if not task.task_id.startswith("T_GAP_"):
                errors.append(f"dynamic task '{task.task_id}' must use T_GAP_xxx id")
            if task.task_type != "gap_repair":
                errors.append(f"dynamic task '{task.task_id}' must have task_type='gap_repair'")
            if not task.title.strip():
                errors.append(f"dynamic task '{task.task_id}' has empty title")
            if not task.objective.strip():
                errors.append(f"dynamic task '{task.task_id}' has empty objective")
            if not task.query.strip():
                errors.append(f"dynamic task '{task.task_id}' has empty query")
            if not task.coverage_ids:
                errors.append(f"dynamic task '{task.task_id}' has no coverage_ids")
            if not task.preferred_source_families:
                errors.append(f"dynamic task '{task.task_id}' has no preferred_source_families")
            if not task.parent_task_ids:
                errors.append(f"dynamic task '{task.task_id}' has no parent_task_ids")
            if not task.triggered_by:
                errors.append(f"dynamic task '{task.task_id}' has no triggered_by")
            if not task.dynamic_revision_id:
                errors.append(f"dynamic task '{task.task_id}' has no dynamic_revision_id")
            for dependency in task.dependencies:
                if dependency not in all_ids:
                    invalid_dependencies.append(f"{task.task_id}->{dependency}")
            if valid_coverage_ids is not None:
                unknown = sorted(set(task.coverage_ids) - valid_coverage_ids)
                invalid_coverage_ids.extend(f"{task.task_id}:{coverage_id}" for coverage_id in unknown)
            task.preferred_source_families = self._normalize_task_source_families(
                task.preferred_source_families
            )
            self._validate_task_source_families(task.task_id, task.preferred_source_families, errors)

        if invalid_dependencies:
            errors.append("invalid dependencies: " + ", ".join(invalid_dependencies))
        if invalid_coverage_ids:
            errors.append("invalid coverage ids: " + ", ".join(invalid_coverage_ids))

        cycle_detected = self._runtime_tasks_have_cycle([*existing_tasks, *new_tasks])
        if cycle_detected:
            errors.append("dynamic revision creates a cycle")

        return {
            "ok": not errors,
            "cycle_detected": cycle_detected,
            "duplicate_task": bool(duplicated_existing) or len(new_ids) != len(set(new_ids)),
            "invalid_dependencies": invalid_dependencies,
            "invalid_coverage_ids": invalid_coverage_ids,
            "budget_allowed": not any("exceeds" in error for error in errors),
            "errors": errors,
            "warnings": warnings,
        }

    def _validate_acyclic(self, tasks) -> None:
        """Use Kahn's algorithm to detect cycles."""

        indegree = {task.task_id: len(task.dependencies) for task in tasks}
        edges: dict[str, list[str]] = defaultdict(list)
        for task in tasks:
            for dependency in task.dependencies:
                edges[dependency].append(task.task_id)

        queue = deque(task_id for task_id, degree in indegree.items() if degree == 0)
        visited = 0

        while queue:
            current = queue.popleft()
            visited += 1
            for child in edges[current]:
                indegree[child] -= 1
                if indegree[child] == 0:
                    queue.append(child)

        if visited != len(tasks):
            raise ValueError("DAG plan contains a cycle.")

    def _validate_task_source_families(
        self,
        task_id: str,
        source_families: list[str],
        errors: list[str] | None = None,
    ) -> None:
        valid_source_families = {family.value for family in SourceFamily}
        invalid = sorted(set(source_families) - valid_source_families)
        if not invalid:
            return
        message = (
            f"Task '{task_id}' references invalid source families: "
            + ", ".join(invalid)
        )
        if errors is not None:
            errors.append(message)
            return
        raise ValueError(message)

    def _normalize_task_source_families(self, source_families: list[str]) -> list[str]:
        return normalize_source_family_labels(
            source_families,
            preserve_internal=True,
        )

    def _runtime_tasks_have_cycle(self, tasks: list[ResearchTask]) -> bool:
        task_ids = {task.task_id for task in tasks}
        indegree = {task.task_id: 0 for task in tasks}
        edges: dict[str, list[str]] = defaultdict(list)
        for task in tasks:
            for dependency in task.dependencies:
                if dependency not in task_ids:
                    continue
                edges[dependency].append(task.task_id)
                indegree[task.task_id] += 1

        queue = deque(task_id for task_id, degree in indegree.items() if degree == 0)
        visited = 0
        while queue:
            current = queue.popleft()
            visited += 1
            for child in edges[current]:
                indegree[child] -= 1
                if indegree[child] == 0:
                    queue.append(child)
        return visited != len(tasks)
