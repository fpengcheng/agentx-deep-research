"""Standard-mode active evidence seeking for the Red-Blue verifier."""

from __future__ import annotations

import asyncio
import time
import uuid
from pathlib import Path
from typing import Any

from langchain_core.runnables import RunnableConfig

from open_deep_research.configuration import Configuration
from open_deep_research.evidence import (
    ChunkScoreRecord,
    EvidenceStore,
    ProviderRouter,
    RetrievalEventRecord,
    SearchResult,
    chunk_search_results,
    determine_initial_evidence_quality,
)
from open_deep_research.ingestion import (
    AdaptiveChunkConfig,
    AdaptiveEvidenceChunker,
    DocumentFetcher,
    DocumentIngestionPipeline,
    PDFParserRouterConfig,
    VlmMediaEnhancer,
)
from open_deep_research.retrieval.providers.base import SearchResultCandidate
from open_deep_research.utils import get_config_value
from open_deep_research.verifier.schemas import (
    ActiveSearchCandidate,
    ActiveSearchRecord,
    ActiveSearchResult,
    AtomicClaim,
    ClaimEvidenceBinding,
    RedVerdict,
    RuleScanResult,
    SourceLifecycleCandidate,
)
from open_deep_research.vlm import build_vision_model_provider

ACTIVE_SEARCH_PRIORITY = {
    "unsupported_high": 100,
    "no_evidence": 90,
    "citation_missing": 80,
    "weakly_supported": 70,
    "needs_more_context": 65,
    "source_constraint_violation": 65,
    "citation_mismatch": 60,
    "low_quality_evidence": 50,
    "overclaim_risk": 40,
}


def _main_run_id(config: RunnableConfig, fallback: str) -> str:
    config_dict = config.get("configurable", {}) if isinstance(config, dict) else {}
    return str(config_dict.get("thread_id") or config_dict.get("run_id") or fallback)


def claim_repair_source_stage(configurable: Configuration) -> str:
    """Return the evidence stage used for verifier-triggered claim repair."""

    if configurable.enable_claim_level_gap_repair:
        return "claim_level_gap_repair"
    return configurable.red_blue_active_search_source_stage


def _source_family_from_result(result: SearchResult) -> str:
    raw_family = None
    if result.raw:
        raw_family = result.raw.get("source_family") or result.raw.get("source_type")
    if isinstance(raw_family, str) and raw_family:
        return raw_family
    if result.url.startswith("http"):
        return "web"
    return "unknown"


def _unique_strings(values: list[str | None]) -> list[str]:
    return list(dict.fromkeys(value for value in values if value))


def _build_active_search_query_constraint_trace(
    *,
    query: str,
    results: list[SearchResult],
    retrieval_provider: str,
    source_stage: str,
    claim_id: str,
    configurable: Configuration,
) -> dict[str, Any]:
    actual_source_families = _unique_strings(
        [_source_family_from_result(result) for result in results]
    )
    selected_providers = _unique_strings(
        [retrieval_provider] + [result.provider for result in results]
    )
    return {
        "query": query,
        "constraints": {
            "claim_id": claim_id,
            "claim_level_gap_repair": configurable.enable_claim_level_gap_repair,
            "source_stage": source_stage,
        },
        "selected_providers": selected_providers,
        "blocked_providers": [],
        "source_policy": source_stage,
        "source_family_requested": [],
        "source_family_allowed": [],
        "actual_source_families": actual_source_families,
        "provider_routing": {
            "retrieval_provider": retrieval_provider,
            "active_search_result_count": len(results),
        },
        "rationale": (
            "Active search full-text ingestion persisted claim repair constraints "
            "and provider routing metadata for this retrieval event."
        ),
    }


def _search_result_to_candidate(
    result: SearchResult,
    *,
    source_family: str,
) -> SearchResultCandidate:
    raw_content = None
    metadata: dict[str, Any] = {}
    if result.raw:
        metadata["raw"] = result.raw
        raw_content_value = result.raw.get("raw_content") or result.raw.get("content")
        raw_content_is_fulltext = any(
            bool(result.raw.get(key))
            for key in (
                "raw_content_is_fulltext",
                "content_is_fulltext",
                "fulltext",
                "is_fulltext",
            )
        )
        if raw_content_value and raw_content_is_fulltext:
            raw_content = str(raw_content_value)
            metadata["raw_content_is_fulltext"] = True
        elif raw_content_value:
            metadata["raw_content_rejected_reason"] = "not_marked_fulltext"
    if result.provider == "local_mock" or "mock.local" in result.url:
        raw_content = "\n\n".join(
            part
            for part in [
                result.title,
                result.snippet,
                f"Source URL: {result.url}",
            ]
            if part
        )
        metadata["content_type"] = "text/plain"
        metadata["raw_content_is_fulltext"] = True
    return SearchResultCandidate(
        title=result.title,
        url=result.url,
        snippet=result.snippet,
        provider=result.provider,
        source_family_hint=source_family,
        raw_content=raw_content,
        metadata=metadata,
    )


def _active_search_candidate_sources(
    *,
    claim_id: str,
    source_stage: str,
    results: list[SearchResult],
    new_evidence_ids: list[str],
    write_back_enabled: bool,
    retrieval_status: str,
    error: str | None,
) -> list[SourceLifecycleCandidate]:
    evidence_ids = list(new_evidence_ids)
    adopted = bool(evidence_ids)
    items: list[SourceLifecycleCandidate] = []
    for index, result in enumerate(results):
        if retrieval_status == "failed":
            decision = "rejected"
            reason = error or "retrieval_failed"
            fetch_status = "provider_error"
        elif adopted:
            decision = "accepted" if index == 0 else "rejected"
            reason = "write_back" if index == 0 else "not_selected_for_write_back"
            fetch_status = "chunked" if index == 0 else "not_fetched"
        elif write_back_enabled:
            decision = "rejected"
            reason = "write_back_produced_no_evidence"
            fetch_status = "not_chunked"
        else:
            decision = "discovered"
            reason = "write_back_disabled"
            fetch_status = "not_fetched"
        items.append(
            SourceLifecycleCandidate(
                url=result.url,
                title=result.title,
                provider=result.provider,
                source_family=_source_family_from_result(result),
                decision=decision,
                decision_reason=reason,
                fetch_status=fetch_status,
                run_source_id=evidence_ids[0] if index == 0 and evidence_ids else None,
                evidence_ids=evidence_ids if index == 0 and evidence_ids else [],
                claim_id=claim_id,
                source_stage=source_stage,
                rank=index + 1,
                score=result.score,
                metadata={"snippet": result.snippet},
            )
        )
    if not items and retrieval_status == "failed":
        items.append(
            SourceLifecycleCandidate(
                decision="rejected",
                decision_reason=error or "retrieval_failed",
                fetch_status="provider_error",
                claim_id=claim_id,
                source_stage=source_stage,
                provider=None,
            )
        )
    return items


def _write_legacy_active_search_row(
    *,
    store: EvidenceStore,
    configurable: Configuration,
    claim_id: str,
    query: str,
    active_search_run_id: str,
    retrieval_status: str,
    task_id: str,
    source_url: str,
    title: str,
    chunk_text: str,
    summary: str,
    search_provider: str,
    score: float,
    metadata: dict[str, Any],
) -> str:
    source_stage = claim_repair_source_stage(configurable)
    initial_quality, initial_reason = determine_initial_evidence_quality(
        retrieval_status=retrieval_status,
        evidence={
            "source_url": source_url,
            "title": title,
            "chunk_text": chunk_text,
            "summary": summary,
            "search_provider": search_provider,
            "score": score,
            "is_external_source": (
                source_url.startswith("http") and search_provider != "local_mock"
            ),
        },
    )
    evidence_id = store.add_evidence(
        task_id=task_id,
        query=query,
        source_url=source_url,
        title=title,
        chunk_text=chunk_text,
        summary=summary,
        search_provider=search_provider,
        retrieval_status=retrieval_status,
        evidence_quality=initial_quality,
        evidence_quality_reason=initial_reason,
        is_external_source=(
            source_url.startswith("http") and search_provider != "local_mock"
        ),
        selected_stage=source_stage,
        selected_for_writer=False,
        relevance_score=None,
        mmr_score=None,
        embedding_path=f"{configurable.embedding_provider}:{configurable.embedding_model}",
        score=score,
        metadata={
            "source_stage": source_stage,
            "claim_level_gap_repair": configurable.enable_claim_level_gap_repair,
            "claim_id": claim_id,
            "fact_check_query": query,
            "active_search_run_id": active_search_run_id,
            **metadata,
        },
    )
    return f"E{evidence_id}"


def _persist_active_search_fulltext_evidence(
    *,
    store: EvidenceStore,
    evidence_db_path: str,
    configurable: Configuration,
    config: RunnableConfig,
    claim_id: str,
    query: str,
    active_search_run_id: str,
    retrieval_provider: str,
    retrieval_status: str,
    results: list[SearchResult],
) -> tuple[list[str], list[SourceLifecycleCandidate]]:
    """Persist active-search results as documents/chunks plus legacy rows."""

    if not results:
        return []

    run_id = _main_run_id(config, active_search_run_id)
    source_stage = claim_repair_source_stage(configurable)
    task_id = f"red_blue_active_search:{claim_id}"
    event_id = f"RET_{uuid.uuid4().hex[:16]}"
    media_enhancer = None
    if configurable.enable_vlm_media_enhancement:
        media_enhancer = VlmMediaEnhancer(
            provider=build_vision_model_provider(
                provider=configurable.vlm_provider,
                model=configurable.vlm_model,
                base_url=configurable.vlm_base_url,
                api_key_env=configurable.vlm_api_key_env,
                timeout_seconds=configurable.vlm_timeout_seconds,
                temperature=configurable.vlm_temperature,
                max_tokens=configurable.vlm_max_tokens,
            ),
            max_media_blocks=configurable.vlm_max_media_per_document,
        )
    pipeline = DocumentIngestionPipeline(
        artifact_dir=Path(evidence_db_path).parent / "artifacts",
        trace_dir=Path(configurable.dag_trace_dir),
        fetcher=DocumentFetcher(
            artifact_dir=Path(evidence_db_path).parent / "artifacts",
            connect_timeout=float(configurable.fetch_connect_timeout_seconds),
            read_timeout=float(configurable.provider_timeout_seconds),
            max_content_size_bytes=configurable.pdf_max_bytes,
            max_retries=max(0, configurable.provider_retry_attempts - 1),
        ),
        chunker=(
            AdaptiveEvidenceChunker(
                AdaptiveChunkConfig(
                    enable_parent_child_chunks=configurable.enable_parent_child_chunks,
                    enable_sentence_window_metadata=configurable.enable_sentence_window_metadata,
                    enable_table_aware_chunking=configurable.enable_table_aware_chunking,
                )
            )
            if configurable.enable_adaptive_evidence_chunker
            else None
        ),
        pdf_router_config=PDFParserRouterConfig(
            enable_grobid_parser=configurable.enable_grobid_parser,
            grobid_server_url=configurable.grobid_server_url,
            enable_marker_parser=configurable.enable_marker_parser,
            marker_command=configurable.marker_command,
            pdf_max_pages=configurable.pdf_max_pages,
            pdf_max_bytes=configurable.pdf_max_bytes,
            pdf_enable_ocr=configurable.pdf_enable_ocr,
        ),
        enable_vlm_media_enhancement=configurable.enable_vlm_media_enhancement,
        media_enhancer=media_enhancer,
    )
    max_documents = max(1, configurable.max_documents_to_fetch_per_task)
    max_chunks_per_document = max(1, configurable.max_chunks_per_document)
    max_chunks_per_domain = max(1, configurable.max_chunks_per_domain)
    max_chunks_total = max(
        1,
        min(
            configurable.max_chunks_for_task_writer,
            configurable.red_blue_active_search_top_k * max_chunks_per_document,
        ),
    )

    documents_written = 0
    chunks_written = 0
    fetched = 0
    failures: list[str] = []
    ingestion_failures: list[dict[str, Any]] = []
    domain_chunk_counts: dict[str, int] = {}
    new_evidence_ids: list[str] = []
    candidate_sources: list[SourceLifecycleCandidate] = []

    for result in results[:max_documents]:
        if len(new_evidence_ids) >= max_chunks_total:
            break

        source_family = _source_family_from_result(result)
        result_evidence_ids: list[str] = []
        ingestion = pipeline.ingest_candidate(
            _search_result_to_candidate(result, source_family=source_family),
            store=store,
            source_family=source_family,
        )
        if ingestion.error:
            failures.append(f"{result.url}: {ingestion.error}")
            ingestion_failures.append(
                _ingestion_failure_trace(
                    url=result.url,
                    provider=result.provider,
                    error=ingestion.error,
                    metadata=ingestion.metadata,
                )
            )
            candidate_sources.append(
                SourceLifecycleCandidate(
                    url=result.url,
                    title=result.title,
                    provider=result.provider,
                    source_family=source_family,
                    decision="fetch_failed",
                    decision_reason=ingestion.error,
                    fetch_status="fetch_failed",
                    claim_id=claim_id,
                    source_stage=source_stage,
                    rank=len(candidate_sources) + 1,
                    score=result.score,
                    metadata={
                        "fetch_trace": (
                            ingestion.metadata.get("fetch_trace", {})
                            if isinstance(ingestion.metadata, dict)
                            else {}
                        )
                    },
                )
            )
            continue
        if ingestion.document is None:
            candidate_sources.append(
                SourceLifecycleCandidate(
                    url=result.url,
                    title=result.title,
                    provider=result.provider,
                    source_family=source_family,
                    decision="rejected",
                    decision_reason="no_document_created",
                    fetch_status="parse_failed",
                    claim_id=claim_id,
                    source_stage=source_stage,
                    rank=len(candidate_sources) + 1,
                    score=result.score,
                )
            )
            continue

        fetched += 1
        if not ingestion.used_cached_document:
            documents_written += 1
            chunks_written += len(ingestion.chunks)

        domain = ingestion.document.domain or result.url
        source_url = ingestion.document.canonical_url or result.url
        title = ingestion.document.title or result.title
        for chunk in ingestion.chunks[:max_chunks_per_document]:
            if len(new_evidence_ids) >= max_chunks_total:
                break
            if domain_chunk_counts.get(domain, 0) >= max_chunks_per_domain:
                continue

            new_evidence_ids.append(
                _write_legacy_active_search_row(
                    store=store,
                    configurable=configurable,
                    claim_id=claim_id,
                    query=query,
                    active_search_run_id=active_search_run_id,
                    retrieval_status=retrieval_status,
                    task_id=task_id,
                    source_url=source_url,
                    title=title,
                    chunk_text=chunk.text,
                    summary=result.snippet or chunk.text[:400],
                    search_provider=result.provider,
                    score=result.score,
                    metadata={
                        "fulltext_ingestion": True,
                        "document_id": ingestion.document.document_id,
                        "chunk_id": chunk.chunk_id,
                        "canonical_url": ingestion.document.canonical_url,
                        "source_family": ingestion.document.source_family,
                        "used_cached_document": ingestion.used_cached_document,
                    },
                )
            )
            result_evidence_ids.append(new_evidence_ids[-1])
            store.write_chunk_scores(
                [
                    ChunkScoreRecord(
                        score_id=f"CS_{uuid.uuid4().hex[:16]}",
                        run_id=run_id,
                        chunk_id=chunk.chunk_id,
                        event_id=event_id,
                        task_id=task_id,
                        relevance_score=result.score,
                        source_constraint_score=ingestion.document.source_constraint_score,
                        final_score=result.score,
                        selected_stage=source_stage,
                        selected_for_writer=False,
                        rationale="Active search full-text chunk persisted for claim re-verification.",
                    )
                ]
            )
            domain_chunk_counts[domain] = domain_chunk_counts.get(domain, 0) + 1
        candidate_sources.append(
            SourceLifecycleCandidate(
                url=source_url,
                title=title,
                provider=result.provider,
                source_family=ingestion.document.source_family or source_family,
                decision="accepted" if result_evidence_ids else "rejected",
                decision_reason=(
                    "write_back"
                    if result_evidence_ids
                    else "no_chunks_selected_for_write_back"
                ),
                fetch_status="chunked" if result_evidence_ids else "not_chunked",
                run_source_id=result_evidence_ids[0] if result_evidence_ids else None,
                evidence_ids=result_evidence_ids,
                claim_id=claim_id,
                source_stage=source_stage,
                rank=len(candidate_sources) + 1,
                score=result.score,
                metadata={
                    "document_id": ingestion.document.document_id,
                    "canonical_url": ingestion.document.canonical_url,
                    "used_cached_document": ingestion.used_cached_document,
                },
            )
        )

    store.write_retrieval_event(
        RetrievalEventRecord(
            event_id=event_id,
            run_id=run_id,
            task_id=task_id,
            query=query,
            provider="active_search_fulltext_ingestion",
            source_family_requested=[],
            source_family_allowed=[],
            timestamp=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            num_candidates=len(results),
            num_fetched=fetched,
            num_documents_written=documents_written,
            num_chunks_written=chunks_written,
            failure_reason="; ".join(failures[:3]) if failures else None,
            metadata={
                "claim_id": claim_id,
                "active_search_run_id": active_search_run_id,
                "source_stage": source_stage,
                "claim_level_gap_repair": configurable.enable_claim_level_gap_repair,
                "retrieval_provider": retrieval_provider,
                "query_constraint_trace": _build_active_search_query_constraint_trace(
                    query=query,
                    results=results,
                    retrieval_provider=retrieval_provider,
                    source_stage=source_stage,
                    claim_id=claim_id,
                    configurable=configurable,
                ),
                "legacy_rows_written": len(new_evidence_ids),
                "fetch_failure_count": len(ingestion_failures),
                "ingestion_failures": ingestion_failures,
            },
        )
    )
    return new_evidence_ids, candidate_sources


def _ingestion_failure_trace(
    *,
    url: str,
    provider: str,
    error: str,
    metadata: dict[str, Any] | None,
) -> dict[str, Any]:
    metadata = metadata or {}
    fetch_trace = metadata.get("fetch_trace")
    return {
        "url": url,
        "provider": provider,
        "error": error,
        "fetch_trace": fetch_trace if isinstance(fetch_trace, dict) else {},
    }


def build_fact_check_query(claim: AtomicClaim) -> str:
    """Build a simple deterministic fact-check query from claim text."""

    parts = [claim.claim_text]
    if claim.section:
        parts.append(claim.section)
    return " ".join(part.strip() for part in parts if part and part.strip())


def _candidate_for_claim(
    *,
    claim: AtomicClaim,
    binding: ClaimEvidenceBinding,
    rule_result: RuleScanResult,
    verdict: RedVerdict,
) -> ActiveSearchCandidate | None:
    del binding
    if verdict.verdict == "supported":
        return None

    if verdict.verdict == "unsupported" and verdict.severity == "high":
        return ActiveSearchCandidate(
            claim_id=claim.claim_id,
            claim_text=claim.claim_text,
            reason="unsupported_high",
            priority=ACTIVE_SEARCH_PRIORITY["unsupported_high"],
            verdict_before_search=verdict.verdict,
            issue_type=verdict.issue_type,
            severity=verdict.severity,
            rule_flags=rule_result.flags,
        )
    if verdict.issue_type == "no_evidence" or "no_evidence" in rule_result.flags:
        return ActiveSearchCandidate(
            claim_id=claim.claim_id,
            claim_text=claim.claim_text,
            reason="no_evidence",
            priority=ACTIVE_SEARCH_PRIORITY["no_evidence"],
            verdict_before_search=verdict.verdict,
            issue_type=verdict.issue_type,
            severity=verdict.severity,
            rule_flags=rule_result.flags,
        )
    if verdict.issue_type == "citation_mismatch":
        return ActiveSearchCandidate(
            claim_id=claim.claim_id,
            claim_text=claim.claim_text,
            reason="citation_mismatch",
            priority=ACTIVE_SEARCH_PRIORITY["citation_mismatch"],
            verdict_before_search=verdict.verdict,
            issue_type=verdict.issue_type,
            severity=verdict.severity,
            rule_flags=rule_result.flags,
        )
    if "citation_missing" in rule_result.flags:
        return ActiveSearchCandidate(
            claim_id=claim.claim_id,
            claim_text=claim.claim_text,
            reason="citation_missing",
            priority=ACTIVE_SEARCH_PRIORITY["citation_missing"],
            verdict_before_search=verdict.verdict,
            issue_type=verdict.issue_type,
            severity=verdict.severity,
            rule_flags=rule_result.flags,
        )
    if (
        verdict.verdict == "needs_more_context"
        or verdict.issue_type == "needs_more_context"
        or "needs_more_context" in rule_result.flags
    ):
        return ActiveSearchCandidate(
            claim_id=claim.claim_id,
            claim_text=claim.claim_text,
            reason="needs_more_context",
            priority=ACTIVE_SEARCH_PRIORITY["needs_more_context"],
            verdict_before_search=verdict.verdict,
            issue_type=verdict.issue_type,
            severity=verdict.severity,
            rule_flags=rule_result.flags,
        )
    if (
        verdict.verdict == "source_constraint_violation"
        or verdict.issue_type == "source_constraint_violation"
        or "source_constraint_violation" in rule_result.flags
    ):
        return ActiveSearchCandidate(
            claim_id=claim.claim_id,
            claim_text=claim.claim_text,
            reason="source_constraint_violation",
            priority=ACTIVE_SEARCH_PRIORITY["source_constraint_violation"],
            verdict_before_search=verdict.verdict,
            issue_type=verdict.issue_type,
            severity=verdict.severity,
            rule_flags=rule_result.flags,
        )
    if verdict.verdict == "weakly_supported":
        return ActiveSearchCandidate(
            claim_id=claim.claim_id,
            claim_text=claim.claim_text,
            reason="weakly_supported",
            priority=ACTIVE_SEARCH_PRIORITY["weakly_supported"],
            verdict_before_search=verdict.verdict,
            issue_type=verdict.issue_type,
            severity=verdict.severity,
            rule_flags=rule_result.flags,
        )
    if "low_quality_evidence" in rule_result.flags:
        return ActiveSearchCandidate(
            claim_id=claim.claim_id,
            claim_text=claim.claim_text,
            reason="low_quality_evidence",
            priority=ACTIVE_SEARCH_PRIORITY["low_quality_evidence"],
            verdict_before_search=verdict.verdict,
            issue_type=verdict.issue_type,
            severity=verdict.severity,
            rule_flags=rule_result.flags,
        )
    if "overclaim_risk" in rule_result.flags:
        return ActiveSearchCandidate(
            claim_id=claim.claim_id,
            claim_text=claim.claim_text,
            reason="overclaim_risk",
            priority=ACTIVE_SEARCH_PRIORITY["overclaim_risk"],
            verdict_before_search=verdict.verdict,
            issue_type=verdict.issue_type,
            severity=verdict.severity,
            rule_flags=rule_result.flags,
        )
    return None


def select_active_search_candidates(
    *,
    claims: list[AtomicClaim],
    bindings: list[ClaimEvidenceBinding],
    rule_flags: list[RuleScanResult],
    red_verdicts: list[RedVerdict],
    max_active_search_claims: int,
) -> list[ActiveSearchCandidate]:
    """Select and rank risky claims for a single active-search round."""

    claims_by_id = {claim.claim_id: claim for claim in claims}
    bindings_by_id = {binding.claim_id: binding for binding in bindings}
    rules_by_id = {rule.claim_id: rule for rule in rule_flags}

    candidates: list[ActiveSearchCandidate] = []
    for verdict in red_verdicts:
        claim = claims_by_id[verdict.claim_id]
        candidate = _candidate_for_claim(
            claim=claim,
            binding=bindings_by_id[verdict.claim_id],
            rule_result=rules_by_id[verdict.claim_id],
            verdict=verdict,
        )
        if candidate is not None:
            candidates.append(candidate)

    candidates.sort(
        key=lambda item: (-item.priority, item.claim_id),
    )
    return candidates[:max_active_search_claims]


def active_search_claim_budget(
    *,
    configurable: Configuration,
    override: int | None = None,
    searches_used: int = 0,
) -> int:
    """Return the remaining claim-search budget for this active-search call."""

    configured_claim_limit = (
        override
        if override is not None
        else configurable.red_blue_max_active_search_claims
    )
    per_round_limit = max(
        0,
        min(
            int(configured_claim_limit),
            int(configurable.max_claims_to_repair),
        ),
    )
    remaining_total = max(0, int(configurable.max_total_active_search) - searches_used)
    return min(per_round_limit, remaining_total)


async def run_active_search_for_claims(
    *,
    claims: list[AtomicClaim],
    bindings: list[ClaimEvidenceBinding],
    rule_flags: list[RuleScanResult],
    red_verdicts: list[RedVerdict],
    evidence_db_path: str,
    config: RunnableConfig,
    active_search_run_id: str,
    max_active_search_claims_override: int | None = None,
    searches_used: int = 0,
) -> ActiveSearchResult:
    """Perform one deterministic active-search round for standard verifier mode."""

    configurable = Configuration.from_runnable_config(config)
    source_stage = claim_repair_source_stage(configurable)
    enabled = bool(
        configurable.red_blue_enable_active_search
        or (configurable.red_blue_mode or "").lower() in {"standard", "full"}
    )
    if not enabled:
        return ActiveSearchResult(
            enabled=False,
            total_candidate_claims=0,
            searched_claims=0,
            records=[],
            budget={
                "disabled": True,
                "searches_used_before_call": searches_used,
            },
        )

    claim_budget = active_search_claim_budget(
        configurable=configurable,
        override=max_active_search_claims_override,
        searches_used=searches_used,
    )
    budget_payload = {
        "max_claims_to_repair": configurable.max_claims_to_repair,
        "red_blue_max_active_search_claims": configurable.red_blue_max_active_search_claims,
        "max_searches_per_claim": configurable.max_searches_per_claim,
        "max_total_active_search": configurable.max_total_active_search,
        "searches_used_before_call": searches_used,
        "claim_budget_for_call": claim_budget,
    }
    if claim_budget <= 0:
        return ActiveSearchResult(
            enabled=True,
            total_candidate_claims=0,
            searched_claims=0,
            records=[],
            budget={**budget_payload, "stop_reason": "active_search_budget_exhausted"},
        )

    all_candidates = select_active_search_candidates(
        claims=claims,
        bindings=bindings,
        rule_flags=rule_flags,
        red_verdicts=red_verdicts,
        max_active_search_claims=claim_budget,
    )
    if not all_candidates:
        return ActiveSearchResult(
            enabled=True,
            total_candidate_claims=0,
            searched_claims=0,
            records=[],
            budget={**budget_payload, "stop_reason": "no_candidates"},
        )

    provider_name = get_config_value(configurable.search_api)
    router = ProviderRouter(
        primary_provider=provider_name,
        max_results=configurable.red_blue_active_search_top_k,
        min_effective_sources=1,
        config=config,
    )
    store = EvidenceStore(evidence_db_path)
    records: list[ActiveSearchRecord] = []

    for candidate in all_candidates:
        query = build_fact_check_query(
            next(claim for claim in claims if claim.claim_id == candidate.claim_id)
        )
        started = time.monotonic()
        try:
            retrieval = await asyncio.wait_for(
                router.retrieve(
                    task_id=f"red_blue_active_search:{candidate.claim_id}",
                    query=query,
                ),
                timeout=configurable.red_blue_active_search_timeout,
            )
            store.add_retrieval_run(
                task_id=f"red_blue_active_search:{candidate.claim_id}",
                query=query,
                provider=retrieval.provider,
                retrieval_status=retrieval.retrieval_status,
                fallback_used=retrieval.fallback_used,
                source_count=retrieval.source_count,
                effective_source_count=retrieval.effective_source_count,
                search_errors=retrieval.search_errors,
            )
            new_evidence_ids: list[str] = []
            fulltext_candidate_sources: list[SourceLifecycleCandidate] = []
            if configurable.red_blue_active_search_write_back:
                if (
                    configurable.enable_fulltext_ingestion
                    and configurable.enable_chunk_level_evidence
                ):
                    (
                        new_evidence_ids,
                        fulltext_candidate_sources,
                    ) = _persist_active_search_fulltext_evidence(
                        store=store,
                        evidence_db_path=evidence_db_path,
                        configurable=configurable,
                        config=config,
                        claim_id=candidate.claim_id,
                        query=query,
                        active_search_run_id=active_search_run_id,
                        retrieval_provider=retrieval.provider,
                        retrieval_status=retrieval.retrieval_status,
                        results=retrieval.results,
                    )
                if not new_evidence_ids:
                    candidates_to_persist = chunk_search_results(
                        task_id=f"red_blue_active_search:{candidate.claim_id}",
                        query=query,
                        results=retrieval.results,
                    )
                    for evidence_candidate in candidates_to_persist:
                        new_evidence_ids.append(
                            _write_legacy_active_search_row(
                                store=store,
                                configurable=configurable,
                                claim_id=candidate.claim_id,
                                query=query,
                                active_search_run_id=active_search_run_id,
                                retrieval_status=retrieval.retrieval_status,
                                task_id=evidence_candidate.task_id,
                                source_url=evidence_candidate.source_url,
                                title=evidence_candidate.title,
                                chunk_text=evidence_candidate.chunk_text,
                                summary=evidence_candidate.summary,
                                search_provider=evidence_candidate.search_provider,
                                score=evidence_candidate.score,
                                metadata={},
                            )
                        )
            record_error = None
            if retrieval.retrieval_status == "failed" and retrieval.search_errors:
                record_error = "; ".join(retrieval.search_errors)
            candidate_sources = (
                fulltext_candidate_sources
                or _active_search_candidate_sources(
                    claim_id=candidate.claim_id,
                    source_stage=source_stage,
                    results=retrieval.results,
                    new_evidence_ids=new_evidence_ids,
                    write_back_enabled=configurable.red_blue_active_search_write_back,
                    retrieval_status=retrieval.retrieval_status,
                    error=record_error,
                )
            )
            records.append(
                ActiveSearchRecord(
                    claim_id=candidate.claim_id,
                    query=query,
                    search_provider=retrieval.provider,
                    retrieval_status=retrieval.retrieval_status,
                    new_evidence_ids=new_evidence_ids,
                    repair_reason=candidate.reason,
                    source_stage=source_stage,
                    candidate_sources=candidate_sources,
                    error=record_error,
                    latency_seconds=round(time.monotonic() - started, 3),
                )
            )
        except Exception as exc:
            records.append(
                ActiveSearchRecord(
                    claim_id=candidate.claim_id,
                    query=query,
                    search_provider=provider_name,
                    retrieval_status="failed",
                    new_evidence_ids=[],
                    repair_reason=candidate.reason,
                    source_stage=source_stage,
                    candidate_sources=[
                        SourceLifecycleCandidate(
                            decision="rejected",
                            decision_reason=str(exc),
                            fetch_status="provider_error",
                            claim_id=candidate.claim_id,
                            source_stage=source_stage,
                            provider=provider_name,
                        )
                    ],
                    error=str(exc),
                    latency_seconds=round(time.monotonic() - started, 3),
                )
            )

    searched_claims = len([record for record in records if record.query])
    return ActiveSearchResult(
        enabled=True,
        total_candidate_claims=len(all_candidates),
        searched_claims=searched_claims,
        records=records,
        budget={
            **budget_payload,
            "searches_used_after_call": searches_used + searched_claims,
            "stop_reason": None,
        },
    )
