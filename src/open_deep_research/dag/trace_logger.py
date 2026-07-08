"""Trace logging utilities for DAG execution observability."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any


class DAGTraceLogger:
    """Persist plan, task transition, and execution summary artifacts."""

    def __init__(self, trace_dir: str):
        self.trace_dir = Path(trace_dir)
        self.trace_dir.mkdir(parents=True, exist_ok=True)
        self._task_trace_events: list[dict[str, Any]] = []

    def write_plan(self, dag_plan: dict[str, Any]) -> Path:
        """Write canonical DAG plan artifacts."""

        path = self.trace_dir / "dag_plan.json"
        path.write_text(json.dumps(dag_plan, ensure_ascii=False, indent=2), encoding="utf-8")
        task_plan_path = self.trace_dir / "task_plan.json"
        task_plan_path.write_text(
            json.dumps(dag_plan, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return path

    def log_transition(
        self,
        *,
        plan_id: str,
        task_id: str,
        task_type: str,
        old_state: str,
        new_state: str,
        dependencies: list[str],
        retry_count: int,
        message: str,
        coverage_ids: list[str] | None = None,
        latency_seconds: float | None = None,
        source_families: list[str] | None = None,
        retrieval_status: str | None = None,
        memory_recall_status: str | None = None,
    ) -> None:
        """Record a task state transition event."""

        event = {
            "timestamp": datetime.now().astimezone().isoformat(timespec="seconds"),
            "plan_id": plan_id,
            "task_id": task_id,
            "task_type": task_type,
            "coverage_ids": coverage_ids or [],
            "old_state": old_state,
            "new_state": new_state,
            "dependencies": dependencies,
            "retry_count": retry_count,
            "message": message,
        }
        if latency_seconds is not None:
            event["latency_seconds"] = round(latency_seconds, 3)
        if source_families is not None:
            event["source_families"] = source_families
        if retrieval_status is not None:
            event["retrieval_status"] = retrieval_status
        if memory_recall_status is not None:
            event["memory_recall_status"] = memory_recall_status
        self._task_trace_events.append(event)

    def write_task_trace(self) -> Path:
        """Persist the task transition trace."""

        path = self.trace_dir / "dag_task_trace.json"
        path.write_text(
            json.dumps(self._task_trace_events, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return path

    def write_execution_summary(self, summary: dict[str, Any]) -> Path:
        """Persist the aggregate execution summary."""

        path = self.trace_dir / "dag_execution_summary.json"
        path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
        return path

    def write_budget_trace(self, budget_trace: dict[str, Any]) -> Path:
        """Persist execution budget policy and observed usage."""

        path = self.trace_dir / "budget_trace.json"
        path.write_text(
            json.dumps(budget_trace, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return path

    def write_issues(self, issues: list[dict[str, Any]]) -> Path:
        """Persist encountered implementation/runtime issues."""

        path = self.trace_dir / "dag_issues.json"
        path.write_text(json.dumps(issues, ensure_ascii=False, indent=2), encoding="utf-8")
        return path
