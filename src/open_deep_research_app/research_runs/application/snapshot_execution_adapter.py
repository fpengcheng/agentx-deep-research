"""SnapshotAgentXExecutionAdapter — execute AgentX engine from a frozen snapshot."""

from __future__ import annotations

import json
import logging
import time
from pathlib import Path
from typing import Any

from langchain_core.runnables import RunnableConfig

from open_deep_research.configuration import Configuration
from open_deep_research.coverage.schemas import CoveragePlan
from open_deep_research.deep_researcher import generate_final_report_standalone
from open_deep_research.engine.research_engine import (
    AgentXResearchEngine,
)
from open_deep_research.state import SupervisorState
from open_deep_research_app.research_runs.domain.models import ResearchExecutionInput

logger = logging.getLogger(__name__)


class SnapshotAgentXExecutionAdapter:
    def __init__(self, *, workspace_root: str = "") -> None:
        self._workspace_root = workspace_root

    async def execute(
        self,
        *,
        execution_input: ResearchExecutionInput,
        config_builder: Any = None,
        event_sink: Any = None,
        cancellation_token: Any = None,
        retrieval_gateway: Any = None,
    ) -> dict[str, Any]:
        research_brief = execution_input.research_brief

        trace_dir = execution_input.trace_dir or ""
        artifact_dir = execution_input.artifact_dir or ""
        evidence_store_path = execution_input.evidence_store_path or ""

        if trace_dir:
            Path(trace_dir).mkdir(parents=True, exist_ok=True)
        if artifact_dir:
            Path(artifact_dir).mkdir(parents=True, exist_ok=True)

        sp = execution_input.source_policy
        allow_external = execution_input.allow_external_search
        retrieval_mode = getattr(sp, "retrieval_mode", None) if sp is not None else None
        if retrieval_mode == "workspace_only":
            allow_external = False

        configurable_dict: dict[str, Any] = {
            "run_id": execution_input.research_run_id,
            "thread_id": execution_input.research_run_id,
            "attempt_id": execution_input.attempt_id,
            "enable_dag_research_planning": True,
            "enable_coverage_planner": False,
            "evidence_store_path": evidence_store_path,
            "dag_trace_dir": trace_dir,
            "research_brief": research_brief,
            "allow_external_search": allow_external,
        }
        # Always propagate frozen_document_ids and source_mode for hybrid mode (Fix #11)
        if execution_input.frozen_document_ids:
            configurable_dict["frozen_document_ids"] = execution_input.frozen_document_ids
        if retrieval_mode:
            configurable_dict["source_mode"] = retrieval_mode

        if config_builder is not None and execution_input.snapshot_id:
            settings_config = config_builder.build(
                settings_version_id=execution_input.settings_version_id,
                execution_input=execution_input,
            )
            if isinstance(settings_config, dict):
                merged = settings_config.get("configurable", {})
                configurable_dict.update(merged)
        configurable_dict["run_id"] = execution_input.research_run_id
        configurable_dict["thread_id"] = execution_input.research_run_id
        configurable_dict["attempt_id"] = execution_input.attempt_id

        config = RunnableConfig(configurable=configurable_dict)
        configurable = Configuration.from_runnable_config(config)
        if retrieval_gateway is not None and hasattr(retrieval_gateway, "configure"):
            retrieval_gateway.configure(
                configurable=configurable,
                trace_dir=trace_dir,
            )

        coverage_plan_raw = execution_input.coverage_plan
        try:
            precomputed_coverage_plan = CoveragePlan(**coverage_plan_raw)
        except Exception as exc:
            raise ValueError(
                f"Invalid coverage plan in execution input: {exc}"
            ) from exc

        state: SupervisorState = {
            "research_brief": research_brief,
            "messages": [],
            "notes": [],
            "dag_enabled": True,
            "raw_notes": [],
        }

        # Construct workspace retrieval gateway
        # Use the gateway passed from execution_service (correct evidence_store_path),
        # or build one using the run-specific evidence_store_path.
        from open_deep_research_app.research_runs.infrastructure.retrieval_gateway import (
            SnapshotHybridRetrievalGateway,
        )

        if retrieval_gateway is not None:
            pass  # Use the gateway passed from execution_service
        else:
            # Build gateway with run-specific evidence store (Fix #1)
            from open_deep_research.evidence import EvidenceStore as _ES
            workspace_store = _ES(evidence_store_path) if evidence_store_path else None
            retrieval_mode_gateway = retrieval_mode or "hybrid"
            # Fix #8: always create gateway when there are frozen docs, external search, or workspace sources
            should_create_gateway = (
                execution_input.frozen_document_ids
                or allow_external
                or retrieval_mode == "workspace_only"
            )
            if should_create_gateway:
                retrieval_gateway = SnapshotHybridRetrievalGateway(
                    workspace_id=execution_input.workspace_id,
                    evidence_store=workspace_store,
                    frozen_document_ids=list(execution_input.frozen_document_ids),
                    source_mode=retrieval_mode_gateway,
                    allow_external_search=allow_external,
                    source_policy=execution_input.source_policy,
                )

        task_runner = self._make_task_runner(
            config=config,
            retrieval_gateway=retrieval_gateway,
        )
        engine = AgentXResearchEngine(
            state=state, config=config, task_runner=task_runner,
            precomputed_coverage_plan=precomputed_coverage_plan,
            retrieval_gateway=retrieval_gateway,
            event_sink=event_sink, cancellation_token=cancellation_token,
        )

        started_at = time.perf_counter()
        engine_result = await engine.run()
        elapsed = round(time.perf_counter() - started_at, 3)
        if retrieval_gateway is not None and hasattr(
            retrieval_gateway,
            "flush_trace_artifacts",
        ):
            retrieval_gateway.flush_trace_artifacts(
                trace_dir=trace_dir,
                run_id=execution_input.research_run_id,
                attempt_id=execution_input.attempt_id,
            )

        if engine_result is None:
            raise RuntimeError("AgentX engine returned None (research failed).")

        notes = engine_result.get("notes") or [
            engine_result.get("dag_final_context", "")
        ]
        findings = "\n".join(
            [str(n) for n in notes if n]
        )
        if not findings.strip():
            findings = engine_result.get("dag_final_context") or ""

        final_report = await generate_final_report_standalone(
            configurable=configurable,
            config=config,
            research_brief=research_brief,
            findings=findings,
            coverage_evidence_pack=engine_result.get("coverage_evidence_pack"),
            synthesis_findings=engine_result.get("synthesis_findings"),
        )

        if artifact_dir:
            report_path = Path(artifact_dir) / "final_report.md"
            report_path.write_text(final_report, encoding="utf-8")
            engine_result_path = Path(artifact_dir) / "engine_result.json"
            engine_result_path.write_text(
                json.dumps(engine_result, ensure_ascii=False, indent=2, default=str),
                encoding="utf-8",
            )

        return {
            "engine_result": engine_result,
            "final_report": final_report,
            "elapsed_seconds": elapsed,
        }

    @staticmethod
    def _make_task_runner(config=None, *, retrieval_gateway=None):
        from open_deep_research.deep_researcher import _run_dag_research_task

        async def task_runner(task, parent_outputs=None, _captured_config=None):
            return await _run_dag_research_task(
                task=task,
                parent_outputs=parent_outputs or {},
                config=config,
                retrieval_gateway=retrieval_gateway,
            )
        return task_runner
