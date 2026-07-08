"""Dependency-aware async DAG executor for research tasks."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable
from datetime import datetime

from open_deep_research.dag.result_aggregator import format_parent_context
from open_deep_research.dag.task_schema import ResearchTask, TaskOutput, TaskPriority, TaskState
from open_deep_research.dag.trace_logger import DAGTraceLogger

TaskRunner = Callable[[ResearchTask, dict[str, TaskOutput]], Awaitable[TaskOutput]]


class AsyncDAGExecutor:
    """Execute static DAG tasks with bounded concurrency and retry/degrade semantics."""

    def __init__(
        self,
        *,
        plan_id: str,
        tasks: list[ResearchTask],
        runner: TaskRunner,
        max_concurrency: int,
        global_timeout: int,
        trace_logger: DAGTraceLogger,
        issues: list[dict[str, object]] | None = None,
        completed_parent_outputs: dict[str, TaskOutput] | None = None,
    ):
        self.plan_id = plan_id
        self.tasks = tasks
        self.runner = runner
        self.max_concurrency = max(1, max_concurrency)
        self.global_timeout = max(1, global_timeout)
        self.trace_logger = trace_logger
        self.issues = issues if issues is not None else []
        self.task_map = {task.task_id: task for task in tasks}
        self.completed_parent_outputs = completed_parent_outputs or {}

    async def execute(self) -> list[ResearchTask]:
        """Execute the DAG until all tasks reach a terminal state."""

        started_at = time.monotonic()
        while not self._all_done():
            if time.monotonic() - started_at > self.global_timeout:
                self._force_synthesis_timeout()
                break

            self._update_ready_tasks()
            ready_tasks = self._get_ready_tasks()
            if not ready_tasks:
                if self._has_unrecoverable_blocked_tasks():
                    self._mark_blocked_tasks_skipped()
                    continue
                await asyncio.sleep(0.05)
                continue

            batch = ready_tasks[: self.max_concurrency]
            await asyncio.gather(*(self._execute_task(task) for task in batch))

        return self.tasks

    def _all_done(self) -> bool:
        terminal_states = {
            TaskState.SUCCESS,
            TaskState.DEGRADED,
            TaskState.SKIPPED,
            TaskState.FORCED_SYNTHESIS,
        }
        return all(task.state in terminal_states for task in self.tasks)

    def _update_ready_tasks(self) -> None:
        for task in self.tasks:
            if task.state != TaskState.PENDING:
                continue
            dependency_states = [
                self._dependency_state(dependency) for dependency in task.dependencies
            ]
            if all(
                state
                in {
                    TaskState.SUCCESS,
                    TaskState.DEGRADED,
                    TaskState.FORCED_SYNTHESIS,
                }
                for state in dependency_states
            ):
                self._transition(task, TaskState.READY, "dependencies satisfied")

    def _get_ready_tasks(self) -> list[ResearchTask]:
        priority_rank = {
            TaskPriority.HIGH.value: 0,
            TaskPriority.MEDIUM.value: 1,
            TaskPriority.LOW.value: 2,
        }
        return sorted(
            [task for task in self.tasks if task.state == TaskState.READY],
            key=lambda task: (priority_rank.get(task.priority, 1), task.task_id),
        )

    async def _execute_task(self, task: ResearchTask) -> None:
        parent_outputs = {
            dependency: self.task_map[dependency].result
            for dependency in task.dependencies
            if dependency in self.task_map and self.task_map[dependency].result is not None
        }
        parent_outputs.update(
            {
                dependency: output
                for dependency, output in self.completed_parent_outputs.items()
                if dependency in task.dependencies
            }
        )
        task.parent_context = format_parent_context(parent_outputs)
        self._transition(task, TaskState.RUNNING, "task execution started")
        task.started_at = datetime.now().astimezone()
        start_time = time.monotonic()

        try:
            if task.task_type == "synthesis":
                task.result = self._run_synthesis_task(task)
                task.finished_at = datetime.now().astimezone()
                self._transition(
                    task,
                    TaskState.SUCCESS,
                    "synthesis task completed",
                    latency_seconds=time.monotonic() - start_time,
                )
                return

            output = await self.runner(task, parent_outputs)
            task.result = output
            task.error = None
            task.finished_at = datetime.now().astimezone()
            self._transition(
                task,
                TaskState.SUCCESS,
                "research task completed",
                latency_seconds=time.monotonic() - start_time,
            )
        except Exception as exc:
            task.error = str(exc)
            task.finished_at = datetime.now().astimezone()
            self._transition(
                task,
                TaskState.FAILED,
                f"task execution failed: {exc}",
                latency_seconds=time.monotonic() - start_time,
            )
            await self._handle_task_failure(task)

    async def _handle_task_failure(self, task: ResearchTask) -> None:
        if task.retry_count < task.max_retries:
            task.retry_count += 1
            self._transition(task, TaskState.RETRYING, "retry scheduled")
            self._transition(task, TaskState.READY, "retry ready")
            return

        degraded_output = TaskOutput(
            task_id=task.task_id,
            task_type=task.task_type,
            status=TaskState.DEGRADED.value,
            summary=(
                "This task failed after retries. A degraded summary was generated "
                "from the task objective, query, error message, and available parent context."
            ),
            key_findings=[],
            sources=[],
            raw_notes="",
            open_questions=[
                "The task could not complete reliable research due to execution failure."
            ],
            confidence="low",
            coverage_ids=list(task.coverage_ids),
            error=task.error,
            metadata={
                "objective": task.objective,
                "query": task.query,
                "parent_context": task.parent_context or "",
            },
        )
        task.result = degraded_output
        self._transition(task, TaskState.DEGRADED, "task degraded after retries")
        self.issues.append(
            {
                "task_id": task.task_id,
                "type": "task_degraded",
                "message": task.error or "Task degraded after retries.",
            }
        )

    def _run_synthesis_task(self, task: ResearchTask) -> TaskOutput:
        parent_outputs = [
            self.task_map[dependency].result
            for dependency in task.dependencies
            if self.task_map[dependency].result is not None
        ]
        key_findings = [
            finding
            for output in parent_outputs
            for finding in output.key_findings
        ]
        sources_by_url = {
            source.url: source
            for output in parent_outputs
            for source in output.sources
            if source.url
        }
        evidence_ids = list(
            dict.fromkeys(
                evidence_id
                for output in parent_outputs
                for evidence_id in output.evidence_ids
            )
        )
        raw_notes = "\n\n".join(
            output.raw_notes for output in parent_outputs if output.raw_notes
        )
        quality_rank = {"high": 3, "medium": 2, "low": 1, "none": 0}
        best_quality = max(
            (output.evidence_quality for output in parent_outputs),
            key=lambda quality: quality_rank.get(quality, 0),
            default="none",
        )
        aggregated_summary = "Aggregated DAG research results."
        if parent_outputs:
            aggregated_summary += " Included parent summaries: " + " ".join(
                output.summary for output in parent_outputs
            )
        return TaskOutput(
            task_id=task.task_id,
            task_type=task.task_type,
            status=TaskState.SUCCESS.value,
            summary=aggregated_summary,
            key_findings=key_findings,
            sources=list(sources_by_url.values()),
            raw_notes=raw_notes,
            open_questions=[],
            confidence="medium",
            retrieval_status="not_applicable",
            search_provider="internal_synthesis",
            source_count=len(sources_by_url),
            effective_source_count=len(sources_by_url),
            evidence_ids=evidence_ids,
            coverage_ids=list(task.coverage_ids),
            evidence_quality=best_quality,
            metadata={
                "included_tasks": task.dependencies,
                "parent_task_count": len(parent_outputs),
            },
        )

    def _has_unrecoverable_blocked_tasks(self) -> bool:
        terminal_failure_states = {TaskState.SKIPPED}
        for task in self.tasks:
            if task.state != TaskState.PENDING:
                continue
            dependency_states = [
                self._dependency_state(dependency) for dependency in task.dependencies
            ]
            if dependency_states and any(state in terminal_failure_states for state in dependency_states):
                return True
        return False

    def _mark_blocked_tasks_skipped(self) -> None:
        for task in self.tasks:
            if task.state != TaskState.PENDING:
                continue
            dependency_states = [
                self._dependency_state(dependency) for dependency in task.dependencies
            ]
            if dependency_states and any(state == TaskState.SKIPPED for state in dependency_states):
                self._transition(task, TaskState.SKIPPED, "skipped due to blocked dependency")

    def _force_synthesis_timeout(self) -> None:
        for task in self.tasks:
            if task.state in {
                TaskState.SUCCESS,
                TaskState.DEGRADED,
                TaskState.SKIPPED,
                TaskState.FORCED_SYNTHESIS,
            }:
                continue
            if task.task_type == "synthesis":
                task.result = self._run_synthesis_task(task)
                self._transition(
                    task,
                    TaskState.FORCED_SYNTHESIS,
                    "global timeout triggered forced synthesis",
                )
            else:
                self._transition(task, TaskState.SKIPPED, "global timeout skipped task")

    def _transition(
        self,
        task: ResearchTask,
        new_state: TaskState,
        message: str,
        *,
        latency_seconds: float | None = None,
    ) -> None:
        old_state = task.state
        task.state = new_state
        source_families, memory_recall_status = self._task_retrieval_trace_fields(task)
        self.trace_logger.log_transition(
            plan_id=self.plan_id,
            task_id=task.task_id,
            task_type=task.task_type,
            coverage_ids=task.coverage_ids,
            old_state=old_state.value,
            new_state=new_state.value,
            dependencies=task.dependencies,
            retry_count=task.retry_count,
            message=message,
            latency_seconds=latency_seconds,
            source_families=source_families,
            retrieval_status=task.result.retrieval_status if task.result else None,
            memory_recall_status=memory_recall_status,
        )

    def _dependency_state(self, dependency: str) -> TaskState:
        if dependency in self.task_map:
            return self.task_map[dependency].state
        if dependency in self.completed_parent_outputs:
            return TaskState.SUCCESS
        return TaskState.SKIPPED

    def _task_retrieval_trace_fields(
        self,
        task: ResearchTask,
    ) -> tuple[list[str] | None, str | None]:
        if not task.result:
            return None, None
        retrieval_trace = task.result.metadata.get("retrieval_broker_trace")
        if not isinstance(retrieval_trace, dict):
            return None, None

        source_families = retrieval_trace.get("actual_source_families")
        if not source_families:
            source_families = retrieval_trace.get("preferred_source_families")
        if not isinstance(source_families, list):
            source_families = None

        memory_recall = retrieval_trace.get("memory_recall")
        memory_recall_status = None
        if isinstance(memory_recall, dict):
            status = memory_recall.get("recall_status")
            if isinstance(status, str):
                memory_recall_status = status
        return source_families, memory_recall_status
