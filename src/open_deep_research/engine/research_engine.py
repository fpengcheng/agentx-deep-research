"""AgentX v2 research engine orchestration."""

from __future__ import annotations

import json
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableConfig

from open_deep_research.configuration import Configuration
from open_deep_research.coverage import (
    attach_coverage_to_dag_plan,
    build_coverage_evidence_packs,
    build_coverage_trace,
    generate_coverage_plan,
    validate_coverage_plan,
    write_coverage_evidence_pack,
    write_coverage_trace,
)
from open_deep_research.coverage.coverage_trace_writer import write_coverage_plan
from open_deep_research.coverage.schemas import CoveragePlan
from open_deep_research.dag import (
    AsyncDAGExecutor,
    DAGBuilder,
    DAGTraceLogger,
    ResearchTask,
    TaskOutput,
    aggregate_dag_results,
    generate_dag_plan,
)
from open_deep_research.dynamic_dag import run_dynamic_research_dag
from open_deep_research.evidence import (
    EvidenceStore,
    write_compression_trace,
    write_evidence_summary,
    write_retrieval_trace,
)
from open_deep_research.gap_repair import (
    GapRepairSummary,
    run_gap_repair,
    write_gap_repair_summary,
    write_gap_retrieval_trace,
)
from open_deep_research.manifest import build_run_manifest, write_run_manifest
from open_deep_research.memory import (
    build_contradiction_memory_trace,
    canonicalize_evidence_rows,
    write_contradiction_memory_trace,
    write_evidence_canonicalization_trace,
)
from open_deep_research.reliability import (
    build_reliability_traces,
    write_fallback_trace,
    write_provider_error_trace,
    write_provider_health_trace,
)
from open_deep_research.retrieval import (
    RetrievalContextBuilder,
    write_retrieval_broker_trace,
    write_source_routing_trace,
)
from open_deep_research.state import SupervisorState
from open_deep_research.synthesis import (
    build_insight_cards,
    build_insight_plan,
    build_synthesis_result,
    check_insight_cards,
    write_synthesis_findings,
    write_synthesis_trace,
)
from open_deep_research.writer import (
    build_claim_evidence_outline,
    build_claim_support_sets,
    build_coverage_aware_writer_inputs,
    build_writer_argument_input,
    render_coverage_aware_findings,
    write_claim_support_sets,
    write_final_report_coverage_map,
    write_writer_trace,
)

ResearchTaskRunner = Callable[
    [ResearchTask, dict[str, TaskOutput], RunnableConfig],
    Awaitable[TaskOutput],
]
CoveragePlanner = Callable[..., Awaitable[CoveragePlan]]
DagPlanner = Callable[..., Awaitable[Any]]


def _coerce_evidence_id(row: dict[str, Any]) -> int | None:
    raw_value = row.get("id") or row.get("evidence_id")
    if raw_value is None:
        return None
    try:
        return int(raw_value)
    except (TypeError, ValueError):
        cleaned = str(raw_value).strip()
        if cleaned.startswith("E"):
            cleaned = cleaned[1:]
        try:
            return int(cleaned)
        except ValueError:
            return None


class AgentXResearchEngine:
    """Coordinate the AgentX v2 research stages behind the LangGraph supervisor node."""

    def __init__(
        self,
        *,
        state: SupervisorState,
        config: RunnableConfig,
        task_runner: ResearchTaskRunner,
        coverage_planner: CoveragePlanner = generate_coverage_plan,
        dag_planner: DagPlanner = generate_dag_plan,
        precomputed_coverage_plan: CoveragePlan | None = None,
        retrieval_gateway: Any | None = None,
        event_sink: Any | None = None,
        cancellation_token: Any | None = None,
    ):
        self.state = state
        self.config = config
        self.task_runner = task_runner
        self.coverage_planner = coverage_planner
        self.dag_planner = dag_planner
        self.precomputed_coverage_plan = precomputed_coverage_plan
        self.retrieval_gateway = retrieval_gateway
        self.event_sink = event_sink
        self.cancellation_token = cancellation_token
        self.configurable = Configuration.from_runnable_config(config)
        self.trace_dir = Path(self.configurable.dag_trace_dir)
        self.trace_dir.mkdir(parents=True, exist_ok=True)
        self.trace_logger = DAGTraceLogger(self.configurable.dag_trace_dir)
        self.dag_issues: list[dict[str, object]] = []
        self.dynamic_dag_payloads: dict[str, Any] = {}

    async def run(self) -> dict[str, Any] | None:
        """Run the complete AgentX v2 DAG research engine."""

        try:
            coverage_plan = await self._plan_coverage()
            dag_plan = await self._plan_dag(coverage_plan)
            executed_tasks = await self._execute_dag(dag_plan, coverage_plan)
            aggregated_results = aggregate_dag_results(executed_tasks)
            self._hydrate_aggregated_evidence_rows(aggregated_results)
            if (
                self.configurable.enable_dynamic_research_dag
                and self.configurable.enable_dag_research_planning
                and coverage_plan is not None
            ):
                dynamic_result = await run_dynamic_research_dag(
                    dag_plan=dag_plan,
                    coverage_plan=coverage_plan,
                    executed_tasks=executed_tasks,
                    aggregated_results=aggregated_results,
                    configurable=self.configurable,
                    config=self.config,
                    task_runner=self.task_runner,
                    trace_logger=self.trace_logger,
                    dag_issues=self.dag_issues,
                )
                executed_tasks = dynamic_result.executed_tasks
                aggregated_results = dynamic_result.aggregated_results
                self._hydrate_aggregated_evidence_rows(aggregated_results)
                self.dynamic_dag_payloads = dynamic_result.payloads

            artifact_payloads = await self._build_coverage_controlled_artifacts(
                coverage_plan=coverage_plan,
                aggregated_results=aggregated_results,
            )

            # --- Layer 4: Execute fallback tasks for remaining coverage gaps ---
            if (
                self.configurable.enable_fallback_dag_tasks
                and dag_plan.fallback_tasks
                and artifact_payloads.get("coverage_trace")
            ):
                fallback_result = await self._execute_fallback_tasks(
                    dag_plan=dag_plan,
                    aggregated_results=aggregated_results,
                    coverage_trace_payload=artifact_payloads["coverage_trace"],
                )
                if fallback_result is not None:
                    aggregated_results = fallback_result["aggregated"]
                    self._hydrate_aggregated_evidence_rows(aggregated_results)
                    # Rebuild coverage-controlled artifacts with new evidence
                    artifact_payloads = await self._build_coverage_controlled_artifacts(
                        coverage_plan=coverage_plan,
                        aggregated_results=aggregated_results,
                    )
                    # Re-write caching artifacts
                    self._write_retrieval_memory_artifacts(aggregated_results, artifact_payloads)
                    self._write_reliability_artifacts(aggregated_results, artifact_payloads)

            dag_context_note = self._build_dag_context_note(
                dag_plan=dag_plan,
                coverage_plan=coverage_plan,
                aggregated_results=aggregated_results,
                coverage_trace_payload=artifact_payloads["coverage_trace"],
                coverage_aware_findings=artifact_payloads["coverage_aware_findings"],
            )
            budget_trace_payload = self._write_execution_artifacts(
                dag_plan=dag_plan,
                coverage_plan=coverage_plan,
                executed_tasks=executed_tasks,
                aggregated_results=aggregated_results,
            )
            artifact_payloads["budget_trace"] = budget_trace_payload
            self._write_retrieval_memory_artifacts(aggregated_results, artifact_payloads)
            self._write_reliability_artifacts(aggregated_results, artifact_payloads)
            self._write_manifest(dag_plan, coverage_plan, aggregated_results, artifact_payloads)
            return self._build_result(
                dag_context_note=dag_context_note,
                dag_plan=dag_plan,
                coverage_plan=coverage_plan,
                aggregated_results=aggregated_results,
                artifact_payloads=artifact_payloads,
            )
        except Exception as exc:
            self.dag_issues.append(
                {
                    "type": "dag_supervisor_fallback",
                    "message": str(exc),
                }
            )
            self.trace_logger.write_issues(self.dag_issues)
            return None

    def _hydrate_aggregated_evidence_rows(
        self,
        aggregated_results: dict[str, Any],
    ) -> None:
        """Refresh aggregated evidence rows from DB after writer selection updates."""

        rows = aggregated_results.get("evidence_rows")
        if not isinstance(rows, list) or not rows:
            return
        evidence_ids = [
            evidence_id
            for row in rows
            if isinstance(row, dict)
            for evidence_id in [_coerce_evidence_id(row)]
            if evidence_id is not None
        ]
        if not evidence_ids:
            return
        store = EvidenceStore(self.configurable.evidence_store_path)
        hydrated_by_id = {
            int(row["id"]): row
            for row in store.get_by_ids(evidence_ids)
            if row.get("id") is not None
        }
        if not hydrated_by_id:
            return
        hydrated_rows: list[dict[str, Any]] = []
        seen_ids: set[int] = set()
        for row in rows:
            if not isinstance(row, dict):
                continue
            evidence_id = _coerce_evidence_id(row)
            if evidence_id is None or evidence_id in seen_ids:
                continue
            seen_ids.add(evidence_id)
            hydrated_rows.append(hydrated_by_id.get(evidence_id, row))
        aggregated_results["evidence_rows"] = hydrated_rows

    async def _plan_coverage(self) -> CoveragePlan | None:
        if self.precomputed_coverage_plan is not None:
            validate_coverage_plan(self.precomputed_coverage_plan)
            write_coverage_plan(
                self.precomputed_coverage_plan,
                str(self.trace_dir / "coverage_plan.json")
            )
            return self.precomputed_coverage_plan

        if not self.configurable.enable_coverage_planner:
            return None

        coverage_plan = await self.coverage_planner(
            research_brief=self.state.get("research_brief", ""),
            configurable=self.configurable,
            config=self.config,
        )
        validate_coverage_plan(coverage_plan)
        write_coverage_plan(coverage_plan, str(self.trace_dir / "coverage_plan.json"))
        return coverage_plan

    async def _plan_dag(self, coverage_plan: CoveragePlan | None):
        dag_plan = await self.dag_planner(
            research_brief=self.state.get("research_brief", ""),
            configurable=self.configurable,
            config=self.config,
            coverage_plan=coverage_plan,
        )
        if coverage_plan is not None:
            dag_plan.coverage_plan_id = coverage_plan.plan_id
            dag_plan = attach_coverage_to_dag_plan(dag_plan, coverage_plan)
        builder = DAGBuilder(
            max_tasks=self.configurable.max_dag_tasks,
            max_retries=self.configurable.max_task_retries,
        )
        dag_plan, budget_issues = builder.fit_to_budget(
            dag_plan,
            coverage_plan=coverage_plan,
        )
        self.dag_issues.extend(budget_issues)
        self.trace_logger.write_plan(dag_plan.model_dump(mode="json"))
        if budget_issues:
            self.trace_logger.write_issues(self.dag_issues)
        return dag_plan

    async def _execute_dag(self, dag_plan, coverage_plan: CoveragePlan | None):
        builder = DAGBuilder(
            max_tasks=self.configurable.max_dag_tasks,
            max_retries=self.configurable.max_task_retries,
        )
        runtime_tasks = builder.build_runtime_tasks(
            dag_plan,
            coverage_plan=coverage_plan,
        )
        executor = AsyncDAGExecutor(
            plan_id=dag_plan.plan_id,
            tasks=runtime_tasks,
            runner=lambda task, parent_outputs: self.task_runner(
                task,
                parent_outputs,
                self.config,
            ),
            max_concurrency=min(
                self.configurable.max_dag_concurrency,
                self.configurable.max_concurrent_research_units,
            ),
            global_timeout=self.configurable.dag_global_timeout,
            trace_logger=self.trace_logger,
            issues=self.dag_issues,
        )
        return await executor.execute()

    async def _build_coverage_controlled_artifacts(
        self,
        *,
        coverage_plan: CoveragePlan | None,
        aggregated_results: dict[str, Any],
    ) -> dict[str, Any]:
        payloads: dict[str, Any] = {
            "coverage_trace": None,
            "gap_repair_summary": None,
            "synthesis_trace": None,
            "synthesis_findings": None,
            "final_report_coverage_map": None,
            "coverage_evidence_pack": None,
            "writer_trace": None,
            "provider_health_trace": None,
            "provider_error_trace": None,
            "fallback_trace": None,
            "budget_trace": None,
            "evidence_canonicalization_trace": None,
            "contradiction_memory_trace": None,
            "run_manifest": None,
            "coverage_aware_findings": "",
            "dynamic_dag_trace": None,
            "dynamic_events": None,
            "dag_revision_history": None,
            "dynamic_task_plan": None,
            "repair_policy_trace": None,
            "dynamic_scheduler_trace": None,
            "coverage_depth_trace": None,
            "coverage_recheck_trace": None,
            "evidence_gap_notes": None,
            "dynamic_budget_trace": None,
            "insight_plan": None,
            "insight_cards": None,
            "insight_card_check_trace": None,
            "writer_argument_input": None,
        }
        payloads.update(self.dynamic_dag_payloads)
        if not (self.configurable.enable_coverage_checker and coverage_plan is not None):
            return payloads

        coverage_trace = build_coverage_trace(
            coverage_plan=coverage_plan,
            task_outputs=aggregated_results["task_outputs"],
            evidence_rows=aggregated_results["evidence_rows"],
        )
        if self.configurable.enable_gap_repair:
            payloads["gap_repair_summary"] = self._write_empty_gap_repair_summary()
        if self.configurable.enable_gap_repair and coverage_trace.high_priority_gaps:
            coverage_trace = await self._repair_gaps(
                coverage_plan=coverage_plan,
                coverage_trace=coverage_trace,
                aggregated_results=aggregated_results,
                payloads=payloads,
            )

        write_coverage_trace(coverage_trace, str(self.trace_dir / "coverage_trace.json"))
        payloads["coverage_trace"] = coverage_trace.model_dump(mode="json")
        self._build_synthesis_and_writer_artifacts(
            coverage_trace=coverage_trace,
            aggregated_results=aggregated_results,
            payloads=payloads,
        )
        return payloads

    def _write_empty_gap_repair_summary(self) -> dict[str, Any]:
        empty_summary = GapRepairSummary(
            attempted_repairs=0,
            successful_repairs=0,
            new_evidence_count=0,
        )
        write_gap_retrieval_trace([], str(self.trace_dir / "gap_retrieval_trace.json"))
        write_gap_repair_summary(empty_summary, str(self.trace_dir / "gap_repair_summary.json"))
        return empty_summary.to_dict()

    async def _repair_gaps(
        self,
        *,
        coverage_plan: CoveragePlan,
        coverage_trace,
        aggregated_results: dict[str, Any],
        payloads: dict[str, Any],
    ):
        gap_repair_summary = await run_gap_repair(
            coverage_trace=coverage_trace,
            configurable=self.configurable,
            config=self.config,
            retrieval_gateway=self.retrieval_gateway,
        )
        payloads["gap_repair_summary"] = gap_repair_summary.to_dict()
        write_gap_retrieval_trace(
            [record.to_dict() for record in gap_repair_summary.records],
            str(self.trace_dir / "gap_retrieval_trace.json"),
        )
        write_gap_repair_summary(
            gap_repair_summary,
            str(self.trace_dir / "gap_repair_summary.json"),
        )
        repaired_evidence_ids = [
            evidence_id
            for record in gap_repair_summary.records
            for evidence_id in record.new_evidence_ids
        ]
        if repaired_evidence_ids:
            repaired_evidence_rows = EvidenceStore(
                self.configurable.evidence_store_path
            ).get_by_ids(repaired_evidence_ids)
            aggregated_results["evidence_rows"].extend(repaired_evidence_rows)
            return build_coverage_trace(
                coverage_plan=coverage_plan,
                task_outputs=aggregated_results["task_outputs"],
                evidence_rows=aggregated_results["evidence_rows"],
            )
        return coverage_trace

    async def _execute_fallback_tasks(
        self,
        *,
        dag_plan,
        aggregated_results: dict[str, Any],
        coverage_trace_payload: dict[str, Any],
    ) -> dict[str, Any] | None:
        """Execute fallback tasks that target remaining high-priority coverage gaps.

        Returns updated aggregated_results or None if no fallback was needed.
        """
        gap_ids = set(coverage_trace_payload.get("high_priority_gaps", []))
        if not gap_ids:
            return None

        matching_fallbacks = [
            ft for ft in dag_plan.fallback_tasks
            if any(cid in gap_ids for cid in (ft.coverage_ids or []))
        ]
        if not matching_fallbacks:
            return None

        # Build runtime tasks from fallback DAGTaskPlan objects
        builder = DAGBuilder(
            max_tasks=self.configurable.max_dag_tasks + len(matching_fallbacks),
            max_retries=self.configurable.max_task_retries,
        )
        fallback_runtime_tasks = builder.build_runtime_tasks_from_plans(
            matching_fallbacks,
        )

        # Execute fallback tasks
        for rt in fallback_runtime_tasks:
            self.trace_logger.log_transition(
                plan_id=dag_plan.plan_id,
                task_id=rt.task_id,
                task_type=rt.task_type,
                old_state="PENDING",
                new_state="RUNNING",
                dependencies=[],
                retry_count=0,
                message="fallback task triggered by coverage gap",
                coverage_ids=list(rt.coverage_ids),
            )
            try:
                output = await self.task_runner(rt, {}, self.config)
                rt.result = output
                rt.state = "SUCCESS"
                self.trace_logger.log_transition(
                    plan_id=dag_plan.plan_id,
                    task_id=rt.task_id,
                    task_type=rt.task_type,
                    old_state="RUNNING",
                    new_state="SUCCESS",
                    dependencies=[],
                    retry_count=0,
                    message="fallback task completed",
                    latency_seconds=output.latency_seconds,
                    retrieval_status=output.retrieval_status,
                )
            except Exception as exc:
                rt.error = str(exc)
                rt.state = "FAILED"
                self.dag_issues.append({
                    "type": "fallback_task_failed",
                    "task_id": rt.task_id,
                    "message": str(exc),
                })
                self.trace_logger.log_transition(
                    plan_id=dag_plan.plan_id,
                    task_id=rt.task_id,
                    task_type=rt.task_type,
                    old_state="RUNNING",
                    new_state="FAILED",
                    dependencies=[],
                    retry_count=0,
                    message=f"fallback task failed: {exc}",
                )

        # Add fallback output to existing task_outputs
        for rt in fallback_runtime_tasks:
            if rt.result is not None:
                aggregated_results["task_outputs"][rt.task_id] = rt.result.model_dump(mode="json")
                if rt.result.raw_notes:
                    aggregated_results["raw_notes"].append(rt.result.raw_notes)
                if rt.result.metadata.get("selected_evidence"):
                    for evidence in rt.result.metadata["selected_evidence"]:
                        evidence_id = int(evidence.get("id", 0) or 0)
                        if evidence_id and evidence_id not in {
                            int(e.get("id", 0) or 0)
                            for e in aggregated_results["evidence_rows"]
                        }:
                            aggregated_results["evidence_rows"].append(evidence)
                # Append retrieval traces
                retrieval_entry = rt.result.metadata.get("retrieval_trace")
                if retrieval_entry:
                    aggregated_results["retrieval_trace"].append({
                        "task_id": rt.task_id,
                        "task_type": rt.task_type,
                        "query": rt.query,
                        "coverage_ids": list(rt.coverage_ids),
                        "provider": rt.result.search_provider,
                        "retrieval_status": rt.result.retrieval_status,
                        "source_count": rt.result.source_count,
                        "effective_source_count": rt.result.effective_source_count,
                        "fallback_used": rt.result.fallback_used,
                        "search_errors": rt.result.metadata.get("search_errors", []),
                        "evidence_quality": rt.result.evidence_quality,
                    })

        return {"aggregated": aggregated_results}

    def _build_synthesis_and_writer_artifacts(
        self,
        *,
        coverage_trace,
        aggregated_results: dict[str, Any],
        payloads: dict[str, Any],
    ) -> None:
        if not self.configurable.enable_synthesis_engine:
            return

        synthesis_result = build_synthesis_result(
            coverage_trace=coverage_trace,
            task_outputs=aggregated_results["task_outputs"],
            gap_repair_summary=payloads["gap_repair_summary"],
        )
        payloads["synthesis_trace"] = synthesis_result.trace
        payloads["synthesis_findings"] = [
            finding.to_dict() for finding in synthesis_result.findings
        ]
        write_synthesis_findings(
            synthesis_result.findings,
            str(self.trace_dir / "synthesis_findings.json"),
        )
        write_synthesis_trace(synthesis_result.trace, str(self.trace_dir / "synthesis_trace.json"))
        if not self.configurable.enable_coverage_aware_writer:
            return

        coverage_evidence_packs = build_coverage_evidence_packs(
            coverage_trace=payloads["coverage_trace"],
            evidence_rows=aggregated_results["evidence_rows"],
        )
        retrieval_context = RetrievalContextBuilder(
            max_tokens=self.configurable.max_context_tokens,
            include_scores_in_context=self.configurable.include_scores_in_context,
        ).build(
            str(self.state.get("research_brief") or ""),
            aggregated_results["evidence_rows"],
            retrieval_params={
                "source": "coverage_aware_writer_evidence_rows",
                "row_count": len(aggregated_results["evidence_rows"]),
            },
        ).to_dict()
        payloads["retrieval_context"] = retrieval_context
        self._write_json_artifact(retrieval_context, "retrieval_context.json")
        payloads["coverage_evidence_pack"] = [
            pack.to_dict() for pack in coverage_evidence_packs
        ]
        write_coverage_evidence_pack(
            coverage_evidence_packs,
            str(self.trace_dir / "coverage_evidence_pack.json"),
        )
        if self.configurable.enable_insight_layer:
            self._build_insight_artifacts(
                coverage_trace=payloads["coverage_trace"],
                synthesis_findings=payloads["synthesis_findings"],
                coverage_evidence_packs=payloads["coverage_evidence_pack"],
                payloads=payloads,
            )
        coverage_map, writer_trace = build_coverage_aware_writer_inputs(
            coverage_trace=payloads["coverage_trace"],
            synthesis_findings=payloads["synthesis_findings"],
            gap_repair_summary=payloads["gap_repair_summary"],
            coverage_evidence_packs=coverage_evidence_packs,
            evidence_gap_notes=payloads.get("evidence_gap_notes"),
            insight_plan=payloads.get("insight_plan"),
            insight_cards=payloads.get("insight_cards"),
            writer_argument_input=payloads.get("writer_argument_input"),
            retrieval_context=payloads.get("retrieval_context"),
        )
        payloads["final_report_coverage_map"] = coverage_map
        payloads["writer_trace"] = writer_trace
        write_final_report_coverage_map(
            coverage_map,
            str(self.trace_dir / "final_report_coverage_map.json"),
        )
        claim_outline = build_claim_evidence_outline(
            coverage_map=coverage_map,
            evidence_rows=aggregated_results["evidence_rows"],
            run_id=str(
                (self.config or {}).get("configurable", {}).get("thread_id")
                or (self.config or {}).get("configurable", {}).get("run_id")
                or getattr(coverage_trace, "plan_id", None)
                or (
                    coverage_trace.get("plan_id")
                    if isinstance(coverage_trace, dict)
                    else None
                )
                or "engine_run"
            ),
        )
        claim_support_sets = build_claim_support_sets(
            coverage_map=coverage_map,
            evidence_rows=aggregated_results["evidence_rows"],
            claim_outline=claim_outline,
            run_id=claim_outline.run_id,
        )
        payloads["claim_support_sets"] = claim_support_sets.to_dict()
        write_claim_support_sets(
            claim_support_sets,
            self.trace_dir / "claim_support_sets.json",
        )
        writer_trace["claim_support_set_summary"] = payloads[
            "claim_support_sets"
        ].get("summary")
        write_writer_trace(writer_trace, str(self.trace_dir / "writer_trace.json"))
        payloads["coverage_aware_findings"] = render_coverage_aware_findings(
            synthesis_findings=payloads["synthesis_findings"],
            coverage_trace=payloads["coverage_trace"],
            gap_repair_summary=payloads["gap_repair_summary"],
            coverage_evidence_packs=coverage_evidence_packs,
            evidence_gap_notes=payloads.get("evidence_gap_notes"),
            insight_plan=payloads.get("insight_plan"),
            insight_cards=payloads.get("insight_cards"),
            writer_argument_input=payloads.get("writer_argument_input"),
            retrieval_context=payloads.get("retrieval_context"),
        )

    def _build_insight_artifacts(
        self,
        *,
        coverage_trace: dict[str, Any],
        synthesis_findings: list[dict[str, Any]],
        coverage_evidence_packs: list[dict[str, Any]],
        payloads: dict[str, Any],
    ) -> None:
        if not (self.configurable.enable_insight_plan and self.configurable.enable_insight_cards):
            return
        config_dict = self.config.get("configurable", {}) if self.config else {}
        run_id = str(
            config_dict.get("thread_id")
            or config_dict.get("run_id")
            or coverage_trace.get("plan_id")
            or "unknown_insight_run"
        )
        insight_plan = build_insight_plan(
            run_id=run_id,
            research_brief=str(self.state.get("research_brief") or ""),
            coverage_trace=coverage_trace,
            synthesis_findings=synthesis_findings,
        ).to_dict()
        raw_cards = [
            card.to_dict()
            for card in build_insight_cards(
                insight_plan=insight_plan,
                coverage_trace=coverage_trace,
                synthesis_findings=synthesis_findings,
                coverage_evidence_packs=coverage_evidence_packs,
                max_cards=self.configurable.max_insight_cards,
            )
        ]
        if self.configurable.enable_insight_card_self_check:
            insight_cards, card_check_trace = check_insight_cards(raw_cards)
        else:
            insight_cards = raw_cards
            card_check_trace = {
                "schema_version": "insight_card_check_trace_v1",
                "total_cards": len(insight_cards),
                "skipped": True,
            }
        writer_argument_input = build_writer_argument_input(
            insight_plan=insight_plan,
            insight_cards=insight_cards,
            evidence_gap_notes=payloads.get("evidence_gap_notes"),
        )
        payloads["insight_plan"] = insight_plan
        payloads["insight_cards"] = insight_cards
        payloads["insight_card_check_trace"] = card_check_trace
        payloads["writer_argument_input"] = writer_argument_input
        self._write_json_artifact(insight_plan, "insight_plan.json")
        self._write_json_artifact(insight_cards, "insight_cards.json")
        self._write_json_artifact(card_check_trace, "insight_card_check_trace.json")
        self._write_json_artifact(writer_argument_input, "writer_argument_input.json")

    def _write_json_artifact(self, payload: Any, filename: str) -> None:
        (self.trace_dir / filename).write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def _build_dag_context_note(
        self,
        *,
        dag_plan,
        coverage_plan: CoveragePlan | None,
        aggregated_results: dict[str, Any],
        coverage_trace_payload: dict[str, Any] | None,
        coverage_aware_findings: str,
    ) -> str:
        return "\n".join(
            [
                "[DAG_AGGREGATED_CONTEXT_BEGIN]",
                "",
                f"Plan ID: {dag_plan.plan_id}",
                (
                    f"Coverage Plan ID: {coverage_plan.plan_id}"
                    if coverage_plan is not None
                    else "Coverage Plan ID: (disabled)"
                ),
                f"Total tasks: {aggregated_results['execution_summary'].get('total_tasks', 0)}",
                f"Success tasks: {aggregated_results['execution_summary'].get('success_tasks', 0)}",
                f"Degraded tasks: {aggregated_results['execution_summary'].get('degraded_tasks', 0)}",
                f"Skipped tasks: {aggregated_results['execution_summary'].get('skipped_tasks', 0)}",
                f"Forced synthesis tasks: {aggregated_results['execution_summary'].get('forced_synthesis_tasks', 0)}",
                (
                    "High-priority coverage gaps: "
                    + ", ".join(coverage_trace_payload.get("high_priority_gaps", []))
                    if coverage_trace_payload
                    else "High-priority coverage gaps: (not checked)"
                ),
                "",
                aggregated_results["final_context"],
                "",
                coverage_aware_findings,
                "",
                "[DAG_AGGREGATED_CONTEXT_END]",
            ]
        )

    def _write_execution_artifacts(
        self,
        *,
        dag_plan,
        coverage_plan: CoveragePlan | None,
        executed_tasks: list[ResearchTask],
        aggregated_results: dict[str, Any],
    ) -> dict[str, Any]:
        self.trace_logger.write_task_trace()
        self.trace_logger.write_execution_summary(
            {
                "plan_id": dag_plan.plan_id,
                "planning_rationale": dag_plan.planning_rationale,
                "open_questions": dag_plan.open_questions,
                "coverage_plan_id": coverage_plan.plan_id if coverage_plan else None,
                **aggregated_results["execution_summary"],
            }
        )
        budget_trace = {
            "schema_version": "budget_trace_v1",
            "plan_id": dag_plan.plan_id,
            "budget_policy": {
                "max_dag_tasks": self.configurable.max_dag_tasks,
                "max_dag_concurrency": self.configurable.max_dag_concurrency,
                "max_concurrent_research_units": (
                    self.configurable.max_concurrent_research_units
                ),
                "max_task_retries": self.configurable.max_task_retries,
                "dag_global_timeout": self.configurable.dag_global_timeout,
                "max_results_per_source_family": (
                    self.configurable.max_results_per_source_family
                ),
                "dynamic_budget": self.dynamic_dag_payloads.get("dynamic_budget_trace"),
            },
            "observed_usage": {
                **aggregated_results["execution_summary"],
                "retry_count": sum(task.retry_count for task in executed_tasks),
                "max_retry_count": max(
                    [task.retry_count for task in executed_tasks],
                    default=0,
                ),
                "issue_count": len(self.dag_issues),
            },
        }
        self.trace_logger.write_budget_trace(budget_trace)
        if self.dag_issues:
            self.trace_logger.write_issues(self.dag_issues)
        (self.trace_dir / "dag_final_context.md").write_text(
            aggregated_results["final_context"],
            encoding="utf-8",
        )
        return budget_trace

    def _write_retrieval_memory_artifacts(
        self,
        aggregated_results: dict[str, Any],
        payloads: dict[str, Any],
    ) -> None:
        write_retrieval_trace(
            aggregated_results["retrieval_trace"],
            str(self.trace_dir / "retrieval_trace.json"),
        )
        write_retrieval_broker_trace(
            aggregated_results["retrieval_broker_trace"],
            str(self.trace_dir / "retrieval_broker_trace.json"),
        )
        write_source_routing_trace(
            aggregated_results["retrieval_broker_trace"],
            str(self.trace_dir / "source_routing_trace.json"),
        )
        (self.trace_dir / "task_evidence_trace.json").write_text(
            json.dumps(
                aggregated_results.get("task_evidence_trace", []),
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        (self.trace_dir / "task_evidence_metrics.json").write_text(
            json.dumps(
                aggregated_results.get("task_evidence_metrics", {}),
                ensure_ascii=False,
                indent=2,
                sort_keys=True,
            ),
            encoding="utf-8",
        )
        payloads["evidence_canonicalization_trace"] = canonicalize_evidence_rows(
            aggregated_results["evidence_rows"],
            evidence_store_path=self.configurable.evidence_store_path,
        )
        write_evidence_canonicalization_trace(
            payloads["evidence_canonicalization_trace"],
            str(self.trace_dir / "evidence_canonicalization_trace.json"),
        )
        payloads["contradiction_memory_trace"] = build_contradiction_memory_trace(
            coverage_trace=payloads["coverage_trace"],
            evidence_rows=aggregated_results["evidence_rows"],
        )
        write_contradiction_memory_trace(
            payloads["contradiction_memory_trace"],
            str(self.trace_dir / "contradiction_memory_trace.json"),
        )
        write_compression_trace(
            aggregated_results["compression_trace"],
            str(self.trace_dir / "compression_trace.json"),
        )
        write_evidence_summary(
            aggregated_results["evidence_summary"],
            str(self.trace_dir / "evidence_summary.json"),
        )

    def _write_reliability_artifacts(
        self,
        aggregated_results: dict[str, Any],
        payloads: dict[str, Any],
    ) -> None:
        if not self.configurable.enable_provider_reliability_policy:
            return

        reliability_traces = build_reliability_traces(
            aggregated_results["retrieval_broker_trace"]
        )
        reliability_payload = reliability_traces.to_dict()
        payloads["provider_health_trace"] = reliability_payload["provider_health_trace"]
        payloads["provider_error_trace"] = reliability_payload["provider_error_trace"]
        payloads["fallback_trace"] = reliability_payload["fallback_trace"]
        write_provider_health_trace(
            payloads["provider_health_trace"],
            str(self.trace_dir / "provider_health_trace.json"),
        )
        write_provider_error_trace(
            payloads["provider_error_trace"],
            str(self.trace_dir / "provider_error_trace.json"),
        )
        write_fallback_trace(
            payloads["fallback_trace"],
            str(self.trace_dir / "fallback_trace.json"),
        )

    def _write_manifest(
        self,
        dag_plan,
        coverage_plan: CoveragePlan | None,
        aggregated_results: dict[str, Any],
        payloads: dict[str, Any],
    ) -> None:
        if not self.configurable.enable_run_manifest:
            return

        config_dict = self.config.get("configurable", {}) if self.config else {}
        run_id = str(
            config_dict.get("thread_id")
            or config_dict.get("run_id")
            or dag_plan.plan_id
        )
        payloads["run_manifest"] = build_run_manifest(
            run_id=run_id,
            trace_dir=self.trace_dir,
            configurable=self.configurable,
            extra={
                "plan_id": dag_plan.plan_id,
                "coverage_plan_id": coverage_plan.plan_id if coverage_plan else None,
                "total_tasks": aggregated_results["execution_summary"].get(
                    "total_tasks",
                    0,
                ),
                "high_priority_gaps": (
                    payloads["coverage_trace"].get("high_priority_gaps", [])
                    if payloads["coverage_trace"]
                    else []
                ),
                "dynamic_dag_enabled": bool(self.dynamic_dag_payloads),
                "dynamic_revision_count": len(
                    payloads.get("dag_revision_history") or []
                ),
            },
        )
        write_run_manifest(
            payloads["run_manifest"],
            str(self.trace_dir / "run_manifest.json"),
        )

    def _build_result(
        self,
        *,
        dag_context_note: str,
        dag_plan,
        coverage_plan: CoveragePlan | None,
        aggregated_results: dict[str, Any],
        artifact_payloads: dict[str, Any],
    ) -> dict[str, Any]:
        dag_result = {
            "notes": [dag_context_note],
            "raw_notes": aggregated_results["raw_notes"],
            "research_brief": self.state.get("research_brief", ""),
            "dag_enabled": True,
            "dag_plan": dag_plan.model_dump(mode="json"),
            "dag_task_outputs": aggregated_results["task_outputs"],
            "dag_execution_summary": {
                "plan_id": dag_plan.plan_id,
                "coverage_plan_id": coverage_plan.plan_id if coverage_plan else None,
                **aggregated_results["execution_summary"],
            },
            "dag_final_context": aggregated_results["final_context"],
            "coverage_plan": (
                coverage_plan.model_dump(mode="json") if coverage_plan else None
            ),
            "coverage_trace": artifact_payloads["coverage_trace"],
            "gap_repair_summary": artifact_payloads["gap_repair_summary"],
            "synthesis_trace": artifact_payloads["synthesis_trace"],
            "synthesis_findings": artifact_payloads["synthesis_findings"],
            "final_report_coverage_map": artifact_payloads["final_report_coverage_map"],
            "coverage_evidence_pack": artifact_payloads["coverage_evidence_pack"],
            "writer_trace": artifact_payloads["writer_trace"],
            "provider_health_trace": artifact_payloads["provider_health_trace"],
            "provider_error_trace": artifact_payloads["provider_error_trace"],
            "fallback_trace": artifact_payloads["fallback_trace"],
            "budget_trace": artifact_payloads["budget_trace"],
            "evidence_canonicalization_trace": (
                artifact_payloads["evidence_canonicalization_trace"]
            ),
            "contradiction_memory_trace": artifact_payloads["contradiction_memory_trace"],
            "run_manifest": artifact_payloads["run_manifest"],
            "retrieval_trace": aggregated_results["retrieval_trace"],
            "compression_trace": aggregated_results["compression_trace"],
            "task_evidence_trace": aggregated_results["task_evidence_trace"],
            "task_evidence_metrics": aggregated_results["task_evidence_metrics"],
            "evidence_rows": aggregated_results["evidence_rows"],
            "evidence_summary": aggregated_results["evidence_summary"],
            "dynamic_dag_trace": artifact_payloads["dynamic_dag_trace"],
            "dynamic_events": artifact_payloads["dynamic_events"],
            "dag_revision_history": artifact_payloads["dag_revision_history"],
            "dynamic_task_plan": artifact_payloads["dynamic_task_plan"],
            "evidence_gap_notes": artifact_payloads["evidence_gap_notes"],
            "insight_plan": artifact_payloads["insight_plan"],
            "insight_cards": artifact_payloads["insight_cards"],
            "insight_card_check_trace": artifact_payloads["insight_card_check_trace"],
            "writer_argument_input": artifact_payloads["writer_argument_input"],
            "messages": [
                AIMessage(
                    content="DAG research execution completed.\n\n"
                    + aggregated_results["final_context"]
                )
            ],
        }
        assert "notes" in dag_result
        assert isinstance(dag_result["notes"], list)
        assert len(dag_result["notes"]) > 0
        assert "[DAG_AGGREGATED_CONTEXT_BEGIN]" in dag_result["notes"][0]
        assert "raw_notes" in dag_result
        assert isinstance(dag_result["raw_notes"], list)
        assert "dag_plan" in dag_result and dag_result["dag_plan"]
        assert "dag_task_outputs" in dag_result and dag_result["dag_task_outputs"]
        assert "dag_execution_summary" in dag_result and dag_result["dag_execution_summary"]
        assert "dag_final_context" in dag_result and dag_result["dag_final_context"]
        return dag_result
