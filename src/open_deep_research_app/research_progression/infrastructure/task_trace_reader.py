"""Task trace reader for research progression rerun analysis."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)


class TaskTraceReader:
    def read_task_traces(self, trace_dir: str) -> list[dict[str, Any]]:
        traces: list[dict[str, Any]] = []
        trace_path = Path(trace_dir)
        if not trace_path.exists():
            logger.warning("task_trace_dir_not_found", extra={"trace_dir": trace_dir})
            return traces

        try:
            dag_exec_path = trace_path / "dag_execution_trace.json"
            if dag_exec_path.exists():
                content = dag_exec_path.read_text(encoding="utf-8")
                dag_trace = json.loads(content)
                tasks = dag_trace.get("tasks", []) if isinstance(dag_trace, dict) else []
                traces.extend(tasks)
        except Exception:
            logger.exception("failed_to_read_dag_execution_trace")

        try:
            manifest_path = trace_path / "run_manifest.json"
            if manifest_path.exists():
                content = manifest_path.read_text(encoding="utf-8")
                manifest = json.loads(content)
                if isinstance(manifest, dict):
                    traces.append({"type": "run_manifest", "data": manifest})
        except Exception:
            logger.exception("failed_to_read_run_manifest")

        return traces

    def get_task_ids(self, trace_dir: str) -> list[str]:
        traces = self.read_task_traces(trace_dir)
        task_ids: list[str] = []
        for t in traces:
            tid = t.get("task_id") or t.get("id") or ""
            if tid and isinstance(tid, str):
                task_ids.append(tid)
        return task_ids

    def get_task_statuses(
        self, trace_dir: str
    ) -> dict[str, str]:
        traces = self.read_task_traces(trace_dir)
        statuses: dict[str, str] = {}
        for t in traces:
            tid = t.get("task_id") or t.get("id") or ""
            status = t.get("status", "unknown")
            if tid and isinstance(tid, str):
                statuses[tid] = status
        return statuses
