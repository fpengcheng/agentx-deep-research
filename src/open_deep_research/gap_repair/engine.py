"""Coverage gap repair engine."""

from __future__ import annotations

from typing import Any

from open_deep_research.configuration import Configuration
from open_deep_research.coverage.schemas import CoverageTrace
from open_deep_research.evidence import (
    EvidenceStore,
    chunk_search_results,
    determine_initial_evidence_quality,
)
from open_deep_research.evidence.schema import RetrievalResult, SearchResult
from open_deep_research.gap_repair.schemas import (
    GapRepairRecord,
    GapRepairSummary,
    GapRepairTask,
)
from open_deep_research.retrieval import RetrievalBroker, RetrievalRequest
from open_deep_research.retrieval.schemas import RetrievalTrace


def _run_id_from_config(config: dict[str, Any], fallback: str = "default") -> str:
    config_dict = config.get("configurable", {}) or {}
    run_id = str(config_dict.get("thread_id") or config_dict.get("run_id") or "").strip()
    return run_id or fallback


def build_gap_repair_tasks(
    *,
    coverage_trace: CoverageTrace,
    max_items: int,
    max_rounds: int,
    preferred_source_families: list[str],
) -> list[GapRepairTask]:
    """Select high-priority coverage gaps and turn them into repair tasks."""

    tasks: list[GapRepairTask] = []
    for item in coverage_trace.items:
        if item.priority != "high" or item.status not in {
            "weak",
            "missing",
            "contradicted",
        }:
            continue
        follow_up_query = " ".join(
            [
                item.description,
                item.category,
                item.gap_reason or "",
                "credible evidence sources",
            ]
        ).strip()
        tasks.append(
            GapRepairTask(
                repair_id=f"GAP_{item.coverage_id}",
                coverage_id=item.coverage_id,
                gap_type=item.status,
                gap_reason=item.gap_reason or "High-priority coverage gap.",
                follow_up_queries=[follow_up_query],
                preferred_source_families=list(preferred_source_families),
                max_rounds=max_rounds,
                parent_task_ids=list(item.assigned_task_ids),
            )
        )
        if len(tasks) >= max_items:
            break
    return tasks


async def run_gap_repair(
    *,
    coverage_trace: CoverageTrace,
    configurable: Configuration,
    config: dict[str, Any],
    retrieval_gateway: Any | None = None,
) -> GapRepairSummary:
    """Run one bounded repair pass and write new evidence into Evidence Memory."""

    repair_tasks = build_gap_repair_tasks(
        coverage_trace=coverage_trace,
        max_items=configurable.max_gap_repair_items,
        max_rounds=configurable.max_gap_repair_rounds,
        preferred_source_families=configurable.gap_repair_source_families,
    )
    store = EvidenceStore(configurable.evidence_store_path)
    records: list[GapRepairRecord] = []
    run_id = _run_id_from_config(config)

    for repair_task in repair_tasks:
        new_evidence_ids: list[int] = []
        error = None
        broker_trace = None
        retrieval_status = "failed"
        provider = "none"
        source_count = 0
        try:
            query = repair_task.follow_up_queries[0]
            if retrieval_gateway is not None:
                gateway_results = await retrieval_gateway.retrieve(
                    run_id=run_id,
                    attempt_id="",
                    task_id=repair_task.repair_id,
                    query=query,
                    coverage_ids=[repair_task.coverage_id],
                    preferred_source_families=repair_task.preferred_source_families,
                    allowed_document_ids=[],
                    allow_external_search=getattr(retrieval_gateway, 'allow_external_search', configurable.allow_external_search),
                )
                search_results = [
                    SearchResult(
                        title=r.get("title", ""),
                        url=r.get("source_url") or r.get("url", ""),
                        snippet=r.get("content", ""),
                        provider="workspace",
                        score=r.get("score", 0.0),
                    )
                    for r in gateway_results
                ]
                retrieval = RetrievalResult(
                    task_id=repair_task.repair_id,
                    query=query,
                    provider="workspace",
                    retrieval_status="success" if len(search_results) > 0 else "failed",
                    fallback_used=False,
                    source_count=len(search_results),
                    effective_source_count=len(search_results),
                    results=search_results,
                )
                trace_obj = RetrievalTrace(
                    task_id=repair_task.repair_id,
                    task_type="gap_repair",
                    coverage_ids=[repair_task.coverage_id],
                    preferred_source_families=repair_task.preferred_source_families,
                    actual_source_families=["local"],
                    provider_by_family={"local": "workspace"},
                    retrieval_status=retrieval.retrieval_status,
                )
                broker_trace = trace_obj.to_dict()
                retrieval_status = retrieval.retrieval_status
                provider = retrieval.provider
                source_count = retrieval.source_count
            else:
                broker = RetrievalBroker(configurable=configurable, config=config)
                broker_result = await broker.retrieve(
                    RetrievalRequest(
                        run_id=run_id,
                        task_id=repair_task.repair_id,
                        coverage_ids=[repair_task.coverage_id],
                        task_type="gap_repair",
                        query=query,
                        preferred_source_families=repair_task.preferred_source_families,
                        max_results_per_family=configurable.max_results_per_source_family,
                        require_external_sources=True,
                        allow_memory_recall=True,
                    )
                )
                retrieval = broker_result.retrieval
                broker_trace = broker_result.trace.to_dict()
                retrieval_status = retrieval.retrieval_status
                provider = retrieval.provider
                source_count = retrieval.source_count
            store.add_retrieval_run(
                task_id=repair_task.repair_id,
                query=query,
                provider=retrieval.provider,
                retrieval_status=retrieval.retrieval_status,
                fallback_used=retrieval.fallback_used,
                source_count=retrieval.source_count,
                effective_source_count=retrieval.effective_source_count,
                search_errors=retrieval.search_errors,
            )
            candidates = chunk_search_results(
                task_id=repair_task.repair_id,
                query=query,
                results=retrieval.results,
            )
            for candidate in candidates:
                candidate_payload = candidate.to_dict()
                initial_quality, initial_reason = determine_initial_evidence_quality(
                    retrieval_status=retrieval.retrieval_status,
                    evidence={
                        **candidate_payload,
                        "is_external_source": (
                            candidate.search_provider not in ("workspace", "workspace_fts5", "local_mock")
                        ),
                    },
                )
                evidence_id = store.add_evidence(
                    task_id=candidate.task_id,
                    query=candidate.query,
                    source_url=candidate.source_url,
                    title=candidate.title,
                    chunk_text=candidate.chunk_text,
                    summary=candidate.summary,
                    search_provider=candidate.search_provider,
                    retrieval_status=retrieval.retrieval_status,
                    evidence_quality=initial_quality,
                    evidence_quality_reason=initial_reason,
                    is_external_source=(
                        candidate.search_provider not in ("workspace", "workspace_fts5", "local_mock")
                    ),
                    selected_stage="gap_repair",
                    selected_for_writer=True,
                    relevance_score=None,
                    mmr_score=None,
                    embedding_path=f"{configurable.embedding_provider}:{configurable.embedding_model}",
                    score=candidate.score,
                    metadata={
                        "coverage_ids": [repair_task.coverage_id],
                        "source_stage": "gap_repair",
                        "gap_type": repair_task.gap_type,
                        "source_family": (
                            broker_trace["actual_source_families"][0]
                            if broker_trace
                            and broker_trace.get("actual_source_families")
                            else candidate.search_provider
                        ),
                    },
                )
                new_evidence_ids.append(evidence_id)
        except Exception as exc:
            error = str(exc)

        records.append(
            GapRepairRecord(
                repair_task=repair_task,
                retrieval_status=retrieval_status,
                provider=provider,
                source_count=source_count,
                new_evidence_ids=new_evidence_ids,
                error=error,
                retrieval_broker_trace=broker_trace,
            )
        )

    return GapRepairSummary(
        attempted_repairs=len(records),
        successful_repairs=len(
            [record for record in records if record.new_evidence_ids and not record.error]
        ),
        new_evidence_count=sum(len(record.new_evidence_ids) for record in records),
        records=records,
    )
