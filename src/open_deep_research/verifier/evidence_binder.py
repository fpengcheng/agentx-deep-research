"""Bind extracted claims to Evidence Memory rows."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any

from open_deep_research.configuration import Configuration
from open_deep_research.evidence.embeddings import (
    create_embedding_provider,
    create_fallback_embedding_provider,
    embed_with_fallback,
)
from open_deep_research.evidence.evidence_store import EvidenceStore
from open_deep_research.retrieval import HybridChunkRetriever
from open_deep_research.retrieval.chunk_retriever import (
    EmbeddingInputTooLongError,
    EmbeddingProviderInvalidInputError,
    EmbeddingProviderTimeoutError,
    MockEmbeddingDisabledError,
)
from open_deep_research.retrieval.source_policy import (
    document_citation_safe,
    document_source_quality_score,
)
from open_deep_research.verifier.claim_query import (
    VerificationQuery,
    VerificationQueryBuilder,
)
from open_deep_research.verifier.schemas import AtomicClaim, BoundEvidence, ClaimEvidenceBinding

EMBEDDING_BIND_TOP_K = 3
CHUNK_BIND_TOP_K = 3


@dataclass(frozen=True)
class _LegacyBindingRequest:
    claim: AtomicClaim
    verification_query: VerificationQuery
    candidate_rows: list[dict[str, Any]]
    binding_method: str
    missing_citations: list[str]
    prior_errors: list[dict[str, Any]]


def _normalize_bound_evidence(row: dict[str, Any]) -> BoundEvidence:
    metadata = row.get("metadata") or {}
    return BoundEvidence(
        evidence_id=f"E{row['id']}",
        document_id=metadata.get("document_id"),
        source_url=row.get("source_url"),
        title=row.get("title"),
        chunk_text=str(row.get("chunk_text") or ""),
        source_family=metadata.get("source_family"),
        source_domain=metadata.get("domain") or metadata.get("source_domain"),
        source_quality_tier=metadata.get("source_quality_tier"),
        source_quality_score=metadata.get("source_quality_score"),
        citation_safe=metadata.get("citation_safe"),
        language=metadata.get("language"),
        page=metadata.get("page"),
        section=metadata.get("section"),
        parent_chunk_id=metadata.get("parent_chunk_id"),
        citation_anchor=metadata.get("citation_anchor"),
        evidence_quality=row.get("evidence_quality"),
        evidence_quality_reason=row.get("evidence_quality_reason"),
        retrieval_status=row.get("retrieval_status"),
        fallback_used=bool(row.get("fallback_used", False)),
        relevance_score=row.get("relevance_score"),
        mmr_score=row.get("mmr_score"),
        selected_stage=row.get("selected_stage"),
        selected_for_writer=bool(row.get("selected_for_writer")),
    )


def _normalize_bound_chunk(store: EvidenceStore, chunk_id: str) -> BoundEvidence | None:
    chunk = store.get_chunk(chunk_id)
    if chunk is None:
        return None
    document = store.get_document(chunk.document_id)
    return BoundEvidence(
        evidence_id=chunk.chunk_id,
        document_id=document.document_id if document else chunk.document_id,
        source_url=(document.canonical_url or document.original_url) if document else None,
        title=document.title if document else chunk.section_title,
        chunk_text=chunk.text,
        source_family=document.source_family if document else None,
        source_domain=document.domain if document else None,
        source_quality_tier=document.source_quality_tier if document else None,
        source_quality_score=document_source_quality_score(document) if document else None,
        citation_safe=document_citation_safe(document) if document else None,
        language=document.language if document else None,
        page=chunk.page_num,
        section=chunk.section_title,
        parent_chunk_id=chunk.metadata.get("parent_chunk_id"),
        citation_anchor=_chunk_citation_anchor(chunk=chunk, document=document),
        evidence_quality="chunk",
        evidence_quality_reason="Chunk-level citation marker resolved from full-text evidence.",
        retrieval_status="success",
        fallback_used=False,
        relevance_score=None,
        mmr_score=None,
        selected_stage="chunk_citation",
        selected_for_writer=True,
    )


def _normalize_bound_chunk_match(match) -> BoundEvidence:
    return BoundEvidence(
        evidence_id=match.chunk.chunk_id,
        document_id=match.document.document_id,
        source_url=match.document.canonical_url or match.document.original_url,
        title=match.document.title or match.chunk.section_title,
        chunk_text=match.chunk.text,
        source_family=match.document.source_family,
        source_domain=match.document.domain,
        source_quality_tier=match.document.source_quality_tier,
        source_quality_score=document_source_quality_score(match.document),
        citation_safe=document_citation_safe(match.document),
        language=match.document.language,
        page=match.chunk.page_num,
        section=match.chunk.section_title,
        parent_chunk_id=match.chunk.metadata.get("parent_chunk_id"),
        citation_anchor=_chunk_citation_anchor(chunk=match.chunk, document=match.document),
        evidence_quality="chunk",
        evidence_quality_reason="Chunk-level retriever fallback selected this evidence.",
        retrieval_status="success",
        fallback_used=False,
        relevance_score=match.final_score,
        mmr_score=None,
        selected_stage="chunk_retrieval",
        selected_for_writer=True,
    )


def _chunk_citation_anchor(*, chunk, document) -> dict[str, Any]:
    return {
        "chunk_id": chunk.chunk_id,
        "document_id": document.document_id if document else chunk.document_id,
        "url": (document.canonical_url or document.original_url) if document else None,
        "title": document.title if document else chunk.section_title,
        "page": chunk.page_num,
        "section": chunk.section_title,
        "parent_chunk_id": chunk.metadata.get("parent_chunk_id"),
    }


def _run_id_from_config(configurable: Configuration) -> str:
    return "verifier_chunk_binding"


def _load_candidate_rows(store: EvidenceStore) -> list[dict[str, Any]]:
    preferred_rows = store.list_evidence(selected_for_writer_only=True)
    if preferred_rows:
        return preferred_rows
    return store.list_evidence(selected_for_writer_only=False)


def _merge_candidate_rows(
    primary_rows: list[dict[str, Any]],
    secondary_rows: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    merged: list[dict[str, Any]] = []
    seen_ids: set[int] = set()
    for row in [*primary_rows, *secondary_rows]:
        row_id = row.get("id")
        if isinstance(row_id, int):
            if row_id in seen_ids:
                continue
            seen_ids.add(row_id)
        merged.append(row)
    return merged


def _build_doc_texts(evidence_rows: list[dict[str, Any]]) -> list[str]:
    return [
        _clip_embedding_text(
            "\n".join(
                [
                    str(row.get("title") or ""),
                    str(row.get("summary") or ""),
                    str(row.get("chunk_text") or ""),
                ]
            ).strip()
        )
        for row in evidence_rows
    ]


def _clip_embedding_text(text: str, max_chars: int = 3000) -> str:
    normalized = " ".join((text or "").split())
    if len(normalized) <= max_chars:
        return normalized
    clipped = normalized[:max_chars].rsplit(" ", 1)[0].strip()
    return clipped or normalized[:max_chars].strip()


def _binding_error_payload(
    *,
    exc: Exception,
    stage: str,
    recoverable: bool = True,
    metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "error_type": exc.__class__.__name__,
        "error_message": str(exc),
        "stage": stage,
        "recoverable": recoverable,
        "metadata": metadata or {},
    }


def _make_binding(
    *,
    claim: AtomicClaim,
    bound_evidence: list[BoundEvidence],
    binding_method: str,
    missing_citations: list[str],
    status: str = "bound",
    fallback_reason: str | None = None,
    verification_query: VerificationQuery | None = None,
    errors: list[dict[str, Any]] | None = None,
) -> ClaimEvidenceBinding:
    return ClaimEvidenceBinding(
        claim_id=claim.claim_id,
        claim_text=claim.claim_text,
        bound_evidence=bound_evidence,
        binding_method=binding_method,
        missing_citations=missing_citations,
        status=status,
        fallback_reason=fallback_reason,
        verification_query=verification_query.__dict__ if verification_query else None,
        errors=list(errors or []),
    )


def _verification_query_builder(configurable: Configuration) -> VerificationQueryBuilder:
    return VerificationQueryBuilder(
        dense_query_max_chars=configurable.red_blue_claim_dense_query_max_chars,
        max_sentences=configurable.red_blue_claim_query_max_sentences,
        fts_max_terms=configurable.red_blue_claim_fts_query_max_terms,
    )


def _fallback_reason_from_exception(exc: Exception) -> str:
    if isinstance(exc, EmbeddingInputTooLongError):
        return "embedding_input_too_long"
    if isinstance(exc, EmbeddingProviderInvalidInputError):
        return "embedding_provider_invalid_input"
    if isinstance(exc, MockEmbeddingDisabledError):
        return "mock_embedding_disabled"
    return exc.__class__.__name__


def _select_top_evidence(
    *,
    query_embedding: list[float],
    doc_embeddings: list[list[float]],
    evidence_rows: list[dict[str, Any]],
) -> list[BoundEvidence]:
    scored = []
    for index, embedding in enumerate(doc_embeddings):
        relevance = sum(
            a * b for a, b in zip(query_embedding, embedding, strict=False)
        )
        scored.append((relevance, index))
    scored.sort(key=lambda item: item[0], reverse=True)

    bound: list[BoundEvidence] = []
    for _score, index in scored[: min(EMBEDDING_BIND_TOP_K, len(scored))]:
        row = evidence_rows[index]
        bound.append(_normalize_bound_evidence(row))
    return bound


async def bind_claims_to_evidence(
    *,
    claims: list[AtomicClaim],
    evidence_db_path: str,
    configurable: Configuration,
    claim_scoped_candidate_rows: dict[str, list[dict[str, Any]]] | None = None,
) -> list[ClaimEvidenceBinding]:
    """Bind claims to evidence with citation-first and embedding fallback strategy."""

    store = EvidenceStore(evidence_db_path)
    default_candidate_rows = _load_candidate_rows(store)
    binding_slots: list[ClaimEvidenceBinding | _LegacyBindingRequest] = []

    for claim in claims:
        try:
            binding = _resolve_claim_binding_or_legacy_request(
                claim=claim,
                store=store,
                configurable=configurable,
                default_candidate_rows=default_candidate_rows,
                claim_scoped_candidate_rows=claim_scoped_candidate_rows,
            )
        except Exception as exc:
            if not configurable.red_blue_enable_claim_binding_error_isolation:
                raise
            binding = _make_binding(
                claim=claim,
                bound_evidence=[],
                binding_method="none",
                missing_citations=[],
                status="retrieval_error",
                errors=[
                    _binding_error_payload(
                        exc=exc,
                        stage="bind_single_claim",
                        metadata={"claim_id": claim.claim_id},
                    )
                ],
            )
        binding_slots.append(binding)

    legacy_requests = [
        slot for slot in binding_slots if isinstance(slot, _LegacyBindingRequest)
    ]
    legacy_bindings = iter(
        await _bind_legacy_embedding_requests(
            requests=legacy_requests,
            configurable=configurable,
        )
    )

    bindings: list[ClaimEvidenceBinding] = []
    for slot in binding_slots:
        if isinstance(slot, _LegacyBindingRequest):
            bindings.append(next(legacy_bindings))
        else:
            bindings.append(slot)

    return bindings


def _resolve_claim_binding_or_legacy_request(
    *,
    claim: AtomicClaim,
    store: EvidenceStore,
    configurable: Configuration,
    default_candidate_rows: list[dict[str, Any]],
    claim_scoped_candidate_rows: dict[str, list[dict[str, Any]]] | None,
) -> ClaimEvidenceBinding:
    missing_citations: list[str] = []
    marker_binding = _bind_by_markers(
        claim=claim,
        store=store,
        missing_citations=missing_citations,
    )
    if marker_binding is not None:
        if marker_binding.status == "bound":
            return marker_binding
        if not configurable.red_blue_fallback_retrieve_when_marker_invalid:
            return marker_binding

    verification_query = _verification_query_builder(configurable).build(claim)
    chunk_binding = _bind_by_verification_query(
        claim=claim,
        verification_query=verification_query,
        store=store,
        configurable=configurable,
        missing_citations=missing_citations,
        marker_fallback=bool(claim.citation_markers),
    )
    if chunk_binding.status == "bound":
        return chunk_binding

    scoped_candidate_rows = (claim_scoped_candidate_rows or {}).get(
        claim.claim_id,
        [],
    )
    candidate_rows = (
        _merge_candidate_rows(scoped_candidate_rows, default_candidate_rows)
        if scoped_candidate_rows
        else default_candidate_rows
    )
    fallback_method = "active_search" if scoped_candidate_rows else "legacy_evidence"
    return _LegacyBindingRequest(
        claim=claim,
        verification_query=verification_query,
        candidate_rows=candidate_rows,
        binding_method=fallback_method,
        missing_citations=missing_citations,
        prior_errors=list(chunk_binding.errors),
    )


def _bind_by_markers(
    *,
    claim: AtomicClaim,
    store: EvidenceStore,
    missing_citations: list[str],
) -> ClaimEvidenceBinding | None:
    if not claim.citation_markers:
        return None
    bound_rows: list[dict[str, Any]] = []
    bound_chunk_evidence: list[BoundEvidence] = []
    ids: list[int] = []
    for marker in claim.citation_markers:
        if marker.startswith("E") and marker[1:].isdigit():
            ids.append(int(marker.lstrip("E")))
            continue
        bound_chunk = _normalize_bound_chunk(store, marker)
        if bound_chunk:
            bound_chunk_evidence.append(bound_chunk)
        else:
            missing_citations.append(marker)
    if ids:
        rows_by_id = store.get_by_ids(ids)
        found_ids = {f"E{row['id']}" for row in rows_by_id}
        bound_rows.extend(rows_by_id)
        for marker in claim.citation_markers:
            if (
                marker.startswith("E")
                and marker not in found_ids
                and marker not in missing_citations
            ):
                missing_citations.append(marker)
    if bound_rows or bound_chunk_evidence:
        return _make_binding(
            claim=claim,
            bound_evidence=[
                *[_normalize_bound_evidence(row) for row in bound_rows],
                *bound_chunk_evidence,
            ],
            binding_method="citation_marker",
            missing_citations=missing_citations,
            status="bound",
        )
    return _make_binding(
        claim=claim,
        bound_evidence=[],
        binding_method="citation_marker",
        missing_citations=missing_citations,
        status="marker_invalid",
    )


def _bind_by_verification_query(
    *,
    claim: AtomicClaim,
    verification_query: VerificationQuery,
    store: EvidenceStore,
    configurable: Configuration,
    missing_citations: list[str],
    marker_fallback: bool,
) -> ClaimEvidenceBinding:
    retriever = HybridChunkRetriever(store=store, configurable=configurable)
    strategy = str(configurable.red_blue_claim_binding_ranking_profile or "").strip()
    if strategy == "claim_fts_then_dense_rerank":
        return _bind_by_candidate_then_dense_rerank(
            claim=claim,
            verification_query=verification_query,
            retriever=retriever,
            configurable=configurable,
            missing_citations=missing_citations,
            marker_fallback=marker_fallback,
        )
    fallback_reason: str | None = None
    errors: list[dict[str, Any]] = []
    try:
        chunk_matches = retriever.retrieve(
            query=verification_query.dense_query,
            run_id=_run_id_from_config(configurable),
            task_id=f"claim:{claim.claim_id}",
            event_id=f"EVT_CLAIM_{uuid.uuid4().hex[:16]}",
            limit=configurable.red_blue_claim_binding_top_k,
            write_scores=True,
            ranking_profile=configurable.red_blue_claim_binding_ranking_profile,
            purpose="claim_verifier_binding",
        )
        if chunk_matches:
            return _make_binding(
                claim=claim,
                bound_evidence=[
                    _normalize_bound_chunk_match(match) for match in chunk_matches
                ],
                binding_method="chunk_retriever",
                missing_citations=missing_citations,
                status="bound",
                verification_query=verification_query,
            )
    except (
        EmbeddingInputTooLongError,
        EmbeddingProviderInvalidInputError,
        EmbeddingProviderTimeoutError,
        MockEmbeddingDisabledError,
    ) as exc:
        fallback_reason = _fallback_reason_from_exception(exc)
        errors.append(
            _binding_error_payload(
                exc=exc,
                stage="claim_dense_retrieval",
                metadata={"claim_id": claim.claim_id},
            )
        )
        if configurable.red_blue_enable_claim_binding_fts_fallback:
            chunk_matches = retriever.retrieve(
                query=verification_query.fts_query,
                run_id=_run_id_from_config(configurable),
                task_id=f"claim:{claim.claim_id}",
                event_id=f"EVT_CLAIM_{uuid.uuid4().hex[:16]}",
                limit=configurable.red_blue_claim_binding_top_k,
                write_scores=True,
                ranking_profile="fts_only",
                purpose="claim_verifier_binding",
            )
            if chunk_matches:
                return _make_binding(
                    claim=claim,
                    bound_evidence=[
                        _normalize_bound_chunk_match(match) for match in chunk_matches
                    ],
                    binding_method="fts_fallback",
                    missing_citations=missing_citations,
                    status="bound",
                    fallback_reason=fallback_reason,
                    verification_query=verification_query,
                    errors=errors,
                )
        else:
            return _make_binding(
                claim=claim,
                bound_evidence=[],
                binding_method="none",
                missing_citations=missing_citations,
                status="retrieval_error",
                fallback_reason=fallback_reason,
                verification_query=verification_query,
                errors=errors,
            )
    return _make_binding(
        claim=claim,
        bound_evidence=[],
        binding_method="chunk_retriever" if not marker_fallback else "marker_fallback",
        missing_citations=missing_citations,
        status="no_support",
        fallback_reason=fallback_reason,
        verification_query=verification_query,
        errors=errors,
    )


def _bind_by_candidate_then_dense_rerank(
    *,
    claim: AtomicClaim,
    verification_query: VerificationQuery,
    retriever: HybridChunkRetriever,
    configurable: Configuration,
    missing_citations: list[str],
    marker_fallback: bool,
) -> ClaimEvidenceBinding:
    errors: list[dict[str, Any]] = []
    candidate_limit = max(
        configurable.red_blue_claim_binding_top_k,
        configurable.red_blue_claim_binding_candidate_pool_size,
    )
    try:
        candidate_matches = retriever.retrieve(
            query=verification_query.fts_query,
            run_id=_run_id_from_config(configurable),
            task_id=f"claim:{claim.claim_id}",
            event_id=f"EVT_CLAIM_{uuid.uuid4().hex[:16]}",
            limit=candidate_limit,
            write_scores=True,
            ranking_profile="fts_only",
            purpose="claim_verifier_binding",
        )
    except Exception as exc:
        return _make_binding(
            claim=claim,
            bound_evidence=[],
            binding_method="candidate_retrieval",
            missing_citations=missing_citations,
            status="retrieval_error",
            verification_query=verification_query,
            errors=[
                _binding_error_payload(
                    exc=exc,
                    stage="claim_fts_candidate_retrieval",
                    metadata={"claim_id": claim.claim_id},
                )
            ],
        )

    if not candidate_matches:
        return _make_binding(
            claim=claim,
            bound_evidence=[],
            binding_method="chunk_retriever" if not marker_fallback else "marker_fallback",
            missing_citations=missing_citations,
            status="no_support",
            verification_query=verification_query,
            errors=errors,
        )

    bounded_matches = [
        match
        for match in candidate_matches
        if len(match.chunk.text or "") <= configurable.red_blue_claim_binding_max_chunk_chars
    ]
    if not bounded_matches:
        bounded_matches = candidate_matches[: configurable.red_blue_claim_binding_top_k]
        errors.append(
            {
                "stage": "claim_candidate_chunk_size_filter",
                "error_type": "OversizedClaimCandidates",
                "message": "All claim binding candidates exceeded the dense rerank size cap; using FTS order.",
                "metadata": {
                    "claim_id": claim.claim_id,
                    "max_chunk_chars": configurable.red_blue_claim_binding_max_chunk_chars,
                },
            }
        )

    selected_matches = bounded_matches[: configurable.red_blue_claim_binding_top_k]
    binding_method = "fts_candidate"
    if configurable.red_blue_claim_binding_dense_rerank_enabled and bounded_matches:
        try:
            selected_matches = retriever.rerank_matches_by_embedding(
                query=verification_query.dense_query,
                matches=bounded_matches,
                limit=configurable.red_blue_claim_binding_top_k,
                purpose="claim_verifier_binding",
            )
            binding_method = "candidate_dense_rerank"
        except (
            EmbeddingInputTooLongError,
            EmbeddingProviderInvalidInputError,
            EmbeddingProviderTimeoutError,
            MockEmbeddingDisabledError,
        ) as exc:
            errors.append(
                _binding_error_payload(
                    exc=exc,
                    stage="claim_candidate_dense_rerank",
                    metadata={"claim_id": claim.claim_id},
                )
            )
            selected_matches = bounded_matches[: configurable.red_blue_claim_binding_top_k]
            binding_method = "fts_candidate"

    return _make_binding(
        claim=claim,
        bound_evidence=[_normalize_bound_chunk_match(match) for match in selected_matches],
        binding_method=binding_method,
        missing_citations=missing_citations,
        status="bound",
        verification_query=verification_query,
        errors=errors,
    )


def _candidate_rows_group_key(
    candidate_rows: list[dict[str, Any]],
) -> tuple[tuple[Any, ...], ...]:
    return tuple(
        (
            row.get("id"),
            row.get("source_url"),
            row.get("title"),
            row.get("chunk_text"),
        )
        for row in candidate_rows
    )


async def _bind_legacy_embedding_requests(
    *,
    requests: list[_LegacyBindingRequest],
    configurable: Configuration,
) -> list[ClaimEvidenceBinding]:
    if not requests:
        return []

    grouped_requests: dict[
        tuple[tuple[Any, ...], ...],
        list[tuple[int, _LegacyBindingRequest]],
    ] = {}
    for index, request in enumerate(requests):
        grouped_requests.setdefault(
            _candidate_rows_group_key(request.candidate_rows),
            [],
        ).append((index, request))

    results: list[ClaimEvidenceBinding | None] = [None] * len(requests)
    for group in grouped_requests.values():
        candidate_rows = group[0][1].candidate_rows
        candidate_doc_texts = _build_doc_texts(candidate_rows)
        if not candidate_rows or not candidate_doc_texts:
            for index, request in group:
                results[index] = _make_binding(
                    claim=request.claim,
                    bound_evidence=[],
                    binding_method=request.binding_method,
                    missing_citations=request.missing_citations,
                    status="no_support",
                    verification_query=request.verification_query,
                    errors=request.prior_errors,
                )
            continue

        try:
            primary_provider = create_embedding_provider(configurable)
            fallback_provider = create_fallback_embedding_provider(configurable)
            dense_queries = [
                request.verification_query.dense_query for _index, request in group
            ]
            vectors, _meta = await embed_with_fallback(
                texts=[*dense_queries, *candidate_doc_texts],
                primary_provider=primary_provider,
                fallback_provider=fallback_provider,
            )
        except Exception as exc:
            for index, request in group:
                results[index] = _make_binding(
                    claim=request.claim,
                    bound_evidence=[],
                    binding_method=request.binding_method,
                    missing_citations=request.missing_citations,
                    status="retrieval_error",
                    verification_query=request.verification_query,
                    errors=[
                        *request.prior_errors,
                        _binding_error_payload(
                            exc=exc,
                            stage="claim_legacy_embedding_binding",
                            metadata={"claim_id": request.claim.claim_id},
                        ),
                    ],
                )
            continue

        query_vectors = vectors[: len(group)]
        doc_vectors = vectors[len(group) :]
        for position, (index, request) in enumerate(group):
            query_vector = (
                query_vectors[position] if position < len(query_vectors) else []
            )
            if not query_vector or not doc_vectors:
                results[index] = _make_binding(
                    claim=request.claim,
                    bound_evidence=[],
                    binding_method=request.binding_method,
                    missing_citations=request.missing_citations,
                    status="no_support",
                    verification_query=request.verification_query,
                    errors=request.prior_errors,
                )
                continue
            results[index] = _make_binding(
                claim=request.claim,
                bound_evidence=_select_top_evidence(
                    query_embedding=query_vector,
                    doc_embeddings=doc_vectors,
                    evidence_rows=candidate_rows,
                ),
                binding_method=request.binding_method,
                missing_citations=request.missing_citations,
                status="bound",
                verification_query=request.verification_query,
                errors=request.prior_errors,
            )

    return [result for result in results if result is not None]


async def _bind_by_legacy_embeddings(
    *,
    claim: AtomicClaim,
    verification_query: VerificationQuery,
    configurable: Configuration,
    candidate_rows: list[dict[str, Any]],
    binding_method: str,
    missing_citations: list[str],
    prior_errors: list[dict[str, Any]],
) -> ClaimEvidenceBinding:
    if not candidate_rows:
        return _make_binding(
            claim=claim,
            bound_evidence=[],
            binding_method=binding_method,
            missing_citations=missing_citations,
            status="no_support",
            verification_query=verification_query,
            errors=prior_errors,
        )

    candidate_doc_texts = _build_doc_texts(candidate_rows)
    if not candidate_doc_texts:
        return _make_binding(
            claim=claim,
            bound_evidence=[],
            binding_method=binding_method,
            missing_citations=missing_citations,
            status="no_support",
            verification_query=verification_query,
            errors=prior_errors,
        )

    try:
        primary_provider = create_embedding_provider(configurable)
        fallback_provider = create_fallback_embedding_provider(configurable)
        vectors, _meta = await embed_with_fallback(
            texts=[verification_query.dense_query, *candidate_doc_texts],
            primary_provider=primary_provider,
            fallback_provider=fallback_provider,
        )
    except Exception as exc:
        return _make_binding(
            claim=claim,
            bound_evidence=[],
            binding_method=binding_method,
            missing_citations=missing_citations,
            status="retrieval_error",
            verification_query=verification_query,
            errors=[
                *prior_errors,
                _binding_error_payload(
                    exc=exc,
                    stage="claim_legacy_embedding_binding",
                    metadata={"claim_id": claim.claim_id},
                ),
            ],
        )

    query_vector = vectors[0] if vectors else []
    doc_vectors = vectors[1:]
    if not query_vector or not doc_vectors:
        return _make_binding(
            claim=claim,
            bound_evidence=[],
            binding_method=binding_method,
            missing_citations=missing_citations,
            status="no_support",
            verification_query=verification_query,
            errors=prior_errors,
        )

    return _make_binding(
        claim=claim,
        bound_evidence=_select_top_evidence(
            query_embedding=query_vector,
            doc_embeddings=doc_vectors,
            evidence_rows=candidate_rows,
        ),
        binding_method=binding_method,
        missing_citations=missing_citations,
        status="bound",
        verification_query=verification_query,
        errors=prior_errors,
    )
