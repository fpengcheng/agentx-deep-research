"""Aggregation helpers for DAG task outputs."""

from __future__ import annotations

from pathlib import Path

from open_deep_research.dag.task_schema import ResearchTask, TaskOutput
from open_deep_research.evidence.quality import build_writer_evidence_blocks
from open_deep_research.evidence.retrieval_trace import build_evidence_summary
from open_deep_research.retrieval import RetrievalContextBuilder


def format_parent_context(parent_outputs: dict[str, TaskOutput]) -> str:
    """Format parent task outputs for downstream task context injection."""

    if not parent_outputs:
        return ""

    sections: list[str] = ["Parent task outputs:"]
    for task_id, output in parent_outputs.items():
        sections.extend(
            [
                f"[{task_id}] Summary: {output.summary}",
                f"[{task_id}] Retrieval status: {output.retrieval_status}",
                f"[{task_id}] Coverage IDs: {', '.join(output.coverage_ids) or '(none)'}",
                f"[{task_id}] Evidence IDs: {', '.join(str(evidence_id) for evidence_id in output.evidence_ids) or '(none)'}",
                "Key findings:",
                *[
                    f"- {finding.finding}"
                    + (f" | Evidence: {finding.evidence}" if finding.evidence else "")
                    + (
                        f" | Source hint: {finding.source_hint}"
                        if finding.source_hint
                        else ""
                    )
                    for finding in output.key_findings
                ],
                "Sources:",
                *[
                    f"- {source.title}: {source.url}"
                    for source in output.sources
                ],
                "",
            ]
        )
    return "\n".join(sections).strip()


def aggregate_dag_results(tasks: list[ResearchTask]) -> dict[str, object]:
    """Aggregate task outputs for final report generation and observability."""

    completed_outputs = [task.result for task in tasks if task.result is not None]
    if not completed_outputs:
        return {
            "notes": [],
            "raw_notes": [],
            "final_context": "",
            "task_outputs": {},
            "execution_summary": {},
            "retrieval_trace": [],
            "retrieval_broker_trace": [],
            "memory_recall_trace": [],
            "compression_trace": [],
            "task_evidence_trace": [],
            "task_evidence_metrics": {
                "task_count": 0,
                "avg_queries_per_task": 0.0,
                "retrieved_chunks_per_task": 0.0,
                "selected_chunks_per_task": 0.0,
                "cited_chunks_per_task": 0.0,
                "task_evidence_precision": 0.0,
                "coverage_gap_count_before_repair": 0,
                "coverage_gap_count_after_repair": 0,
                "duplicate_task_ratio": 0.0,
            },
            "evidence_rows": [],
            "evidence_summary": {
                "total_evidence": 0,
                "high_quality": 0,
                "medium_quality": 0,
                "low_quality": 0,
                "none_quality": 0,
                "selected_for_writer": 0,
                "failed_retrieval_tasks": [],
                "by_task": {},
            },
        }

    task_outputs = {
        output.task_id: output.model_dump(mode="json") for output in completed_outputs
    }
    raw_notes = [output.raw_notes for output in completed_outputs if output.raw_notes]
    notes: list[str] = []
    final_context_lines: list[str] = ["# DAG Final Context", ""]
    retrieval_trace: list[dict[str, object]] = []
    compression_trace: list[dict[str, object]] = []
    retrieval_broker_trace: list[dict[str, object]] = []
    memory_recall_trace: list[dict[str, object]] = []
    evidence_rows: list[dict[str, object]] = []
    task_evidence_trace: list[dict[str, object]] = []
    seen_evidence_ids: set[int] = set()
    failed_retrieval_tasks: list[str] = []

    for task in tasks:
        if not task.result:
            continue
        output = task.result
        if task.task_type != "synthesis" and output.retrieval_status == "failed":
            failed_retrieval_tasks.append(task.task_id)
        retrieval_trace.append(
            {
                "task_id": task.task_id,
                "task_type": task.task_type,
                "query": task.query,
                "coverage_ids": list(task.coverage_ids),
                "provider": output.search_provider,
                "retrieval_status": output.retrieval_status,
                "source_count": output.source_count,
                "effective_source_count": output.effective_source_count,
                "fallback_used": output.fallback_used,
                "search_errors": output.metadata.get("search_errors", []),
                "provider_query": output.metadata.get("provider_query"),
                "query_was_truncated": output.metadata.get(
                    "query_was_truncated",
                    False,
                ),
                "evidence_quality": output.evidence_quality,
            }
        )
        compression_entry = output.metadata.get("compression_trace")
        if compression_entry:
            compression_trace.append(
                {
                    "trace_type": "evidence_compression",
                    "task_id": task.task_id,
                    **compression_entry,
                }
            )
        chunk_compression_entry = output.metadata.get("chunk_compression_trace")
        if chunk_compression_entry:
            compression_trace.append(
                {
                    "trace_type": "chunk_compression_funnel",
                    "task_id": task.task_id,
                    **chunk_compression_entry,
                }
            )
        retrieval_broker_entry = output.metadata.get("retrieval_broker_trace")
        if retrieval_broker_entry:
            retrieval_broker_trace.append(retrieval_broker_entry)
            memory_recall_entry = retrieval_broker_entry.get("memory_recall")
            if memory_recall_entry:
                memory_recall_trace.append(memory_recall_entry)
        selected_evidence = output.metadata.get("selected_evidence", [])
        task_evidence_trace.append(
            _build_task_evidence_trace_row(
                task=task,
                selected_evidence=selected_evidence,
            )
        )
        evidence_lines = ["Evidence:", build_writer_evidence_blocks(selected_evidence), ""]
        retrieval_context = RetrievalContextBuilder().build(
            task.query,
            selected_evidence,
            retrieval_params={
                "source": "aggregate_dag_results_selected_evidence_rows",
                "task_id": task.task_id,
                "row_count": len(selected_evidence),
            },
        )
        if retrieval_context.prompt_context:
            evidence_lines.extend(
                [
                    "Retrieval Context:",
                    "[RETRIEVAL_CONTEXT_BEGIN]",
                    retrieval_context.prompt_context,
                    "[RETRIEVAL_CONTEXT_END]",
                    "",
                ]
            )
        for evidence in selected_evidence:
            evidence_id = int(evidence.get("id", 0) or 0)
            if evidence_id and evidence_id not in seen_evidence_ids:
                seen_evidence_ids.add(evidence_id)
                evidence_rows.append(evidence)
        notes.append(
            "\n".join(
                [
                    f"## {task.task_id}: {task.title}",
                    f"Status: {output.status}",
                    f"Retrieval status: {output.retrieval_status}",
                    f"Search provider: {output.search_provider}",
                    f"Coverage IDs: {', '.join(output.coverage_ids) or '(none)'}",
                    f"Fallback used: {str(output.fallback_used).lower()}",
                    f"Evidence quality: {output.evidence_quality}",
                    f"Evidence IDs: {', '.join(f'E{evidence_id}' for evidence_id in output.evidence_ids) or '(none)'}",
                    f"Summary: {output.summary}",
                    "Key Findings:",
                    *[
                        f"- {finding.finding}"
                        + (f" | Evidence: {finding.evidence}" if finding.evidence else "")
                        + (
                            f" | Source hint: {finding.source_hint}"
                            if finding.source_hint
                            else ""
                        )
                        for finding in output.key_findings
                    ],
                    "Sources:",
                    *[
                        f"- {source.title}: {source.url}"
                        for source in output.sources
                    ],
                    *evidence_lines,
                ]
            )
        )
        final_context_lines.extend(
            [
                f"## {task.task_id}: {task.title}",
                f"- Task Type: {task.task_type}",
                f"- Coverage IDs: {', '.join(output.coverage_ids) or '(none)'}",
                f"- Status: {output.status}",
                f"- Retrieval Status: {output.retrieval_status}",
                f"- Search Provider: {output.search_provider}",
                f"- Evidence Quality: {output.evidence_quality}",
                f"- Evidence IDs: {', '.join(f'E{evidence_id}' for evidence_id in output.evidence_ids) or '(none)'}",
                "",
                output.summary,
                "",
                *evidence_lines,
            ]
        )

    execution_summary = {
        "total_tasks": len(tasks),
        "success_tasks": len([task for task in tasks if task.state.value == "SUCCESS"]),
        "degraded_tasks": len([task for task in tasks if task.state.value == "DEGRADED"]),
        "skipped_tasks": len([task for task in tasks if task.state.value == "SKIPPED"]),
        "forced_synthesis_tasks": len(
            [task for task in tasks if task.state.value == "FORCED_SYNTHESIS"]
        ),
    }
    evidence_summary = build_evidence_summary(task_outputs, evidence_rows)
    task_evidence_trace = _attach_duplicate_task_links(task_evidence_trace)
    task_evidence_metrics = _build_task_evidence_metrics(task_evidence_trace)

    return {
        "notes": notes,
        "raw_notes": raw_notes,
        "final_context": "\n".join(final_context_lines).strip(),
        "task_outputs": task_outputs,
        "execution_summary": execution_summary,
        "retrieval_trace": retrieval_trace,
        "retrieval_broker_trace": retrieval_broker_trace,
        "memory_recall_trace": memory_recall_trace,
        "compression_trace": compression_trace,
        "task_evidence_trace": task_evidence_trace,
        "task_evidence_metrics": task_evidence_metrics,
        "evidence_rows": evidence_rows,
        "evidence_summary": evidence_summary,
    }


def _build_task_evidence_trace_row(
    *,
    task: ResearchTask,
    selected_evidence: list[dict[str, object]],
) -> dict[str, object]:
    output = task.result
    metadata = output.metadata if output else {}
    chunk_trace = metadata.get("chunk_compression_trace")
    if not isinstance(chunk_trace, dict):
        chunk_trace = {}
    funnel = chunk_trace.get("compression_funnel_trace")
    if not isinstance(funnel, dict):
        funnel = {}
    provider_query = metadata.get("provider_query")
    queries = [task.query]
    if isinstance(provider_query, str) and provider_query and provider_query != task.query:
        queries.append(provider_query)
    selected_chunk_ids = _chunk_ids_from_stage(funnel, "after_writer_limits")
    if not selected_chunk_ids:
        selected_chunk_ids = [
            str(item.get("chunk_id"))
            for item in selected_evidence
            if isinstance(item, dict) and item.get("chunk_id")
        ]
    selected_evidence_ids = [
        int(item.get("id"))
        for item in selected_evidence
        if isinstance(item, dict) and item.get("id")
    ]
    return {
        "task_id": task.task_id,
        "task_brief": task.objective or task.title,
        "coverage_ids": list(task.coverage_ids),
        "queries": queries,
        "retrieved_chunk_count": _stage_count(funnel, "retrieved", fallback=output.source_count if output else 0),
        "eligible_chunk_count": _stage_count(funnel, "after_source_gate"),
        "writer_selected_chunk_count": _stage_count(
            funnel,
            "after_writer_limits",
            fallback=len(selected_evidence),
        ),
        "cited_chunk_count": int(metadata.get("cited_chunk_count") or 0),
        "claim_bound_chunk_count": int(metadata.get("claim_bound_chunk_count") or 0),
        "coverage_gap_before": _list_metadata(metadata.get("coverage_gap_before")),
        "coverage_gap_after": _list_metadata(metadata.get("coverage_gap_after")),
        "duplicate_with_tasks": [],
        "selected_chunk_ids": selected_chunk_ids,
        "selected_evidence_ids": selected_evidence_ids,
    }


def _stage_count(funnel: dict[str, object], stage: str, *, fallback: int = 0) -> int:
    payload = funnel.get(stage)
    if isinstance(payload, dict):
        try:
            return int(payload.get("count") or 0)
        except (TypeError, ValueError):
            return 0
    return fallback


def _chunk_ids_from_stage(funnel: dict[str, object], stage: str) -> list[str]:
    payload = funnel.get(stage)
    if not isinstance(payload, dict):
        return []
    chunk_ids = payload.get("chunk_ids")
    if not isinstance(chunk_ids, list):
        return []
    return [str(chunk_id) for chunk_id in chunk_ids if chunk_id]


def _list_metadata(value: object) -> list[object]:
    return value if isinstance(value, list) else []


def _attach_duplicate_task_links(
    rows: list[dict[str, object]],
) -> list[dict[str, object]]:
    task_ids_by_evidence_key: dict[tuple[str, str], set[str]] = {}
    for row in rows:
        task_id = str(row.get("task_id") or "")
        for chunk_id in row.get("selected_chunk_ids") or []:
            task_ids_by_evidence_key.setdefault(("chunk", str(chunk_id)), set()).add(task_id)
        for evidence_id in row.get("selected_evidence_ids") or []:
            task_ids_by_evidence_key.setdefault(("evidence", str(evidence_id)), set()).add(task_id)

    duplicate_by_task: dict[str, set[str]] = {}
    for task_ids in task_ids_by_evidence_key.values():
        if len(task_ids) < 2:
            continue
        for task_id in task_ids:
            duplicate_by_task.setdefault(task_id, set()).update(task_ids - {task_id})

    linked_rows: list[dict[str, object]] = []
    for row in rows:
        task_id = str(row.get("task_id") or "")
        linked = dict(row)
        linked["duplicate_with_tasks"] = sorted(duplicate_by_task.get(task_id, set()))
        linked_rows.append(linked)
    return linked_rows


def _build_task_evidence_metrics(rows: list[dict[str, object]]) -> dict[str, object]:
    scoped_rows = [
        row for row in rows if row.get("task_id") != "T_SYN"
    ]
    task_count = len(scoped_rows)
    retrieved_total = sum(int(row.get("retrieved_chunk_count") or 0) for row in scoped_rows)
    selected_total = sum(int(row.get("writer_selected_chunk_count") or 0) for row in scoped_rows)
    cited_total = sum(int(row.get("cited_chunk_count") or 0) for row in scoped_rows)
    return {
        "task_count": task_count,
        "avg_queries_per_task": _safe_average(
            [len(row.get("queries") or []) for row in scoped_rows]
        ),
        "retrieved_chunks_per_task": _safe_average(
            [int(row.get("retrieved_chunk_count") or 0) for row in scoped_rows]
        ),
        "selected_chunks_per_task": _safe_average(
            [int(row.get("writer_selected_chunk_count") or 0) for row in scoped_rows]
        ),
        "cited_chunks_per_task": _safe_average(
            [int(row.get("cited_chunk_count") or 0) for row in scoped_rows]
        ),
        "task_evidence_precision": selected_total / retrieved_total if retrieved_total else 0.0,
        "coverage_gap_count_before_repair": sum(
            len(row.get("coverage_gap_before") or []) for row in scoped_rows
        ),
        "coverage_gap_count_after_repair": sum(
            len(row.get("coverage_gap_after") or []) for row in scoped_rows
        ),
        "duplicate_task_ratio": (
            len([row for row in scoped_rows if row.get("duplicate_with_tasks")]) / task_count
            if task_count
            else 0.0
        ),
        "retrieved_chunk_count": retrieved_total,
        "writer_selected_chunk_count": selected_total,
        "cited_chunk_count": cited_total,
    }


def _safe_average(values: list[int]) -> float:
    return sum(values) / len(values) if values else 0.0


def write_final_context(final_context: str, output_path: str) -> None:
    """Persist a markdown snapshot of aggregated DAG context."""

    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(final_context, encoding="utf-8")
