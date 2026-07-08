"""RAG-specific metrics for document-backed evidence traces."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path
from statistics import median
from typing import Any

from open_deep_research.evidence import EvidenceChunkRecord, EvidenceStore
from open_deep_research.evidence.source_gate import (
    SourceGateRejectReason,
    explain_chunk_writer_eligibility,
    is_chunk_writer_eligible,
)
from open_deep_research.writer.citation_renderer import (
    extract_chunk_citation_markers,
    render_chunk_citations,
)

SUPPORTIVE_LABELS = {"supported", "partially_supported"}
UNSUPPORTED_LABELS = {"unsupported", "refuted", "needs_more_context", "source_constraint_violation"}
WEAK_SUPPORT_LABELS = {"weakly_supported", "partially_supported"}


@dataclass
class RAGMetrics:
    """Compact RAG quality metrics for one run/report."""

    run_id: str
    rag_profile: str
    total_evidence_count: int
    full_text_evidence_count: int
    full_text_evidence_ratio: float
    snippet_only_evidence_ratio: float
    fetch_success_rate: float
    fetch_failure_rate: float
    parser_success_rate: float
    avg_fetch_time_ms: float
    p95_fetch_time_ms: float
    cache_hit_rate: float
    content_type_distribution: dict[str, int]
    oversized_document_count: int
    html_low_content_ratio: float
    pdf_empty_page_ratio_avg: float
    clean_raw_ratio_avg: float
    parser_warning_count: int
    num_documents: int
    num_chunks: int
    num_retrieval_events: int
    avg_chunk_tokens: float
    p50_chunk_tokens: float
    p95_chunk_tokens: float
    low_content_chunk_ratio: float
    duplicate_chunk_ratio: float
    section_title_coverage: float
    page_num_coverage: float
    parent_chunk_count: int
    child_chunk_count: int
    table_chunk_count: int
    block_integrity_avg: float
    size_compliance_avg: float
    retrieved_chunk_count: int
    eligible_chunk_count: int
    compressed_chunk_count: int
    writer_selected_chunk_count: int
    cited_chunk_count: int
    claim_bound_chunk_count: int
    task_count: int
    avg_queries_per_task: float
    retrieved_chunks_per_task: float
    selected_chunks_per_task: float
    cited_chunks_per_task: float
    task_evidence_precision: float
    coverage_gap_count_before_repair: int
    coverage_gap_count_after_repair: int
    duplicate_task_ratio: float
    dropped_by_low_content: int
    dropped_by_source_constraint: int
    dropped_by_source_family: int
    dropped_by_low_score: int
    dropped_by_mmr_redundancy: int
    dropped_by_document_limit: int
    dropped_by_domain_limit: int
    dropped_by_writer_budget: int
    raw_candidate_count: int
    rejected_by_low_content: int
    rejected_by_source_constraint: int
    rejected_by_source_family: int
    rejected_by_missing_metadata: int
    eligible_candidate_count: int
    source_gate_recall_loss_estimate: float
    unique_document_count_in_writer: int
    unique_domain_count_in_writer: int
    claim_count: int
    cited_claim_count: int
    supported_claim_count: int
    partially_supported_claim_count: int
    unsupported_claim_count: int
    refuted_claim_count: int
    claim_support_rate: float
    unsupported_claim_rate: float
    claims_requiring_citation: int
    claims_bound_by_marker: int
    claims_bound_by_retriever: int
    claims_bound_by_legacy: int
    claims_bound_by_active_search: int
    claims_without_binding: int
    binding_method_counts: dict[str, int]
    citation_marker_count: int
    valid_citation_marker_count: int
    invalid_citation_marker_count: int
    citation_validity_rate: float | None
    cited_document_count: int
    cited_domain_count: int
    cited_chunks_with_page_num_ratio: float
    source_compliance_rate: float
    unsupported_before_repair: int
    unsupported_after_repair: int
    weakly_supported_before_repair: int
    weakly_supported_after_repair: int
    claims_deleted: int
    claims_downgraded: int
    claims_repaired_with_new_evidence: int
    gap_repair_attempt_count: int
    gap_repair_success_count: int
    gap_repair_success_rate: float
    average_chunks_per_claim: float
    retrieval_event_count: int
    total_runtime_seconds: float
    search_call_count: int
    fetched_document_count: int
    parsed_pdf_count: int
    embedding_call_count: int
    llm_call_count: int
    verifier_call_count: int
    active_search_call_count: int
    token_usage: dict[str, int]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def compute_rag_metrics(
    *,
    store: EvidenceStore,
    run_id: str,
    final_report: str = "",
    rag_profile: str = "unknown",
    compression_trace: list[dict[str, Any]] | dict[str, Any] | None = None,
    task_evidence_metrics: dict[str, Any] | None = None,
) -> RAGMetrics:
    """Compute document/chunk RAG metrics from current evidence store state."""

    evidence_rows = store.list_evidence(selected_for_writer_only=False)
    full_text_count = len(
        [
            row
            for row in evidence_rows
            if (row.get("metadata") or {}).get("fulltext_ingestion")
            or (row.get("metadata") or {}).get("chunk_id")
        ]
    )
    claims = store.get_claims(run_id)
    supports = store.get_claim_supports_for_run(run_id)
    documents = store.list_documents()
    chunks = store.list_chunks()
    chunk_scores = store.get_chunk_scores_for_run(run_id)
    binding_metrics = _claim_binding_metrics(claims=claims, supports=supports)
    supportive_claims = {
        support.claim_id for support in supports if support.support_label in SUPPORTIVE_LABELS
    }
    partially_supported_claims = {
        support.claim_id for support in supports if support.support_label == "partially_supported"
    }
    unsupported_claims = {
        support.claim_id for support in supports if support.support_label in UNSUPPORTED_LABELS
    }
    refuted_claims = {
        support.claim_id for support in supports if support.support_label == "refuted"
    }
    renderer_result = render_chunk_citations(final_report, store=store)
    cited_claim_count = _count_cited_claim_like_sentences(final_report)
    trace = store.export_rag_trace(run_id)
    retrieval_events = trace["retrieval_events"]
    ingestion_metrics = _ingestion_metrics(
        documents=documents,
        retrieval_events=retrieval_events,
    )
    chunk_metrics = _chunk_metrics(chunks)
    funnel_metrics = _evidence_funnel_metrics(
        store=store,
        chunk_scores=chunk_scores,
        supports=supports,
        renderer_result=renderer_result,
        compression_trace=compression_trace,
    )
    task_metrics = _task_evidence_metrics(task_evidence_metrics)
    source_gate_metrics = _source_gate_metrics(
        documents=documents,
        chunks=chunks,
    )
    cost_metrics = _cost_metrics(
        documents=documents,
        retrieval_events=retrieval_events,
        chunk_scores=chunk_scores,
    )
    repair_metrics = _repair_metrics(supports=supports)
    gap_repair_attempt_count, gap_repair_success_count = _count_gap_repair_events(
        retrieval_events
    )
    selected_pairs = store.list_writer_selected_chunks_for_run(run_id)
    unique_document_ids = {
        pair["document"].document_id
        for pair in selected_pairs
    }
    unique_domains = {
        pair["document"].domain
        for pair in selected_pairs
        if pair["document"].domain
    }
    writer_selected_chunk_count = len(selected_pairs) or int(
        trace["counts"]["writer_selected_chunks"]
    )
    citation_validity_rate = renderer_result.citation_validity_rate
    source_compliance_rate = _source_compliance_rate(
        final_report=final_report,
        store=store,
    )
    return RAGMetrics(
        run_id=run_id,
        rag_profile=rag_profile,
        total_evidence_count=len(evidence_rows),
        full_text_evidence_count=full_text_count,
        full_text_evidence_ratio=_safe_ratio(full_text_count, len(evidence_rows)),
        snippet_only_evidence_ratio=_safe_ratio(
            len(evidence_rows) - full_text_count,
            len(evidence_rows),
        ),
        **ingestion_metrics,
        num_documents=int(trace["counts"]["documents"]),
        num_chunks=int(trace["counts"]["chunks"]),
        num_retrieval_events=int(trace["counts"]["retrieval_events"]),
        **chunk_metrics,
        **funnel_metrics,
        **task_metrics,
        **source_gate_metrics,
        writer_selected_chunk_count=writer_selected_chunk_count,
        unique_document_count_in_writer=len(unique_document_ids),
        unique_domain_count_in_writer=len(unique_domains),
        claim_count=len(claims),
        cited_claim_count=cited_claim_count,
        supported_claim_count=len(supportive_claims),
        partially_supported_claim_count=len(partially_supported_claims),
        unsupported_claim_count=len(unsupported_claims),
        refuted_claim_count=len(refuted_claims),
        claim_support_rate=_safe_ratio(len(supportive_claims), len(claims)),
        unsupported_claim_rate=_safe_ratio(len(unsupported_claims), len(claims)),
        **binding_metrics,
        citation_marker_count=renderer_result.marker_count,
        valid_citation_marker_count=renderer_result.valid_marker_count,
        invalid_citation_marker_count=renderer_result.invalid_marker_count,
        citation_validity_rate=citation_validity_rate,
        cited_document_count=len(renderer_result.cited_document_ids),
        cited_domain_count=renderer_result.cited_domain_count,
        cited_chunks_with_page_num_ratio=_safe_ratio(
            len(
                [
                    reference
                    for reference in renderer_result.references
                    if reference.page_num is not None or reference.page_range
                ]
            ),
            len(renderer_result.references),
        ),
        source_compliance_rate=source_compliance_rate,
        **repair_metrics,
        gap_repair_attempt_count=gap_repair_attempt_count,
        gap_repair_success_count=gap_repair_success_count,
        gap_repair_success_rate=_safe_ratio(
            gap_repair_success_count,
            gap_repair_attempt_count,
        ),
        average_chunks_per_claim=_safe_ratio(len(supports), len(claims)),
        retrieval_event_count=int(trace["counts"]["retrieval_events"]),
        **cost_metrics,
    )


def write_rag_metrics(
    *,
    metrics: RAGMetrics,
    output_path: str | Path,
) -> None:
    """Write metrics JSON artifact."""

    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(metrics.to_dict(), ensure_ascii=False, indent=2, sort_keys=True),
        encoding="utf-8",
    )


def _safe_ratio(numerator: int, denominator: int) -> float:
    if denominator <= 0:
        return 0.0
    return numerator / denominator


def _safe_float_ratio(numerator: float, denominator: float) -> float:
    if denominator <= 0:
        return 0.0
    return numerator / denominator


def _ingestion_metrics(
    *,
    documents,
    retrieval_events: list[dict[str, Any]],
) -> dict[str, Any]:
    candidate_count = sum(int(event.get("num_candidates") or 0) for event in retrieval_events)
    fetched_count = sum(int(event.get("num_fetched") or 0) for event in retrieval_events)
    documents_written = sum(
        int(event.get("num_documents_written") or 0) for event in retrieval_events
    )
    parser_success_denominator = fetched_count or documents_written
    html_documents = [
        document
        for document in documents
        if "html" in str(document.content_type or "").lower()
    ]
    low_content_html = [
        document
        for document in html_documents
        if bool(document.metadata.get("low_content"))
    ]
    pdf_empty_ratios: list[float] = []
    clean_raw_ratios: list[float] = []
    fetch_times_ms: list[float] = []
    cache_hit_count = 0
    documents_with_cache_signal = 0
    content_type_distribution: dict[str, int] = {}
    oversized_document_count = 0
    parser_warning_count = 0
    for document in documents:
        normalized_content_type = _normalize_content_type(document.content_type)
        content_type_distribution[normalized_content_type] = (
            content_type_distribution.get(normalized_content_type, 0) + 1
        )
        fetch_trace = _nested_dict(document.metadata.get("fetch_trace"))
        fetch_time_ms = _first_number(
            fetch_trace or document.metadata,
            ["fetch_time_ms", "fetch_ms", "fetch_time"],
        )
        if fetch_time_ms is not None:
            fetch_times_ms.append(float(fetch_time_ms))
        if "cache_hit" in fetch_trace or "cache_hit" in document.metadata:
            documents_with_cache_signal += 1
            cache_hit_count += int(
                bool(fetch_trace.get("cache_hit", document.metadata.get("cache_hit")))
            )
        raw_size_bytes = _first_number(
            fetch_trace or document.metadata,
            ["raw_size_bytes", "raw_bytes", "content_size_bytes"],
        )
        if bool(
            fetch_trace.get("oversized_document")
            or document.metadata.get("oversized_document")
            or document.metadata.get("oversized")
        ):
            oversized_document_count += 1
        elif raw_size_bytes is not None and bool(
            document.metadata.get("max_size_bytes")
            or fetch_trace.get("max_size_bytes")
        ):
            max_size_bytes = _first_number(
                fetch_trace | document.metadata,
                ["max_size_bytes"],
            )
            if max_size_bytes is not None and raw_size_bytes > max_size_bytes:
                oversized_document_count += 1
        parse_quality = _nested_dict(document.metadata.get("parse_quality"))
        parser_warning_count += int(parse_quality.get("warning_count") or 0)
        raw_chars = _first_number(
            document.metadata,
            ["raw_char_count", "raw_chars", "raw_length"],
        )
        clean_chars = _first_number(
            document.metadata,
            ["clean_char_count", "clean_chars", "clean_length"],
        )
        if raw_chars and clean_chars is not None:
            clean_raw_ratios.append(_safe_float_ratio(float(clean_chars), float(raw_chars)))
        pdf_trace = _nested_dict(document.metadata.get("pdf_parse_trace"))
        inspection = _nested_dict(pdf_trace.get("inspection"))
        empty_ratio = _first_number(
            inspection,
            ["empty_page_ratio", "pdf_empty_page_ratio"],
        )
        if empty_ratio is not None:
            pdf_empty_ratios.append(float(empty_ratio))
        parser_warning_count += int(pdf_trace.get("warning_count") or 0)

    return {
        "fetch_success_rate": _safe_ratio(fetched_count, candidate_count),
        "fetch_failure_rate": 1.0 - _safe_ratio(fetched_count, candidate_count)
        if candidate_count
        else 0.0,
        "parser_success_rate": _safe_ratio(len(documents), parser_success_denominator),
        "avg_fetch_time_ms": _average(fetch_times_ms),
        "p95_fetch_time_ms": _percentile_float(fetch_times_ms, 0.95),
        "cache_hit_rate": _safe_ratio(cache_hit_count, documents_with_cache_signal),
        "content_type_distribution": content_type_distribution,
        "oversized_document_count": oversized_document_count,
        "html_low_content_ratio": _safe_ratio(len(low_content_html), len(html_documents)),
        "pdf_empty_page_ratio_avg": _average(pdf_empty_ratios),
        "clean_raw_ratio_avg": _average(clean_raw_ratios),
        "parser_warning_count": parser_warning_count,
    }


def _chunk_metrics(chunks: list[EvidenceChunkRecord]) -> dict[str, Any]:
    token_counts = [chunk.token_count for chunk in chunks]
    quality_values = [_nested_dict(chunk.metadata.get("quality")) for chunk in chunks]
    low_content_count = len(
        [
            chunk
            for chunk, quality in zip(chunks, quality_values, strict=False)
            if bool(chunk.metadata.get("low_content") or quality.get("low_content"))
        ]
    )
    duplicate_ratios = [
        float(quality.get("duplicate_ratio"))
        for quality in quality_values
        if isinstance(quality.get("duplicate_ratio"), int | float)
    ]
    block_integrity_values = [
        float(quality.get("block_integrity", chunk.metadata.get("block_integrity")))
        for chunk, quality in zip(chunks, quality_values, strict=False)
        if isinstance(
            quality.get("block_integrity", chunk.metadata.get("block_integrity")),
            int | float,
        )
    ]
    size_compliance_values = [
        float(quality.get("size_compliance"))
        for quality in quality_values
        if isinstance(quality.get("size_compliance"), int | float)
    ]
    return {
        "avg_chunk_tokens": _average([float(value) for value in token_counts]),
        "p50_chunk_tokens": float(median(token_counts)) if token_counts else 0.0,
        "p95_chunk_tokens": _percentile(token_counts, 0.95),
        "low_content_chunk_ratio": _safe_ratio(low_content_count, len(chunks)),
        "duplicate_chunk_ratio": _average(duplicate_ratios),
        "section_title_coverage": _safe_ratio(
            len([chunk for chunk in chunks if _chunk_has_section_context(chunk)]),
            len(chunks),
        ),
        "page_num_coverage": _safe_ratio(
            len([chunk for chunk in chunks if _chunk_has_page_context(chunk)]),
            len(chunks),
        ),
        "parent_chunk_count": len(
            [chunk for chunk in chunks if chunk.metadata.get("chunk_level") == "parent"]
        ),
        "child_chunk_count": len(
            [chunk for chunk in chunks if chunk.metadata.get("chunk_level") == "child"]
        ),
        "table_chunk_count": len(
            [chunk for chunk in chunks if _chunk_has_table_context(chunk)]
        ),
        "block_integrity_avg": _average(block_integrity_values),
        "size_compliance_avg": _average(size_compliance_values),
    }


def _chunk_has_section_context(chunk: EvidenceChunkRecord) -> bool:
    section_path = chunk.metadata.get("section_path")
    return bool(chunk.section_title or section_path)


def _chunk_has_page_context(chunk: EvidenceChunkRecord) -> bool:
    page_range = chunk.metadata.get("page_range")
    return bool(chunk.page_num is not None or page_range)


def _chunk_has_table_context(chunk: EvidenceChunkRecord) -> bool:
    block_types = chunk.metadata.get("block_types") or []
    return bool(
        int(chunk.metadata.get("table_count") or 0) > 0
        or "table" in block_types
    )


def _evidence_funnel_metrics(
    *,
    store: EvidenceStore,
    chunk_scores,
    supports,
    renderer_result,
    compression_trace: list[dict[str, Any]] | dict[str, Any] | None,
) -> dict[str, Any]:
    scored_chunk_ids = {score.chunk_id for score in chunk_scores}
    eligible_chunk_ids: set[str] = set()
    for chunk_id in scored_chunk_ids:
        chunk = store.get_chunk(chunk_id)
        if chunk is None:
            continue
        document = store.get_document(chunk.document_id)
        if document and is_chunk_writer_eligible(chunk=chunk, document=document):
            eligible_chunk_ids.add(chunk_id)
    compressed_chunk_ids = {
        score.chunk_id
        for score in chunk_scores
        if _stage_looks_compressed(score.selected_stage)
    }
    return {
        "retrieved_chunk_count": len(scored_chunk_ids),
        "eligible_chunk_count": len(eligible_chunk_ids),
        "compressed_chunk_count": len(compressed_chunk_ids),
        "cited_chunk_count": len(renderer_result.cited_chunk_ids),
        "claim_bound_chunk_count": len({support.chunk_id for support in supports}),
        **_compression_drop_metrics(compression_trace),
    }


def _source_gate_metrics(
    *,
    documents,
    chunks: list[EvidenceChunkRecord],
) -> dict[str, Any]:
    documents_by_id = {document.document_id: document for document in documents}
    rejected_by_low_content = 0
    rejected_by_source_constraint = 0
    rejected_by_source_family = 0
    rejected_by_missing_metadata = 0
    eligible_candidate_count = 0
    for chunk in chunks:
        decision = explain_chunk_writer_eligibility(
            chunk=chunk,
            document=documents_by_id.get(chunk.document_id),
        )
        if decision.eligible:
            eligible_candidate_count += 1
            continue
        if decision.reason in {
            SourceGateRejectReason.LOW_CONTENT.value,
            SourceGateRejectReason.DOCUMENT_LOW_CONTENT.value,
        }:
            rejected_by_low_content += 1
        elif decision.reason in {
            SourceGateRejectReason.SOURCE_CONSTRAINT_VIOLATION.value,
            SourceGateRejectReason.SOURCE_CONSTRAINT_SCORE_TOO_LOW.value,
        }:
            rejected_by_source_constraint += 1
        elif decision.reason == SourceGateRejectReason.SOURCE_FAMILY_NOT_ALLOWED.value:
            rejected_by_source_family += 1
        elif decision.reason in {
            SourceGateRejectReason.MISSING_DOCUMENT.value,
            SourceGateRejectReason.MISSING_METADATA.value,
        }:
            rejected_by_missing_metadata += 1
    raw_candidate_count = len(chunks)
    rejected_count = (
        rejected_by_low_content
        + rejected_by_source_constraint
        + rejected_by_source_family
        + rejected_by_missing_metadata
    )
    return {
        "raw_candidate_count": raw_candidate_count,
        "rejected_by_low_content": rejected_by_low_content,
        "rejected_by_source_constraint": rejected_by_source_constraint,
        "rejected_by_source_family": rejected_by_source_family,
        "rejected_by_missing_metadata": rejected_by_missing_metadata,
        "eligible_candidate_count": eligible_candidate_count,
        "source_gate_recall_loss_estimate": _safe_ratio(
            rejected_count,
            raw_candidate_count,
        ),
    }


def _compression_drop_metrics(
    compression_trace: list[dict[str, Any]] | dict[str, Any] | None,
) -> dict[str, int]:
    metrics = {
        "dropped_by_low_content": 0,
        "dropped_by_source_constraint": 0,
        "dropped_by_source_family": 0,
        "dropped_by_low_score": 0,
        "dropped_by_mmr_redundancy": 0,
        "dropped_by_document_limit": 0,
        "dropped_by_domain_limit": 0,
        "dropped_by_writer_budget": 0,
    }
    for entry in _compression_trace_entries(compression_trace):
        funnel = entry.get("compression_funnel_trace")
        if not isinstance(funnel, dict) and _looks_like_funnel(entry):
            funnel = entry
        if not isinstance(funnel, dict):
            continue
        _add_drop_reasons(
            metrics,
            drops=_stage_drops(funnel, "after_source_gate"),
            reason_map={
                "low_content": "dropped_by_low_content",
                "document_low_content": "dropped_by_low_content",
                "source_constraint_violation": "dropped_by_source_constraint",
                "source_constraint_score_too_low": "dropped_by_source_constraint",
                "source_family_not_allowed": "dropped_by_source_family",
            },
        )
        _add_drop_reasons(
            metrics,
            drops=_stage_drops(funnel, "after_l1_score"),
            reason_map={"low_score": "dropped_by_low_score"},
        )
        _add_drop_reasons(
            metrics,
            drops=_stage_drops(funnel, "after_mmr"),
            reason_map={"mmr_redundant": "dropped_by_mmr_redundancy"},
        )
        _add_drop_reasons(
            metrics,
            drops=_stage_drops(funnel, "after_writer_limits"),
            reason_map={
                "document_limit": "dropped_by_document_limit",
                "domain_limit": "dropped_by_domain_limit",
                "writer_budget": "dropped_by_writer_budget",
            },
        )
    return metrics


def _task_evidence_metrics(payload: dict[str, Any] | None) -> dict[str, Any]:
    metrics = payload if isinstance(payload, dict) else {}
    return {
        "task_count": _coerce_int(metrics.get("task_count")),
        "avg_queries_per_task": _coerce_float(metrics.get("avg_queries_per_task")),
        "retrieved_chunks_per_task": _coerce_float(
            metrics.get("retrieved_chunks_per_task")
        ),
        "selected_chunks_per_task": _coerce_float(
            metrics.get("selected_chunks_per_task")
        ),
        "cited_chunks_per_task": _coerce_float(metrics.get("cited_chunks_per_task")),
        "task_evidence_precision": _coerce_float(
            metrics.get("task_evidence_precision")
        ),
        "coverage_gap_count_before_repair": _coerce_int(
            metrics.get("coverage_gap_count_before_repair")
        ),
        "coverage_gap_count_after_repair": _coerce_int(
            metrics.get("coverage_gap_count_after_repair")
        ),
        "duplicate_task_ratio": _coerce_float(metrics.get("duplicate_task_ratio")),
    }


def _compression_trace_entries(
    compression_trace: list[dict[str, Any]] | dict[str, Any] | None,
) -> list[dict[str, Any]]:
    if isinstance(compression_trace, list):
        return [entry for entry in compression_trace if isinstance(entry, dict)]
    if isinstance(compression_trace, dict):
        return [compression_trace]
    return []


def _looks_like_funnel(entry: dict[str, Any]) -> bool:
    return any(
        stage in entry
        for stage in (
            "retrieved",
            "after_source_gate",
            "after_l1_score",
            "after_mmr",
            "after_writer_limits",
        )
    )


def _stage_drops(funnel: dict[str, Any], stage_name: str) -> list[dict[str, Any]]:
    stage = funnel.get(stage_name)
    if not isinstance(stage, dict):
        return []
    drops = stage.get("dropped")
    return [drop for drop in drops if isinstance(drop, dict)] if isinstance(drops, list) else []


def _add_drop_reasons(
    metrics: dict[str, int],
    *,
    drops: list[dict[str, Any]],
    reason_map: dict[str, str],
) -> None:
    for drop in drops:
        metric_name = reason_map.get(str(drop.get("reason") or ""))
        if metric_name:
            metrics[metric_name] += 1


def _cost_metrics(
    *,
    documents,
    retrieval_events: list[dict[str, Any]],
    chunk_scores,
) -> dict[str, Any]:
    active_search_events = [
        event for event in retrieval_events if _is_gap_repair_event(event)
    ]
    return {
        "total_runtime_seconds": _sum_event_latency(retrieval_events),
        "search_call_count": len(retrieval_events),
        "fetched_document_count": sum(
            int(event.get("num_documents_written") or 0) for event in retrieval_events
        ),
        "parsed_pdf_count": len(
            [
                document
                for document in documents
                if "pdf" in str(document.content_type or "").lower()
                or bool(document.metadata.get("pdf_parse_trace"))
            ]
        ),
        "embedding_call_count": len(chunk_scores),
        "llm_call_count": 0,
        "verifier_call_count": 0,
        "active_search_call_count": len(active_search_events),
        "token_usage": {},
    }


def _claim_binding_metrics(
    *,
    claims,
    supports,
) -> dict[str, Any]:
    supports_by_claim_id: dict[str, list[Any]] = {}
    for support in supports:
        supports_by_claim_id.setdefault(support.claim_id, []).append(support)

    method_counts: dict[str, int] = {}
    bound_by_marker = 0
    bound_by_retriever = 0
    bound_by_legacy = 0
    bound_by_active_search = 0
    without_binding = 0
    for claim in claims:
        claim_supports = supports_by_claim_id.get(claim.claim_id, [])
        if not claim_supports:
            without_binding += 1
            method_counts["none"] = method_counts.get("none", 0) + 1
            continue
        methods = {
            _normalize_binding_method(str(support.binding_method or "legacy_evidence"))
            for support in claim_supports
        }
        method = _preferred_binding_method(methods)
        method_counts[method] = method_counts.get(method, 0) + 1
        if method == "citation_marker":
            bound_by_marker += 1
        elif method == "chunk_retriever":
            bound_by_retriever += 1
        elif method == "active_search":
            bound_by_active_search += 1
        elif method == "legacy_evidence":
            bound_by_legacy += 1

    return {
        "claims_requiring_citation": len(
            [claim for claim in claims if getattr(claim, "requires_citation", True)]
        ),
        "claims_bound_by_marker": bound_by_marker,
        "claims_bound_by_retriever": bound_by_retriever,
        "claims_bound_by_legacy": bound_by_legacy,
        "claims_bound_by_active_search": bound_by_active_search,
        "claims_without_binding": without_binding,
        "binding_method_counts": method_counts,
    }


def _preferred_binding_method(methods: set[str]) -> str:
    normalized = {_normalize_binding_method(method) for method in methods}
    for method in (
        "citation_marker",
        "chunk_retriever",
        "active_search",
        "legacy_evidence",
    ):
        if method in normalized:
            return method
    if normalized:
        return sorted(normalized)[0]
    return "none"


def _normalize_binding_method(method: str) -> str:
    if method in {"embedding", "legacy"}:
        return "legacy_evidence"
    return method


def _repair_metrics(*, supports) -> dict[str, int]:
    pre_labels_by_claim: dict[str, set[str]] = {}
    post_labels_by_claim: dict[str, set[str]] = {}
    repaired_claim_ids: set[str] = set()
    deleted_claim_ids: set[str] = set()
    downgraded_claim_ids: set[str] = set()
    for support in supports:
        pre_label = str(support.pre_repair_label or "")
        post_label = str(support.post_repair_label or support.support_label or "")
        if pre_label:
            pre_labels_by_claim.setdefault(support.claim_id, set()).add(pre_label)
        if post_label:
            post_labels_by_claim.setdefault(support.claim_id, set()).add(post_label)
        if (
            int(support.repair_round or 0) > 0
            and pre_label in UNSUPPORTED_LABELS
            and post_label in SUPPORTIVE_LABELS
        ):
            repaired_claim_ids.add(support.claim_id)
        action = _support_revision_action(support.metadata)
        if action == "delete_claim":
            deleted_claim_ids.add(support.claim_id)
        elif action == "downgrade_claim":
            downgraded_claim_ids.add(support.claim_id)

    return {
        "unsupported_before_repair": _count_claims_with_label(
            pre_labels_by_claim,
            "unsupported",
        ),
        "unsupported_after_repair": _count_claims_with_label(
            post_labels_by_claim,
            "unsupported",
        ),
        "weakly_supported_before_repair": _count_claims_with_any_label(
            pre_labels_by_claim,
            WEAK_SUPPORT_LABELS,
        ),
        "weakly_supported_after_repair": _count_claims_with_any_label(
            post_labels_by_claim,
            WEAK_SUPPORT_LABELS,
        ),
        "claims_deleted": len(deleted_claim_ids),
        "claims_downgraded": len(downgraded_claim_ids),
        "claims_repaired_with_new_evidence": len(repaired_claim_ids),
    }


def _support_revision_action(metadata: Any) -> str:
    if not isinstance(metadata, dict):
        return ""
    action = str(
        metadata.get("required_action")
        or metadata.get("revision_action")
        or metadata.get("action")
        or ""
    ).lower()
    if action in {"delete_claim", "delete"}:
        return "delete_claim"
    if action in {"downgrade_claim", "modify", "downgrade"}:
        return "downgrade_claim"
    return ""


def _count_claims_with_label(
    labels_by_claim: dict[str, set[str]],
    label: str,
) -> int:
    return len(
        [
            claim_id
            for claim_id, labels in labels_by_claim.items()
            if label in labels
        ]
    )


def _count_claims_with_any_label(
    labels_by_claim: dict[str, set[str]],
    labels: set[str],
) -> int:
    return len(
        [
            claim_id
            for claim_id, claim_labels in labels_by_claim.items()
            if claim_labels & labels
        ]
    )


def _nested_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _first_number(payload: dict[str, Any], keys: list[str]) -> float | None:
    for key in keys:
        value = payload.get(key)
        if isinstance(value, int | float):
            return float(value)
    return None


def _coerce_float(value: Any) -> float:
    return float(value) if isinstance(value, int | float) else 0.0


def _coerce_int(value: Any) -> int:
    return int(value) if isinstance(value, int | float) else 0


def _average(values: list[float]) -> float:
    if not values:
        return 0.0
    return sum(values) / len(values)


def _percentile(values: list[int], percentile: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = min(
        len(ordered) - 1,
        max(0, int(round((len(ordered) - 1) * percentile))),
    )
    return float(ordered[index])


def _percentile_float(values: list[float], percentile: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = min(
        len(ordered) - 1,
        max(0, int(round((len(ordered) - 1) * percentile))),
    )
    return float(ordered[index])


def _normalize_content_type(content_type: str | None) -> str:
    normalized = str(content_type or "unknown").split(";", maxsplit=1)[0].strip().lower()
    return normalized or "unknown"


def _stage_looks_compressed(stage: str | None) -> bool:
    normalized = str(stage or "").lower()
    return any(
        marker in normalized
        for marker in ["compressed", "compression", "l1", "l2", "l3", "mmr"]
    )


def _sum_event_latency(events: list[dict[str, Any]]) -> float:
    total = 0.0
    for event in events:
        metadata = event.get("metadata") if isinstance(event.get("metadata"), dict) else {}
        latency = metadata.get("latency_seconds") or metadata.get("latency")
        if isinstance(latency, int | float):
            total += float(latency)
    return total


def _source_compliance_rate(
    *,
    final_report: str,
    store: EvidenceStore,
) -> float:
    markers = extract_chunk_citation_markers(final_report)
    if not markers:
        return 1.0
    resolved_marker_count = 0
    compliant_marker_count = 0
    for chunk_id in markers:
        chunk = store.get_chunk(chunk_id)
        if chunk is None:
            continue
        document = store.get_document(chunk.document_id)
        if document is None:
            continue
        resolved_marker_count += 1
        if is_chunk_writer_eligible(chunk=chunk, document=document):
            compliant_marker_count += 1
    if resolved_marker_count == 0:
        return 0.0
    return compliant_marker_count / resolved_marker_count


def _count_gap_repair_events(events: list[dict[str, Any]]) -> tuple[int, int]:
    repair_events = [
        event
        for event in events
        if _is_gap_repair_event(event)
    ]
    successes = [
        event
        for event in repair_events
        if int(event.get("num_chunks_written") or 0) > 0
        or int(event.get("num_documents_written") or 0) > 0
    ]
    return len(repair_events), len(successes)


def _is_gap_repair_event(event: dict[str, Any]) -> bool:
    provider = str(event.get("provider") or "")
    metadata = event.get("metadata") or {}
    source_stage = str(metadata.get("source_stage") or "")
    return (
        provider == "active_search_fulltext_ingestion"
        or bool(metadata.get("active_search_run_id"))
        or source_stage in {"red_blue_active_search", "claim_level_gap_repair"}
    )


def _count_cited_claim_like_sentences(text: str) -> int:
    if not text:
        return 0
    count = 0
    for sentence in text.replace("\n", " ").split("."):
        if "[[cite:" in sentence:
            count += 1
    return count
