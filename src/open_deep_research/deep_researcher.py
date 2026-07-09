"""Main LangGraph implementation for the Deep Research agent."""

import asyncio
import json
import re
import shutil
import time
import uuid
from pathlib import Path
from typing import Any, Literal

from langchain_core.messages import (
    AIMessage,
    HumanMessage,
    SystemMessage,
    ToolMessage,
    filter_messages,
    get_buffer_string,
)
from langchain_core.runnables import RunnableConfig
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command

from open_deep_research.configuration import (
    Configuration,
)
from open_deep_research.coverage import (
    generate_coverage_plan,
)
from open_deep_research.dag import (
    ResearchTask,
    TaskOutput,
    generate_dag_plan,
)
from open_deep_research.engine import AgentXResearchEngine
from open_deep_research.eval import compute_rag_metrics
from open_deep_research.eval.rag_metrics import write_rag_metrics
from open_deep_research.evidence import (
    ChunkScoreRecord,
    EvidenceStore,
    ProviderRouter,
    RetrievalEventRecord,
    SearchResult,
    build_writer_evidence_blocks,
    check_task_sufficiency,
    chunk_search_results,
    compress_chunks,
    compress_evidence,
    determine_initial_evidence_quality,
)
from open_deep_research.evidence.quality import aggregate_task_evidence_quality
from open_deep_research.ingestion import (
    AdaptiveChunkConfig,
    AdaptiveEvidenceChunker,
    ChunkerRouter,
    ChunkerRouterConfig,
    ChunkMethod,
    DocumentFetcher,
    DocumentIngestionPipeline,
    FetchObservability,
    PDFParserRouterConfig,
    VlmMediaEnhancer,
    decide_fetch_action,
    get_parser_adapter,
    write_snippet_fallback_to_store,
)
from open_deep_research.ingestion.cache.bad_url_cache import BadUrlCache
from open_deep_research.manifest import build_run_manifest, write_run_manifest
from open_deep_research.prompts import (
    clarify_with_user_instructions,
    compress_research_simple_human_message,
    compress_research_system_prompt,
    final_report_generation_prompt,
    lead_researcher_prompt,
    research_system_prompt,
    transform_messages_into_research_topic_prompt,
)
from open_deep_research.retrieval import (
    RetrievalBroker,
    RetrievalContextBuilder,
    RetrievalRequest,
    SourceRequirement,
    decide_evidence_round,
    evidence_round_limit,
    is_evidence_centric_task_enabled,
    make_candidate_search_provider,
    search_result_to_candidate,
    select_candidate_source_family,
)
from open_deep_research.retrieval.query_constraints import (
    augment_query_for_source_constraints,
    filter_results_for_source_constraints,
    infer_query_constraint,
    requires_peer_reviewed_journal_sources,
)
from open_deep_research.retrieval_text_fields import retrieval_text_from_chunk
from open_deep_research.state import (
    AgentInputState,
    AgentState,
    ClarifyWithUser,
    ConductResearch,
    ResearchComplete,
    ResearcherOutputState,
    ResearcherState,
    ResearchQuestion,
    SupervisorState,
)
from open_deep_research.task_search import SearchRound, evaluate_and_decide
from open_deep_research.utils import (
    anthropic_websearch_called,
    build_chat_model,
    build_model_usage_trace,
    extract_model_usage,
    get_all_tools,
    get_api_key_for_model,
    get_config_value,
    get_model_token_limit,
    get_notes_from_tool_calls,
    get_structured_output_kwargs,
    get_today_str,
    is_token_limit_exceeded,
    openai_websearch_called,
    prepare_structured_output_messages,
    remove_up_to_last_ai_message,
    save_result_artifacts,
    think_tool,
    write_model_usage_trace,
)
from open_deep_research.verifier import run_red_blue_verifier
from open_deep_research.vlm import build_vision_model_provider
from open_deep_research.writer import (
    assess_insight_preflight,
    build_claim_evidence_outline,
    build_claim_support_sets,
    build_coverage_aware_writer_inputs,
    enrich_citation_render_trace_with_support_sets,
    format_references,
    render_chunk_citations,
    render_claim_bound_writer_context,
    render_claim_support_set_writer_context,
    render_coverage_aware_findings,
    write_claim_support_sets,
    write_final_report_coverage_map,
    write_insight_preflight,
    write_writer_trace,
)


def _extract_task_output(
    *,
    task: ResearchTask,
    compressed_research: str,
    raw_notes: list[str],
    latency_seconds: float,
) -> TaskOutput:
    """Convert researcher subgraph output into the unified DAG task schema."""

    source_pattern = re.compile(
        r"^\[(?P<index>\d+)\]\s*(?P<title>.*?):\s*(?P<url>https?://\S+)$",
        re.MULTILINE,
    )
    unique_sources: list[dict[str, str]] = []
    seen_urls: set[str] = set()
    joined_notes = "\n".join(raw_notes)
    for match in source_pattern.finditer(joined_notes):
        url = match.group("url").strip()
        if url in seen_urls:
            continue
        seen_urls.add(url)
        unique_sources.append(
            {
                "title": match.group("title").strip() or "Source",
                "url": url,
                "snippet": "",
            }
        )

    summary = compressed_research.strip() or f"Task {task.task_id} completed without a summary."
    first_findings = [
        line.strip("- ").strip()
        for line in compressed_research.splitlines()
        if line.strip().startswith(("-", "*"))
    ][:5]

    return TaskOutput(
        task_id=task.task_id,
        task_type=task.task_type,
        status="SUCCESS",
        summary=summary,
        key_findings=[
            {
                "finding": finding,
                "evidence": "",
                "source_hint": "",
                "confidence": "medium",
            }
            for finding in first_findings
            if finding
        ],
        sources=unique_sources,
        raw_notes=joined_notes,
        open_questions=[],
        confidence="medium",
        latency_seconds=round(latency_seconds, 3),
    )


def _build_task_prompt(task: ResearchTask) -> str:
    """Build a DAG-aware prompt for researcher subgraph execution."""

    sections = [
        f"You are executing DAG task {task.task_id}.",
        "",
        f"Task title: {task.title}",
        f"Task type: {task.task_type}",
        f"Task objective: {task.objective}",
        f"Original query: {task.query}",
    ]
    if task.coverage_ids:
        sections.append(f"Coverage IDs: {', '.join(task.coverage_ids)}")
    must_include = task.expected_output.get("must_include", [])
    if must_include:
        sections.extend(
            [
                "",
                "Must include:",
                *[f"- {item}" for item in must_include],
            ]
        )
    if task.parent_context:
        sections.extend(["", task.parent_context])
    sections.extend(
        [
            "",
            "Preserve evidence and sources so that downstream DAG tasks and the final report can reuse them.",
        ]
    )
    return "\n".join(sections)


def _task_source_constraint_text(task: ResearchTask) -> str:
    """Collect task text used to detect hard source constraints."""

    return " ".join(
        [
            task.objective,
            task.query,
            " ".join(task.expected_output.get("must_include", [])),
        ]
    )


def _extract_bullet_findings(summary: str, limit: int = 5) -> list[str]:
    """Extract bullet findings from task synthesis output."""

    findings: list[str] = []
    for line in summary.splitlines():
        stripped = line.strip()
        if not stripped.startswith(("-", "*")):
            continue
        value = stripped.lstrip("-*").strip()
        if value:
            findings.append(value)
        if len(findings) >= limit:
            break
    return findings


def _build_evidence_context(
    *,
    task: ResearchTask,
    retrieval_status: str,
    search_provider: str,
    fallback_used: bool,
    evidence_quality: str,
    selected_evidence: list[dict[str, object]],
    max_context_tokens: int = 4000,
    include_scores_in_context: bool = False,
) -> str:
    """Render task evidence blocks for synthesis and writer traceability."""

    source_constraint = (
        "peer_reviewed_journal_articles"
        if requires_peer_reviewed_journal_sources(_task_source_constraint_text(task))
        else "none"
    )
    lines = [
        f"## Task {task.task_id}: {task.title}",
        "",
        f"Retrieval status: {retrieval_status}",
        f"Search provider: {search_provider}",
        f"Fallback used: {str(fallback_used).lower()}",
        f"Evidence quality: {evidence_quality}",
        f"Source constraint: {source_constraint}",
        "",
        "### Evidence",
        "",
    ]
    if source_constraint == "peer_reviewed_journal_articles":
        lines.extend(
            [
                "Hard source rule: cite only high-quality English-language peer-reviewed journal articles.",
                "Do not cite policy reports, blogs, working papers, organization pages, ResearchGate pages, or generic PDFs as supporting sources.",
                "If compliant evidence is insufficient, state the evidence gap instead of relaxing the source rule.",
                "",
            ]
        )
    lines.append(build_writer_evidence_blocks(selected_evidence))
    retrieval_context = RetrievalContextBuilder(
        max_tokens=max_context_tokens,
        include_scores_in_context=include_scores_in_context,
    ).build(
        task.query,
        selected_evidence,
        retrieval_params={
            "source": "task_selected_evidence_rows",
            "task_id": task.task_id,
            "row_count": len(selected_evidence),
        },
    )
    if retrieval_context.prompt_context:
        lines.extend(
            [
                "",
                "### Retrieval Context",
                "",
                "[RETRIEVAL_CONTEXT_BEGIN]",
                retrieval_context.prompt_context,
                "[RETRIEVAL_CONTEXT_END]",
            ]
        )
    return "\n".join(lines)


async def _synthesize_task_summary(
    *,
    task: ResearchTask,
    evidence_context: str,
    config: RunnableConfig,
) -> str:
    """Generate a concise summary grounded in selected evidence."""

    configurable = Configuration.from_runnable_config(config)
    model = build_chat_model(
        configurable.research_model,
        configurable.research_model_max_tokens,
        get_api_key_for_model(configurable.research_model, config),
        tags=["langsmith:nostream"],
    )
    prompt = "\n".join(
        [
            f"You are executing DAG task {task.task_id}.",
            f"Task title: {task.title}",
            f"Task type: {task.task_type}",
            f"Task objective: {task.objective}",
            f"Original query: {task.query}",
            "",
            "Use only the provided evidence and parent context.",
            "If the evidence is weak, state that explicitly and avoid unsupported claims.",
            "Return plain markdown with a short summary paragraph followed by bullet findings.",
            "",
            _build_task_prompt(task),
            "",
            evidence_context,
        ]
    )
    response = await model.ainvoke([HumanMessage(content=prompt)])
    return str(response.content).strip()


def _source_family_from_trace(
    retrieval_broker_trace: dict[str, Any] | None,
    *,
    fallback: str,
) -> str:
    if retrieval_broker_trace and retrieval_broker_trace.get("actual_source_families"):
        return str(retrieval_broker_trace["actual_source_families"][0])
    return fallback


def _unique_strings(values: list[str | None]) -> list[str]:
    return list(dict.fromkeys(value for value in values if value))


def _build_fulltext_query_constraint_trace(
    *,
    query: str,
    source_family: str,
    filtered_results: list[SearchResult],
    source_constraint_metadata: dict[str, Any],
    retrieval_broker_trace: dict[str, Any] | None,
) -> dict[str, Any]:
    source_constraint = source_constraint_metadata.get("source_constraint", "none")
    query_constraint = source_constraint_metadata.get("query_constraint")
    if not isinstance(query_constraint, dict):
        query_constraint = infer_query_constraint(query=query).to_dict()
    constraint_payload = {
        "source_constraint": source_constraint,
        "source_constraint_filter_applied": bool(
            source_constraint_metadata.get("source_constraint_filter_applied", False)
        ),
        "source_constraint_filtered_count": int(
            source_constraint_metadata.get("source_constraint_filtered_count") or 0
        ),
        "candidate_provider_used": bool(
            source_constraint_metadata.get("candidate_provider_used", False)
        ),
        "candidate_provider_error": source_constraint_metadata.get(
            "candidate_provider_error"
        ),
        "source_constraint_rejected_candidates": list(
            source_constraint_metadata.get("source_constraint_rejected_candidates") or []
        ),
        **query_constraint,
    }
    selected_providers = _unique_strings(
        [result.provider for result in filtered_results] + ["fulltext_ingestion"]
    )
    actual_source_families = _unique_strings(
        [
            _source_family_from_result(result, fallback=source_family)
            for result in filtered_results
        ]
    )
    source_policy = _source_policy_from_constraint(
        source_constraint=source_constraint,
        query_constraint=query_constraint,
    )
    allowed_source_families = query_constraint.get("allowed_source_families")
    if not isinstance(allowed_source_families, list) or not allowed_source_families:
        allowed_source_families = [source_family] if source_family else []
    provider_attempts = source_constraint_metadata.get("provider_attempts")
    if not isinstance(provider_attempts, list):
        provider_attempts = []
    if not provider_attempts and retrieval_broker_trace:
        provider_attempts = _flatten_provider_attempts_by_family(
            retrieval_broker_trace.get("provider_attempts_by_family")
        )
    return {
        "query": query,
        "constraints": constraint_payload,
        "selected_providers": selected_providers,
        "blocked_providers": [],
        "source_policy": source_policy,
        "source_family_requested": [source_family] if source_family else [],
        "source_family_allowed": allowed_source_families,
        "actual_source_families": actual_source_families,
        "provider_routing": {
            "fulltext_provider": "fulltext_ingestion",
            "search_result_providers": selected_providers,
            "attempted_providers": [
                str(attempt.get("provider"))
                for attempt in provider_attempts
                if isinstance(attempt, dict) and attempt.get("provider")
            ],
            "provider_attempts": provider_attempts,
            "fallback_used": bool(source_constraint_metadata.get("fallback_used", False)),
            "provider_query": source_constraint_metadata.get("provider_query"),
            "query_was_truncated": bool(
                source_constraint_metadata.get("query_was_truncated", False)
            ),
            "search_errors": list(source_constraint_metadata.get("search_errors") or []),
            "retrieval_broker_trace": retrieval_broker_trace or {},
        },
        "rationale": (
            "Full-text ingestion persisted explicit query constraints, source policy, "
            "and provider routing metadata for this retrieval event."
        ),
    }


def _flatten_provider_attempts_by_family(value: Any) -> list[dict[str, Any]]:
    if not isinstance(value, dict):
        return []
    attempts: list[dict[str, Any]] = []
    for family, family_attempts in value.items():
        if not isinstance(family_attempts, list):
            continue
        for attempt in family_attempts:
            if not isinstance(attempt, dict):
                continue
            payload = dict(attempt)
            payload.setdefault("source_family", str(family))
            attempts.append(payload)
    return attempts


def _source_policy_from_constraint(
    *,
    source_constraint: str,
    query_constraint: dict[str, Any],
) -> str | None:
    if source_constraint != "none":
        return source_constraint
    if query_constraint.get("requires_journal_only") or query_constraint.get(
        "requires_peer_reviewed"
    ):
        return "academic"
    if query_constraint.get("requires_official_source"):
        return "official"
    if query_constraint.get("requires_code"):
        return "code"
    return None


def _source_family_from_result(
    result: SearchResult,
    *,
    fallback: str,
) -> str:
    raw_family = None
    if result.raw:
        raw_family = result.raw.get("source_family") or result.raw.get("source_family_hint")
    if isinstance(raw_family, str) and raw_family:
        return raw_family
    return fallback


async def _retrieve_fulltext_candidates(
    *,
    task: ResearchTask,
    query: str,
    configurable: Configuration,
    config: RunnableConfig,
    provider_name: str,
    retrieval_broker_trace: dict[str, Any] | None,
    task_source_text: str,
    query_constraint: dict[str, Any] | None = None,
) -> list[SearchResult]:
    """Retrieve candidate documents for full-text ingestion using candidate providers."""

    source_family = select_candidate_source_family(
        preferred_source_families=list(task.preferred_source_families),
        retrieval_broker_trace=retrieval_broker_trace,
        task_source_text=task_source_text,
        query_constraint=query_constraint,
        fallback="web",
    )
    candidate_provider = make_candidate_search_provider(
        source_family=source_family,
        provider_name=provider_name,
        config=config,
    )
    candidates = await candidate_provider.search_candidates(
        query,
        max_results=configurable.max_search_results,
        source_family=source_family,
    )
    return [
        SearchResult(
            title=candidate.title or "Untitled result",
            url=candidate.url,
            snippet=candidate.snippet or "",
            provider=candidate.provider,
            score=float(candidate.metadata.get("score") or 0.0),
            raw={
                **candidate.metadata,
                "raw_content": candidate.raw_content,
                "source_family": candidate.source_family_hint,
            },
        )
        for candidate in candidates
    ]


def _retrieval_text_score_components(chunk) -> dict[str, Any]:
    payload = retrieval_text_from_chunk(chunk)
    if not payload:
        return {"retrieval_text_present": False}
    token_features = payload.get("token_features")
    token_feature_keys = (
        sorted(str(key) for key in token_features)
        if isinstance(token_features, dict)
        else []
    )
    important_terms = payload.get("important_terms")
    return {
        "retrieval_text_present": True,
        "retrieval_text_builder_version": payload.get("builder_version"),
        "embedding_text_hash": payload.get("embedding_text_hash"),
        "fts_text_hash": payload.get("fts_text_hash"),
        "has_embedding_text": bool(payload.get("embedding_text")),
        "has_fts_text": bool(payload.get("fts_text")),
        "token_feature_keys": token_feature_keys,
        "important_term_count": (
            len(important_terms) if isinstance(important_terms, list) else 0
        ),
    }


def _evidence_row_chunk_id(row: dict[str, Any]) -> str | None:
    metadata = row.get("metadata") if isinstance(row.get("metadata"), dict) else {}
    value = metadata.get("chunk_id") or row.get("chunk_id")
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _is_external_gateway_result(result: dict[str, Any]) -> bool:
    source_url = str(result.get("source_url") or result.get("url") or "")
    return source_url.startswith("http") and result.get("origin") != "workspace"


def _run_id_from_config(config: RunnableConfig | None, fallback: str = "default") -> str:
    config_dict = {}
    if config:
        config_dict = config.get("configurable", {}) or {}
    run_id = str(config_dict.get("thread_id") or config_dict.get("run_id") or "").strip()
    return run_id or fallback


def _persist_fulltext_evidence(
    *,
    task: ResearchTask,
    retrieval_query: str,
    filtered_results: list[SearchResult],
    retrieval_status: str,
    configurable: Configuration,
    config: RunnableConfig,
    store: EvidenceStore,
    retrieval_broker_trace: dict[str, Any] | None,
    source_constraint_metadata: dict[str, Any],
    round_number: int,
) -> int:
    """Persist fetched document chunks while keeping legacy evidence rows populated."""
    run_id = _run_id_from_config(config)
    trace_dir = Path(configurable.evidence_store_path).parent
    fetch_observability = (
        FetchObservability(trace_dir)
        if configurable.fetch_observability_enabled
        else None
    )
    if not filtered_results:
        if fetch_observability:
            fetch_observability.write_summary(
                {
                    "total_urls": 0,
                    "direct_success": 0,
                    "proxy_success": 0,
                    "snippet_fallback": 0,
                    "dropped": 0,
                    "bad_url_cache_hit": 0,
                    "total_connect_timeout_ms": 0,
                    "estimated_saved_ms": 0,
                    "reason": "no_filtered_results",
                }
            )
        return 0

    candidate_source_family = source_constraint_metadata.get("candidate_source_family")
    source_family = (
        str(candidate_source_family)
        if candidate_source_family
        else _source_family_from_trace(
            retrieval_broker_trace,
            fallback=str(filtered_results[0].provider),
        )
    )
    pipeline = _build_document_ingestion_pipeline(configurable)
    event_id = f"RET_{uuid.uuid4().hex[:16]}"
    max_documents = max(1, configurable.max_documents_to_fetch_per_task)
    max_chunks_total = max(1, configurable.max_chunks_for_task_writer)
    max_chunks_per_domain = max(1, configurable.max_chunks_per_domain)
    max_fetch_urls = max(1, configurable.max_fetch_urls_per_task)
    max_successful_docs = max(1, configurable.max_successful_docs_per_task)
    task_fetch_budget_seconds = max(1, configurable.task_fetch_budget_seconds)
    domain_chunk_counts: dict[str, int] = {}
    bad_url_cache = (
        BadUrlCache(trace_dir / "cache" / "bad_url_cache.json")
        if configurable.bad_url_cache_enabled
        else None
    )

    documents_written = 0
    chunks_written = 0
    fetched = 0
    legacy_rows_written = 0
    snippet_rows_written = 0
    failures: list[str] = []
    ingestion_failures: list[dict[str, Any]] = []
    attempted_urls = 0
    successful_docs = 0
    task_fetch_started = time.perf_counter()
    fetch_summary = {
        "total_urls": min(len(filtered_results), max_documents),
        "direct_success": 0,
        "proxy_success": 0,
        "snippet_fallback": 0,
        "dropped": 0,
        "bad_url_cache_hit": 0,
        "total_connect_timeout_ms": 0,
        "estimated_saved_ms": 0,
    }

    for result in filtered_results[:max_documents]:
        if legacy_rows_written >= max_chunks_total:
            break
        if configurable.enable_task_fetch_early_stop and attempted_urls >= max_fetch_urls:
            break
        if configurable.enable_task_fetch_early_stop and successful_docs >= max_successful_docs:
            break
        if (
            configurable.enable_task_fetch_early_stop
            and time.perf_counter() - task_fetch_started > task_fetch_budget_seconds
        ):
            break
        policy = decide_fetch_action(result.url)
        normalized_url = policy.normalized_url
        if bad_url_cache and bad_url_cache.should_skip(normalized_url):
            fetch_summary["bad_url_cache_hit"] += 1
            fetch_summary["estimated_saved_ms"] += int(
                configurable.fetch_connect_timeout_seconds * 2000
            )
            if configurable.snippet_fallback_enabled and result.snippet:
                write_snippet_fallback_to_store(
                    store=store,
                    task_id=task.task_id,
                    query=retrieval_query,
                    title=result.title or "Untitled result",
                    source_url=result.url,
                    snippet=result.snippet,
                    search_provider=result.provider,
                    retrieval_status=retrieval_status,
                    score=result.score,
                    embedding_path=f"{configurable.embedding_provider}:{configurable.embedding_model}",
                    metadata={
                        "coverage_ids": list(task.coverage_ids),
                        **source_constraint_metadata,
                        "search_round": round_number,
                        "source_family": source_family,
                        "url_policy_action": policy.action,
                        "url_policy_reason": policy.reason,
                        "fetch_status": "bad_url_cache_hit",
                        "claim_bindable": False,
                    },
                )
                snippet_rows_written += 1
                fetch_summary["snippet_fallback"] += 1
            else:
                fetch_summary["dropped"] += 1
            continue

        if policy.action in {"snippet_fallback", "drop"}:
            if fetch_observability:
                fetch_observability.append_event(
                    {
                        "event": "fetch_result",
                        "task_id": task.task_id,
                        "url": result.url,
                        "normalized_url": normalized_url,
                        "channel": "policy",
                        "status": policy.action,
                        "elapsed_ms": 0,
                        "error_type": policy.reason,
                        "fallback_next": "snippet_fallback" if result.snippet else "drop",
                    }
                )
            if configurable.snippet_fallback_enabled and result.snippet and policy.action == "snippet_fallback":
                write_snippet_fallback_to_store(
                    store=store,
                    task_id=task.task_id,
                    query=retrieval_query,
                    title=result.title or "Untitled result",
                    source_url=result.url,
                    snippet=result.snippet,
                    search_provider=result.provider,
                    retrieval_status=retrieval_status,
                    score=result.score,
                    embedding_path=f"{configurable.embedding_provider}:{configurable.embedding_model}",
                    metadata={
                        "coverage_ids": list(task.coverage_ids),
                        **source_constraint_metadata,
                        "search_round": round_number,
                        "source_family": source_family,
                        "url_policy_action": policy.action,
                        "url_policy_reason": policy.reason,
                        "claim_bindable": False,
                    },
                )
                snippet_rows_written += 1
                fetch_summary["snippet_fallback"] += 1
            else:
                fetch_summary["dropped"] += 1
            continue

        attempted_urls += 1
        if fetch_observability:
            fetch_observability.append_event(
                {
                    "event": "fetch_attempt",
                    "task_id": task.task_id,
                    "url": result.url,
                    "normalized_url": normalized_url,
                    "channel": "direct",
                    "connect_timeout": configurable.fetch_connect_timeout_seconds,
                    "read_timeout": configurable.provider_timeout_seconds,
                    "proxy_enabled": bool(configurable.fetch_enable_proxy_fallback),
                    "started_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                }
            )
        result_source_family = _source_family_from_result(result, fallback=source_family)
        candidate = search_result_to_candidate(
            SearchResult(
                title=result.title,
                url=normalized_url,
                snippet=result.snippet,
                provider=result.provider,
                score=result.score,
                raw=result.raw,
            ),
            source_family=result_source_family,
        )
        ingestion = pipeline.ingest_candidate(
            candidate,
            store=store,
            source_family=result_source_family,
        )
        fetch_trace = (
            ingestion.metadata.get("fetch_trace", {})
            if isinstance(ingestion.metadata, dict)
            else {}
        )
        fetch_channel = fetch_trace.get("fetch_channel")
        if fetch_channel == "direct" and ingestion.error is None:
            fetch_summary["direct_success"] += 1
        if fetch_channel == "proxy" and ingestion.error is None:
            fetch_summary["proxy_success"] += 1
        if fetch_trace.get("error_type") == "connect_timeout":
            fetch_summary["total_connect_timeout_ms"] += int(fetch_trace.get("fetch_time_ms") or 0)
        if fetch_observability:
            fetch_observability.append_event(
                {
                    "event": "fetch_result",
                    "task_id": task.task_id,
                    "url": result.url,
                    "normalized_url": normalized_url,
                    "channel": fetch_channel or "unknown",
                    "status": "failed" if ingestion.error else "success",
                    "elapsed_ms": int(fetch_trace.get("fetch_time_ms") or 0),
                    "error_type": fetch_trace.get("error_type"),
                    "failure_reason": fetch_trace.get("failure_reason"),
                    "fallback_next": (
                        "snippet_fallback"
                        if ingestion.error and result.snippet and configurable.snippet_fallback_enabled
                        else None
                    ),
                }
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
            if bad_url_cache:
                bad_url_cache.record_failure(
                    normalized_url,
                    str(fetch_trace.get("failure_reason") or ingestion.error),
                )
            if configurable.snippet_fallback_enabled and result.snippet:
                write_snippet_fallback_to_store(
                    store=store,
                    task_id=task.task_id,
                    query=retrieval_query,
                    title=result.title or "Untitled result",
                    source_url=result.url,
                    snippet=result.snippet,
                    search_provider=result.provider,
                    retrieval_status=retrieval_status,
                    score=result.score,
                    embedding_path=f"{configurable.embedding_provider}:{configurable.embedding_model}",
                    metadata={
                        "coverage_ids": list(task.coverage_ids),
                        **source_constraint_metadata,
                        "search_round": round_number,
                        "source_family": source_family,
                        "url_policy_action": policy.action,
                        "url_policy_reason": policy.reason,
                        "fetch_error": ingestion.error,
                        "fetch_channel": fetch_channel,
                        "claim_bindable": False,
                    },
                )
                snippet_rows_written += 1
                fetch_summary["snippet_fallback"] += 1
            else:
                fetch_summary["dropped"] += 1
            continue
        if ingestion.document is None:
            fetch_summary["dropped"] += 1
            continue

        fetched += 1
        successful_docs += 1
        if bad_url_cache:
            bad_url_cache.record_success(normalized_url)
        if not ingestion.used_cached_document:
            documents_written += 1
            chunks_written += len(ingestion.chunks)

        domain = ingestion.document.domain or result.url
        selected_chunks = ingestion.chunks
        for chunk in selected_chunks:
            if legacy_rows_written >= max_chunks_total:
                break
            if domain_chunk_counts.get(domain, 0) >= max_chunks_per_domain:
                continue
            source_url = ingestion.document.canonical_url or result.url
            title = ingestion.document.title or result.title
            parent_chunk = store.get_parent_chunk(chunk)
            initial_quality, initial_reason = determine_initial_evidence_quality(
                retrieval_status=retrieval_status,
                evidence={
                    "source_url": source_url,
                    "title": title,
                    "chunk_text": chunk.text,
                    "summary": result.snippet or chunk.text[:400],
                    "search_provider": result.provider,
                    "score": result.score,
                    "is_external_source": (
                        source_url.startswith("http") and result.provider != "local_mock"
                    ),
                },
            )
            store.add_evidence(
                task_id=task.task_id,
                query=retrieval_query,
                source_url=source_url,
                title=title,
                chunk_text=chunk.text,
                summary=result.snippet or chunk.text[:400],
                search_provider=result.provider,
                retrieval_status=retrieval_status,
                evidence_quality=initial_quality,
                evidence_quality_reason=initial_reason,
                is_external_source=(
                    source_url.startswith("http") and result.provider != "local_mock"
                ),
                selected_stage="raw_fulltext",
                selected_for_writer=False,
                relevance_score=None,
                mmr_score=None,
                embedding_path=f"{configurable.embedding_provider}:{configurable.embedding_model}",
                score=result.score,
                metadata={
                    "coverage_ids": list(task.coverage_ids),
                    **source_constraint_metadata,
                    "search_round": round_number,
                    "source_family": source_family,
                    "fulltext_ingestion": True,
                    "fetch_status": "success",
                    "fetch_channel": fetch_channel,
                    "document_id": ingestion.document.document_id,
                    "chunk_id": chunk.chunk_id,
                    "parent_chunk_id": chunk.metadata.get("parent_chunk_id"),
                    "parent_context": parent_chunk.text if parent_chunk else None,
                    "citation_anchor": {
                        "chunk_id": chunk.chunk_id,
                        "document_id": ingestion.document.document_id,
                        "url": source_url,
                        "title": title,
                        "page": chunk.page_num,
                        "section": chunk.section_title,
                        "parent_chunk_id": chunk.metadata.get("parent_chunk_id"),
                    },
                    "citation_safe": ingestion.document.citation_safe,
                    "source_quality_tier": ingestion.document.source_quality_tier,
                    "language": ingestion.document.language,
                    "canonical_url": ingestion.document.canonical_url,
                    "used_cached_document": ingestion.used_cached_document,
                },
            )
            store.write_chunk_scores(
                [
                    ChunkScoreRecord(
                        score_id=f"CS_{uuid.uuid4().hex[:16]}",
                        run_id=run_id,
                        chunk_id=chunk.chunk_id,
                        event_id=event_id,
                        task_id=task.task_id,
                        relevance_score=result.score,
                        source_constraint_score=ingestion.document.source_constraint_score,
                        final_score=result.score,
                        selected_stage="raw_fulltext",
                        selected_for_writer=False,
                        rationale="Initial full-text chunk persisted from search result.",
                        score_components=_retrieval_text_score_components(chunk),
                    )
                ]
            )
            legacy_rows_written += 1
            domain_chunk_counts[domain] = domain_chunk_counts.get(domain, 0) + 1

    store.write_retrieval_event(
        RetrievalEventRecord(
            event_id=event_id,
            run_id=run_id,
            task_id=task.task_id,
            query=retrieval_query,
            provider="fulltext_ingestion",
            source_family_requested=[source_family],
            source_family_allowed=[source_family],
            timestamp=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            num_candidates=len(filtered_results),
            num_fetched=fetched,
            num_documents_written=documents_written,
            num_chunks_written=chunks_written,
            failure_reason="; ".join(failures[:3]) if failures else None,
            metadata={
                "search_round": round_number,
                "legacy_rows_written": legacy_rows_written,
                "snippet_rows_written": snippet_rows_written,
                "max_documents": max_documents,
                "max_chunks_total": max_chunks_total,
                "max_fetch_urls_per_task": max_fetch_urls,
                "max_successful_docs_per_task": max_successful_docs,
                "task_fetch_budget_seconds": task_fetch_budget_seconds,
                "query_constraint_trace": _build_fulltext_query_constraint_trace(
                    query=retrieval_query,
                    source_family=source_family,
                    filtered_results=filtered_results,
                    source_constraint_metadata=source_constraint_metadata,
                    retrieval_broker_trace=retrieval_broker_trace,
                ),
                "fetch_failure_count": len(ingestion_failures),
                "ingestion_failures": ingestion_failures,
            },
        )
    )
    if fetch_observability:
        fetch_observability.write_summary(fetch_summary)
    return legacy_rows_written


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


def _build_document_ingestion_pipeline(
    configurable: Configuration,
) -> DocumentIngestionPipeline:
    """Build ingestion pipeline with PDF parser router settings from config."""

    if configurable.enable_adaptive_evidence_chunker:
        chunker = AdaptiveEvidenceChunker(
            AdaptiveChunkConfig(
                enable_parent_child_chunks=configurable.enable_parent_child_chunks,
                enable_sentence_window_metadata=configurable.enable_sentence_window_metadata,
                enable_table_aware_chunking=configurable.enable_table_aware_chunking,
                enable_media_context=configurable.enable_media_context,
                enable_child_delimiter_split=configurable.enable_child_delimiter_split,
                enable_position_propagation=configurable.enable_position_propagation,
            )
        )
    elif configurable.enable_chunker_router:
        chunker = ChunkerRouter(
            ChunkerRouterConfig(
                method=_resolve_chunking_method(configurable),
                include_heading_content=configurable.include_heading_in_title_chunks,
                enable_parent_child_chunks=configurable.enable_parent_child_chunks,
            )
        )
    else:
        chunker = None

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

    return DocumentIngestionPipeline(
        artifact_dir=Path(configurable.evidence_store_path).parent / "artifacts",
        trace_dir=Path(configurable.dag_trace_dir),
        fetcher=DocumentFetcher(
            artifact_dir=Path(configurable.evidence_store_path).parent / "artifacts",
            connect_timeout=float(configurable.fetch_connect_timeout_seconds),
            read_timeout=float(configurable.provider_timeout_seconds),
            max_content_size_bytes=configurable.pdf_max_bytes,
            max_retries=max(0, configurable.provider_retry_attempts - 1),
            proxy_url=configurable.fetch_proxy_url,
            enable_proxy_fallback=bool(configurable.fetch_enable_proxy_fallback),
        ),
        chunker=chunker,
        pdf_router_config=PDFParserRouterConfig(
            enable_grobid_parser=configurable.enable_grobid_parser,
            grobid_server_url=configurable.grobid_server_url,
            enable_marker_parser=configurable.enable_marker_parser,
            marker_command=configurable.marker_command,
            pdf_max_pages=configurable.pdf_max_pages,
            pdf_max_bytes=configurable.pdf_max_bytes,
            pdf_enable_ocr=configurable.pdf_enable_ocr,
        ),
        parser_adapter=(
            get_parser_adapter({"parser_validation": configurable.parser_validation})
            if configurable.enable_adapter
            else None
        ),
        enable_deepdoc_parser=configurable.enable_deepdoc_parser,
        enable_block_cleaning=configurable.enable_block_cleaning,
        block_cleaning_mode=configurable.block_cleaning_mode,
        enable_vlm_media_enhancement=configurable.enable_vlm_media_enhancement,
        media_enhancer=media_enhancer,
    )


def _resolve_chunking_method(configurable: Configuration) -> ChunkMethod:
    raw_method = str(configurable.chunking_method or "token").strip().lower()
    if raw_method == "auto" and not configurable.enable_title_hierarchy_chunking:
        return ChunkMethod.TOKEN
    try:
        method = ChunkMethod(raw_method)
    except ValueError:
        method = (
            ChunkMethod.AUTO
            if configurable.enable_title_hierarchy_chunking
            else ChunkMethod.TOKEN
        )
    if method == ChunkMethod.AUTO and not configurable.enable_title_hierarchy_chunking:
        return ChunkMethod.TOKEN
    return method


async def _run_single_retrieval(
    *,
    task: ResearchTask,
    query: str,
    configurable: Configuration,
    config: RunnableConfig,
    store: EvidenceStore,
    provider_name: str,
    task_source_text: str,
    round_number: int,
    retrieval_gateway: Any | None = None,
) -> tuple:
    """Execute one retrieval round and persist evidence to the store.

    Returns (retrieval, retrieval_broker_trace, source_constraint_metadata).
    """

    # Snapshot-grounded workspace retrieval
    if retrieval_gateway is not None:
        run_id = _run_id_from_config(config, fallback="")
        attempt_id = str(config.get("configurable", {}).get("attempt_id", ""))
        retrieval_query = augment_query_for_source_constraints(query, task_source_text)

        gateway_results = await retrieval_gateway.retrieve(
            run_id=run_id,
            attempt_id=attempt_id,
            task_id=task.task_id,
            query=retrieval_query,
            coverage_ids=list(task.coverage_ids) if task.coverage_ids else [],
            preferred_source_families=list(task.preferred_source_families) if task.preferred_source_families else [],
            allowed_document_ids=list(retrieval_gateway.frozen_document_ids) if hasattr(retrieval_gateway, 'frozen_document_ids') else [],
            allow_external_search=getattr(retrieval_gateway, 'allow_external_search', False),
        )

        query_constraint = infer_query_constraint(
            query=retrieval_query,
            task_text=task_source_text,
        )
        retrieval_broker_trace = {
            "task_id": task.task_id,
            "provider": "workspace_fts5" if gateway_results else "none",
            "source_count": len(gateway_results),
            "effective_source_count": len(gateway_results),
            "actual_source_families": list(dict.fromkeys(
                str(result.get("source_family") or result.get("origin") or "local")
                for result in gateway_results
            )),
            "retrieval_status": "success" if gateway_results else "empty",
            "gateway_path": True,
        }
        source_constraint_metadata = {
            "query_constraint": query_constraint.to_dict(),
            "provider_attempts": [],
            "fallback_used": False,
            "provider_query": retrieval_query,
            "query_was_truncated": False,
            "search_errors": [],
            "gateway_path": True,
        }

        # Build RetrievalResult-compatible return
        from open_deep_research.evidence.schema import RetrievalResult
        retrieval_results = [
            SearchResult(
                title=str(r.get("title", "")),
                url=str(r.get("source_url") or r.get("url", "")),
                snippet=str(r.get("content") or r.get("chunk_text", ""))[:500],
                provider=(
                    "workspace_fts5"
                    if r.get("origin") == "workspace"
                    else str(
                        r.get("provider")
                        or r.get("source_type")
                        or "provider_chain"
                    )
                ),
                score=float(r.get("score", 0.0) or 0.0),
                raw={
                    **r,
                    "source_family": (
                        r.get("source_family")
                        or ("web" if _is_external_gateway_result(r) else "local")
                    ),
                },
            )
            for r in gateway_results
        ]
        retrieval_result = RetrievalResult(
            task_id=task.task_id,
            query=retrieval_query,
            provider="workspace_fts5" if gateway_results else "none",
            retrieval_status="success" if gateway_results else "empty",
            fallback_used=False,
            source_count=len(gateway_results),
            effective_source_count=len(gateway_results),
            search_errors=[],
            results=retrieval_results,
            provider_query=retrieval_query,
            query_was_truncated=False,
            provider_attempts=[],
        )

        # Fix #10: add retrieval run record
        store.add_retrieval_run(
            task_id=task.task_id,
            query=retrieval_query,
            provider=retrieval_result.provider,
            retrieval_status=retrieval_result.retrieval_status,
            fallback_used=False,
            source_count=retrieval_result.source_count,
            effective_source_count=retrieval_result.effective_source_count,
            search_errors=[],
        )

        external_results = [
            result
            for result, raw in zip(retrieval_results, gateway_results, strict=False)
            if _is_external_gateway_result(raw)
        ]
        if (
            external_results
            and configurable.enable_fulltext_ingestion
            and configurable.enable_chunk_level_evidence
        ):
            _persist_fulltext_evidence(
                task=task,
                retrieval_query=retrieval_query,
                filtered_results=external_results,
                retrieval_status=retrieval_result.retrieval_status,
                configurable=configurable,
                config=config,
                store=store,
                retrieval_broker_trace=retrieval_broker_trace,
                source_constraint_metadata={
                    **source_constraint_metadata,
                    "gateway_external_materialized": True,
                },
                round_number=round_number,
            )

        # Workspace chunks can be persisted directly. External gateway snippets
        # must be materialized above before they become writer-citable evidence.
        for result in gateway_results:
            source_url = result.get("source_url") or result.get("url", "")
            is_external = source_url.startswith("http") and result.get("origin") != "workspace"
            if (
                is_external
                and configurable.enable_fulltext_ingestion
                and configurable.enable_chunk_level_evidence
            ):
                continue
            search_provider = (
                result.get("provider")
                or result.get("source_type")
                or "provider_chain"
            ) if is_external else "workspace_fts5"
            source_family = "web" if is_external else "local"

            initial_quality, initial_reason = determine_initial_evidence_quality(
                retrieval_status=retrieval_result.retrieval_status,
                evidence={
                    "source_url": source_url,
                    "is_external_source": is_external,
                    "search_provider": search_provider or "workspace_fts5",
                },
            )

            store.add_evidence(
                task_id=task.task_id,
                query=retrieval_query,
                source_url=source_url,
                title=result.get("title", ""),
                chunk_text=result.get("content") or result.get("chunk_text", ""),
                summary="",
                search_provider=search_provider or "workspace_fts5",
                retrieval_status=retrieval_result.retrieval_status,
                evidence_quality=initial_quality,
                evidence_quality_reason=initial_reason,
                is_external_source=is_external,
                selected_stage="raw",
                selected_for_writer=False,
                relevance_score=result.get("score", 0.0),
                mmr_score=None,
                embedding_path=f"{configurable.embedding_provider}:{configurable.embedding_model}" if is_external else None,
                score=result.get("score", 0.0),
                metadata={
                    "origin": result.get("origin", "workspace"),
                    "workspace_id": result.get("workspace_id"),
                    "workspace_source_id": result.get("workspace_source_id"),
                    "document_id": result.get("document_id"),
                    "chunk_id": result.get("chunk_id"),
                    "source_family": source_family,
                    "coverage_ids": list(task.coverage_ids) if task.coverage_ids else [],
                    "citation_safe": bool(result.get("chunk_id"))
                    if is_external
                    else result.get("citation_safe", True),
                    "claim_bindable": bool(result.get("chunk_id")) or not is_external,
                    "retrieval_score": result.get("score"),
                    "search_round": round_number,
                },
            )

        return retrieval_result, retrieval_broker_trace, source_constraint_metadata

    # Existing web retrieval path below
    retrieval_query = augment_query_for_source_constraints(query, task_source_text)
    query_constraint = infer_query_constraint(
        query=retrieval_query,
        task_text=task_source_text,
    )
    retrieval_broker_trace = None

    if configurable.enable_retrieval_broker:
        broker = RetrievalBroker(configurable=configurable, config=config)
        broker_result = await broker.retrieve(
            RetrievalRequest(
                run_id=_run_id_from_config(config),
                task_id=task.task_id,
                coverage_ids=list(task.coverage_ids),
                task_type=task.task_type,
                query=retrieval_query,
                preferred_source_families=list(task.preferred_source_families),
                max_results_per_family=configurable.max_results_per_source_family,
                require_external_sources=True,
                allow_memory_recall=False,
            )
        )
        retrieval = broker_result.retrieval
        retrieval_broker_trace = broker_result.trace.to_dict()
    else:
        router = ProviderRouter(
            provider_chain=configurable.search_provider_chain,
            max_results=configurable.max_search_results,
            min_effective_sources=configurable.min_effective_sources,
            retry_attempts=configurable.provider_retry_attempts,
            timeout_seconds=configurable.provider_timeout_seconds,
            config=config,
        )
        retrieval = await router.retrieve(task_id=task.task_id, query=retrieval_query)

    filtered_results, source_constraint_metadata = filter_results_for_source_constraints(
        results=retrieval.results,
        task_text=task_source_text,
    )
    source_constraint_metadata = {
        **source_constraint_metadata,
        "query_constraint": query_constraint.to_dict(),
        "provider_attempts": list(retrieval.provider_attempts),
        "fallback_used": retrieval.fallback_used,
        "provider_query": retrieval.provider_query,
        "query_was_truncated": retrieval.query_was_truncated,
        "search_errors": list(retrieval.search_errors),
    }
    store.add_retrieval_run(
        task_id=task.task_id,
        query=retrieval_query,
        provider=retrieval.provider,
        retrieval_status=retrieval.retrieval_status,
        fallback_used=retrieval.fallback_used,
        source_count=retrieval.source_count,
        effective_source_count=retrieval.effective_source_count,
        search_errors=retrieval.search_errors,
    )

    if configurable.enable_fulltext_ingestion and configurable.enable_chunk_level_evidence:
        candidate_results = filtered_results
        try:
            candidate_results = await _retrieve_fulltext_candidates(
                task=task,
                query=retrieval_query,
                configurable=configurable,
                config=config,
                provider_name=provider_name,
                retrieval_broker_trace=retrieval_broker_trace,
                task_source_text=task_source_text,
                query_constraint=query_constraint.to_dict(),
            )
            candidate_results, candidate_source_metadata = filter_results_for_source_constraints(
                results=candidate_results,
                task_text=task_source_text,
            )
            source_constraint_metadata = {
                **source_constraint_metadata,
                **candidate_source_metadata,
                "candidate_provider_used": True,
                "candidate_source_family": select_candidate_source_family(
                    preferred_source_families=list(task.preferred_source_families),
                    retrieval_broker_trace=retrieval_broker_trace,
                    task_source_text=task_source_text,
                    query_constraint=query_constraint,
                    fallback="web",
                ),
                "candidate_source_families": list(
                    dict.fromkeys(
                        _source_family_from_result(result, fallback="web")
                        for result in candidate_results
                    )
                ),
            }
        except Exception as exc:
            source_constraint_metadata = {
                **source_constraint_metadata,
                "candidate_provider_used": False,
                "candidate_provider_error": str(exc),
            }
        fulltext_rows = _persist_fulltext_evidence(
            task=task,
            retrieval_query=retrieval_query,
            filtered_results=candidate_results,
            retrieval_status=retrieval.retrieval_status,
            configurable=configurable,
            config=config,
            store=store,
            retrieval_broker_trace=retrieval_broker_trace,
            source_constraint_metadata=source_constraint_metadata,
            round_number=round_number,
        )
        if fulltext_rows > 0:
            return retrieval, retrieval_broker_trace, source_constraint_metadata

    candidates = chunk_search_results(
        task_id=task.task_id,
        query=retrieval_query,
        results=filtered_results,
    )
    for candidate in candidates:
        candidate_payload = candidate.to_dict()
        initial_quality, initial_reason = determine_initial_evidence_quality(
            retrieval_status=retrieval.retrieval_status,
            evidence={
                **candidate_payload,
                "is_external_source": (
                    candidate.source_url.startswith("http")
                    and candidate.search_provider != "local_mock"
                ),
            },
        )
        store.add_evidence(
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
                candidate.source_url.startswith("http")
                and candidate.search_provider != "local_mock"
            ),
            selected_stage="raw",
            selected_for_writer=False,
            relevance_score=None,
            mmr_score=None,
            embedding_path=f"{configurable.embedding_provider}:{configurable.embedding_model}",
            score=candidate.score,
            metadata={
                "coverage_ids": list(task.coverage_ids),
                **source_constraint_metadata,
                "search_round": round_number,
                "source_family": (
                    retrieval_broker_trace["actual_source_families"][0]
                    if retrieval_broker_trace
                    and retrieval_broker_trace.get("actual_source_families")
                    else candidate.search_provider
                ),
            },
        )

    return retrieval, retrieval_broker_trace, source_constraint_metadata


async def _run_dag_research_task(
    task: ResearchTask,
    parent_outputs: dict[str, TaskOutput],
    config: RunnableConfig,
    *,
    retrieval_gateway: Any | None = None,
) -> TaskOutput:
    """Execute one DAG task with adaptive multi-round search, retrieval, compression, and synthesis."""

    del parent_outputs
    configurable = Configuration.from_runnable_config(config)
    provider_name = get_config_value(configurable.search_api)
    store = EvidenceStore(configurable.evidence_store_path)
    start_time = time.monotonic()
    task_source_text = _task_source_constraint_text(task)

    # --- Adaptive search loop state ---
    search_rounds: list[dict[str, Any]] = []
    final_retrieval_broker_trace = None
    final_retrieval = None
    final_source_constraint_metadata: dict[str, Any] = {}
    adaptive_enabled = (
        configurable.enable_adaptive_task_search
        and configurable.max_task_search_rounds > 1
        and task.task_type != "synthesis"
    )
    fulltext_iterative_enabled = is_evidence_centric_task_enabled(
        configurable=configurable,
        task=task,
    )
    max_rounds = evidence_round_limit(
        configurable=configurable,
        evidence_centric_enabled=fulltext_iterative_enabled,
        adaptive_enabled=adaptive_enabled,
    )
    stop_reason = "max_rounds_reached"
    current_query = task.query

    # --- Load MCP tools once for tool-call support (Layer 3) ---
    mcp_tools_by_name: dict[str, Any] = {}
    if configurable.mcp_config is not None and configurable.mcp_config.tools:
        try:
            all_tools = await get_all_tools(config)
            mcp_tools_by_name = {
                tool.name if hasattr(tool, "name") else str(tool.get("name", "")): tool
                for tool in all_tools
                if hasattr(tool, "name") and tool.name not in {"web_search", "ResearchComplete", "think_tool"}
            }
        except Exception:
            mcp_tools_by_name = {}

    for round_count in range(1, max_rounds + 1):
        # --- Step 1: Execute retrieval ---
        retrieval, retrieval_broker_trace, source_constraint_metadata = (
            await _run_single_retrieval(
                task=task,
                query=current_query,
                configurable=configurable,
                config=config,
                store=store,
                provider_name=provider_name,
                task_source_text=task_source_text,
                round_number=round_count,
                retrieval_gateway=retrieval_gateway,
            )
        )
        final_retrieval = retrieval
        final_retrieval_broker_trace = retrieval_broker_trace
        final_source_constraint_metadata = source_constraint_metadata

        # Record round evidence IDs
        round_evidence_rows = store.search_by_task(task.task_id)
        round_evidence_ids = [
            int(row["id"]) for row in round_evidence_rows if row.get("id") is not None
        ]

        search_rounds.append({
            "round": round_count,
            "query": current_query,
            "action": "search",
            "retrieval_status": retrieval.retrieval_status,
            "provider": retrieval.provider,
            "source_count": retrieval.source_count,
            "effective_source_count": retrieval.effective_source_count,
            "evidence_ids": round_evidence_ids,
            "fallback_used": retrieval.fallback_used,
        })

        if fulltext_iterative_enabled:
            accumulated_evidence = store.search_by_task(task.task_id)
            evidence_decision = decide_evidence_round(
                task=task,
                configurable=configurable,
                evidence_rows=accumulated_evidence,
                current_query=current_query,
                attempted_queries=[str(round_info["query"]) for round_info in search_rounds],
                round_number=round_count,
                max_rounds=max_rounds,
                task_source_text=task_source_text,
            )
            search_rounds[-1].update(evidence_decision.to_round_metadata())
            if evidence_decision.should_continue and evidence_decision.next_query:
                current_query = evidence_decision.next_query
                continue
            if evidence_decision.stop_reason:
                stop_reason = evidence_decision.stop_reason
                break

        # --- Step 2: Early exit if last round ---
        if round_count == max_rounds:
            stop_reason = "max_rounds_reached"
            break

        # --- Step 3: LLM evaluation (Layer 1) + optional tool call (Layer 3) ---
        accumulated_evidence = store.search_by_task(task.task_id)

        decision = await evaluate_and_decide(
            task=task,
            accumulated_evidence=accumulated_evidence,
            search_rounds=[
                SearchRound(**r) for r in search_rounds
            ],
            configurable=configurable,
            config=config,
        )

        if decision.action.value == "stop":
            stop_reason = "evidence_sufficient"
            break

        if decision.action.value == "call_tool" and decision.tool_name in mcp_tools_by_name:
            # Layer 3: Execute MCP tool and feed results back as evidence
            try:
                tool = mcp_tools_by_name[decision.tool_name]
                tool_result = await tool.ainvoke(decision.tool_args, config)
                tool_result_text = str(tool_result)
                if tool_result_text.strip():
                    store.add_evidence(
                        task_id=task.task_id,
                        query=f"[tool:{decision.tool_name}] {json.dumps(decision.tool_args)}",
                        source_url="",
                        title=f"MCP Tool: {decision.tool_name}",
                        chunk_text=tool_result_text[:5000],
                        summary=tool_result_text[:2000],
                        search_provider="mcp_tool",
                        retrieval_status="success",
                        evidence_quality="medium",
                        evidence_quality_reason="MCP tool output, not externally verified.",
                        is_external_source=False,
                        selected_stage="raw",
                        selected_for_writer=False,
                        relevance_score=None,
                        mmr_score=None,
                        embedding_path=f"{configurable.embedding_provider}:{configurable.embedding_model}",
                        score=0.5,
                        metadata={
                            "coverage_ids": list(task.coverage_ids),
                            "search_round": round_count,
                            "source_family": "mcp",
                            "tool_name": decision.tool_name,
                        },
                    )
                search_rounds.append({
                    "round": round_count,
                    "query": f"[tool:{decision.tool_name}]",
                    "action": "call_tool",
                    "retrieval_status": "success",
                    "provider": "mcp_tool",
                    "source_count": 1 if tool_result_text.strip() else 0,
                    "effective_source_count": 1 if tool_result_text.strip() else 0,
                    "evidence_ids": [],
                    "fallback_used": False,
                    "tool_name": decision.tool_name,
                    "tool_args": decision.tool_args,
                })
            except Exception as exc:
                search_rounds.append({
                    "round": round_count,
                    "query": f"[tool:{decision.tool_name}]",
                    "action": "call_tool",
                    "retrieval_status": "failed",
                    "provider": "mcp_tool",
                    "source_count": 0,
                    "effective_source_count": 0,
                    "evidence_ids": [],
                    "fallback_used": False,
                    "tool_name": decision.tool_name,
                    "tool_error": str(exc),
                })
            continue

        if decision.action.value == "search" and decision.new_query:
            current_query = decision.new_query
        else:
            # Default: stop if no clear direction
            stop_reason = "evidence_sufficient"
            break

    # --- Step 4: Compress ALL accumulated evidence ---
    task_evidence_rows = store.search_by_task(task.task_id)
    writer_candidate_rows = task_evidence_rows
    if configurable.enable_fulltext_ingestion and configurable.enable_chunk_level_evidence:
        writer_candidate_rows = [
            row for row in task_evidence_rows if _evidence_row_chunk_id(row)
        ]
    selected_evidence, compression_result = await compress_evidence(
        configurable=configurable,
        task_id=task.task_id,
        query=task.query,
        retrieval_status=final_retrieval.retrieval_status if final_retrieval else "failed",
        evidence_rows=writer_candidate_rows,
        l1_top_k=configurable.compression_l1_top_k,
        l2_top_k=configurable.compression_l2_top_k,
        l3_top_k=configurable.compression_l3_top_k,
    )
    for selection_update in compression_result.selection_updates:
        store.update_evidence_quality(
            evidence_id=int(selection_update["evidence_id"]),
            evidence_quality=selection_update.get("evidence_quality"),
            evidence_quality_reason=selection_update.get("evidence_quality_reason"),
            selected_stage=selection_update.get("selected_stage"),
            selected_for_writer=selection_update.get("selected_for_writer"),
            relevance_score=selection_update.get("relevance_score"),
            mmr_score=selection_update.get("mmr_score"),
        )

    selected_evidence_ids = [
        int(row["id"]) for row in selected_evidence if row.get("id") is not None
    ]
    selected_evidence = store.get_by_ids(selected_evidence_ids)
    run_id = _run_id_from_config(config)
    chunk_compression_trace = None
    if configurable.enable_fulltext_ingestion and configurable.enable_chunk_level_evidence:
        chunk_rows_by_id = {
            str(chunk_id): row
            for row in task_evidence_rows
            for chunk_id in [_evidence_row_chunk_id(row)]
            if chunk_id
        }
        if chunk_rows_by_id:
            chunks = store.get_chunks(list(chunk_rows_by_id.keys()))
            documents_by_id = {}
            for chunk in chunks:
                document = store.get_document(chunk.document_id)
                if document:
                    documents_by_id[document.document_id] = document
            source_requirement = (
                SourceRequirement(require_peer_reviewed=True)
                if requires_peer_reviewed_journal_sources(task_source_text)
                else None
            )
            chunk_scores = [
                ChunkScoreRecord(
                    score_id=f"LEGACY_{row['id']}",
                    run_id=run_id,
                    chunk_id=str(_evidence_row_chunk_id(row)),
                    task_id=task.task_id,
                    relevance_score=float(row.get("relevance_score") or row.get("score") or 0.0),
                    final_score=float(row.get("score") or row.get("relevance_score") or 0.0),
                    selected_stage=row.get("selected_stage") or "raw_fulltext",
                    selected_for_writer=bool(row.get("selected_for_writer")),
                )
                for row in chunk_rows_by_id.values()
                if row.get("id") is not None
            ]
            selected_chunks, chunk_compression_result = await compress_chunks(
                configurable=configurable,
                run_id=run_id,
                task_id=task.task_id,
                query=task.query,
                chunks=chunks,
                chunk_scores=chunk_scores,
                source_requirement=source_requirement,
                documents_by_id=documents_by_id,
                store=store,
                l1_top_k=configurable.compression_l1_top_k,
                l2_top_k=configurable.compression_l2_top_k,
                l3_top_k=configurable.compression_l3_top_k,
            )
            chunk_compression_trace = chunk_compression_result.to_dict()
            if selected_chunks:
                selected_chunk_ids = [chunk.chunk_id for chunk in selected_chunks]
                selected_evidence = [
                    chunk_rows_by_id[chunk_id]
                    for chunk_id in selected_chunk_ids
                    if chunk_id in chunk_rows_by_id
                ]
                selected_evidence_ids = [
                    int(row["id"]) for row in selected_evidence if row.get("id") is not None
                ]
                for row in selected_evidence:
                    store.update_evidence_quality(
                        evidence_id=int(row["id"]),
                        evidence_quality="high",
                        evidence_quality_reason="Included in final writer evidence context by chunk compression.",
                        selected_stage="writer",
                        selected_for_writer=True,
                        relevance_score=row.get("relevance_score"),
                        mmr_score=row.get("mmr_score"),
                    )
                selected_evidence = store.get_by_ids(selected_evidence_ids)

    for evidence_id in selected_evidence_ids:
        store.mark_used(evidence_id)
    used_chunk_ids = [
        str(row["metadata"]["chunk_id"])
        for row in selected_evidence
        if isinstance(row.get("metadata"), dict) and row["metadata"].get("chunk_id")
    ]
    if used_chunk_ids:
        store.mark_chunks_selected_for_writer(
            run_id=run_id,
            task_id=task.task_id,
            chunk_ids=used_chunk_ids,
            stage="writer",
        )
    sufficiency_result = check_task_sufficiency(
        evidence_rows=selected_evidence,
        min_evidence_count=1,
        min_independent_documents=(
            configurable.min_independent_documents_for_high_risk
            if configurable.enable_evidence_sufficiency_judge
            else 1
        ),
        high_risk=task.priority == "high",
    )
    task_evidence_rows = store.search_by_task(task.task_id)
    evidence_quality = aggregate_task_evidence_quality(task_evidence_rows)
    store.add_compression_run(
        task_id=task.task_id,
        query=task.query,
        raw_tokens=compression_result.raw_tokens,
        compressed_tokens=compression_result.compressed_tokens,
        compression_ratio=compression_result.compression_ratio,
        raw_chunks=compression_result.raw_chunks,
        selected_chunks=compression_result.selected_chunks,
        strategy=compression_result.strategy,
    )
    evidence_context = _build_evidence_context(
        task=task,
        retrieval_status=final_retrieval.retrieval_status if final_retrieval else "failed",
        search_provider=final_retrieval.provider if final_retrieval else "",
        fallback_used=final_retrieval.fallback_used if final_retrieval else False,
        evidence_quality=evidence_quality,
        selected_evidence=selected_evidence,
        max_context_tokens=configurable.max_context_tokens,
        include_scores_in_context=configurable.include_scores_in_context,
    )

    if selected_evidence:
        summary = await _synthesize_task_summary(
            task=task,
            evidence_context=evidence_context,
            config=config,
        )
    else:
        summary = (
            f"No strong external evidence was retrieved for task {task.task_id}. "
            "Treat this output as low-confidence context."
        )

    return TaskOutput(
        task_id=task.task_id,
        task_type=task.task_type,
        status="SUCCESS",
        summary=summary,
        key_findings=[
            {
                "finding": finding,
                "evidence": (
                    f"E{selected_evidence[index]['id']}"
                    if index < len(selected_evidence) and selected_evidence[index].get("id")
                    else ""
                ),
                "source_hint": selected_evidence[index].get("source_url", "")
                if index < len(selected_evidence)
                else "",
                "confidence": "medium"
                if evidence_quality in {"high", "medium"}
                else "low",
            }
            for index, finding in enumerate(_extract_bullet_findings(summary))
        ],
        sources=[
            {
                "title": row.get("title", "Source"),
                "url": row.get("source_url", ""),
                "snippet": row.get("summary", ""),
            }
            for row in selected_evidence
        ],
        raw_notes=evidence_context,
        open_questions=[],
        confidence="medium" if evidence_quality in {"high", "medium"} else "low",
        retrieval_status=final_retrieval.retrieval_status if final_retrieval else "failed",
        search_provider=final_retrieval.provider if final_retrieval else "",
        fallback_used=final_retrieval.fallback_used if final_retrieval else False,
        source_count=final_retrieval.source_count if final_retrieval else 0,
        effective_source_count=final_retrieval.effective_source_count if final_retrieval else 0,
        evidence_ids=selected_evidence_ids,
        coverage_ids=list(task.coverage_ids),
        evidence_quality=evidence_quality,
        latency_seconds=round(time.monotonic() - start_time, 3),
        metadata={
            "search_errors": final_retrieval.search_errors if final_retrieval else [],
            "provider_query": final_retrieval.provider_query if final_retrieval else None,
            "query_was_truncated": final_retrieval.query_was_truncated if final_retrieval else False,
            **final_source_constraint_metadata,
            "retrieval_trace": final_retrieval.to_dict() if final_retrieval else {},
            "retrieval_broker_trace": final_retrieval_broker_trace,
            "compression_trace": compression_result.to_dict(),
            "chunk_compression_trace": chunk_compression_trace,
            "selected_evidence": selected_evidence,
            "used_chunk_ids": used_chunk_ids,
            "selected_chunks": used_chunk_ids,
            "sufficiency": sufficiency_result.to_dict(),
            "embedding_mode": compression_result.embedding_mode,
            "embedding_provider": compression_result.embedding_provider,
            "embedding_model": compression_result.embedding_model,
            "adaptive_search": {
                "enabled": adaptive_enabled,
                "total_rounds": len(search_rounds),
                "max_rounds": max_rounds,
                "stop_reason": stop_reason,
                "rounds": search_rounds,
            },
            "iterative_task_retrieval": {
                "enabled": fulltext_iterative_enabled,
                "total_rounds": len(search_rounds),
                "max_rounds": max_rounds,
                "stop_reason": stop_reason,
                "rounds": search_rounds if fulltext_iterative_enabled else [],
            },
        },
    )


async def run_dag_research_supervisor(state: SupervisorState, config: RunnableConfig):
    """Execute research supervision through the DAG planner and executor."""

    engine = AgentXResearchEngine(
        state=state,
        config=config,
        task_runner=_run_dag_research_task,
        coverage_planner=generate_coverage_plan,
        dag_planner=generate_dag_plan,
    )
    return await engine.run()


async def clarify_with_user(state: AgentState, config: RunnableConfig) -> Command[Literal["write_research_brief", "__end__"]]:
    """Analyze user messages and ask clarifying questions if the research scope is unclear.
    
    This function determines whether the user's request needs clarification before proceeding
    with research. If clarification is disabled or not needed, it proceeds directly to research.
    
    Args:
        state: Current agent state containing user messages
        config: Runtime configuration with model settings and preferences
        
    Returns:
        Command to either end with a clarifying question or proceed to research brief
    """
    # Step 1: Check if clarification is enabled in configuration
    configurable = Configuration.from_runnable_config(config)
    if not configurable.allow_clarification:
        # Skip clarification step and proceed directly to research
        return Command(goto="write_research_brief")
    
    # Step 2: Prepare the model for structured clarification analysis
    messages = state["messages"]
    # Configure model with structured output and retry logic
    clarification_model = (
        build_chat_model(
            configurable.research_model,
            configurable.research_model_max_tokens,
            get_api_key_for_model(configurable.research_model, config),
            tags=["langsmith:nostream"],
        )
        .with_structured_output(
            ClarifyWithUser,
            **get_structured_output_kwargs(configurable.research_model),
        )
        .with_retry(stop_after_attempt=configurable.max_structured_output_retries)
    )
    
    # Step 3: Analyze whether clarification is needed
    prompt_content = clarify_with_user_instructions.format(
        messages=get_buffer_string(messages), 
        date=get_today_str()
    )
    response = await clarification_model.ainvoke(
        prepare_structured_output_messages(
            configurable.research_model,
            [HumanMessage(content=prompt_content)],
        )
    )
    
    # Step 4: Route based on clarification analysis
    if response.need_clarification:
        # End with clarifying question for user
        return Command(
            goto=END, 
            update={"messages": [AIMessage(content=response.question)]}
        )
    else:
        # Proceed to research with verification message
        return Command(
            goto="write_research_brief", 
            update={"messages": [AIMessage(content=response.verification)]}
        )


async def write_research_brief(state: AgentState, config: RunnableConfig) -> Command[Literal["research_supervisor"]]:
    """Transform user messages into a structured research brief and initialize supervisor.
    
    This function analyzes the user's messages and generates a focused research brief
    that will guide the research supervisor. It also sets up the initial supervisor
    context with appropriate prompts and instructions.
    
    Args:
        state: Current agent state containing user messages
        config: Runtime configuration with model settings
        
    Returns:
        Command to proceed to research supervisor with initialized context
    """
    # Step 1: Set up the research model for structured output
    configurable = Configuration.from_runnable_config(config)
    # Configure model for structured research question generation
    research_model = (
        build_chat_model(
            configurable.research_model,
            configurable.research_model_max_tokens,
            get_api_key_for_model(configurable.research_model, config),
            tags=["langsmith:nostream"],
        )
        .with_structured_output(
            ResearchQuestion,
            **get_structured_output_kwargs(configurable.research_model),
        )
        .with_retry(stop_after_attempt=configurable.max_structured_output_retries)
    )
    
    # Step 2: Generate structured research brief from user messages
    prompt_content = transform_messages_into_research_topic_prompt.format(
        messages=get_buffer_string(state.get("messages", [])),
        date=get_today_str()
    )
    response = await research_model.ainvoke(
        prepare_structured_output_messages(
            configurable.research_model,
            [HumanMessage(content=prompt_content)],
        )
    )
    
    # Step 3: Initialize supervisor with research brief and instructions
    supervisor_system_prompt = lead_researcher_prompt.format(
        date=get_today_str(),
        max_concurrent_research_units=configurable.max_concurrent_research_units,
        max_researcher_iterations=configurable.max_researcher_iterations
    )
    
    return Command(
        goto="research_supervisor", 
        update={
            "research_brief": response.research_brief,
            "supervisor_messages": {
                "type": "override",
                "value": [
                    SystemMessage(content=supervisor_system_prompt),
                    HumanMessage(content=response.research_brief)
                ]
            }
        }
    )


async def supervisor(state: SupervisorState, config: RunnableConfig) -> Command[Literal["supervisor_tools"]]:
    """Lead research supervisor that plans research strategy and delegates to researchers.
    
    The supervisor analyzes the research brief and decides how to break down the research
    into manageable tasks. It can use think_tool for strategic planning, ConductResearch
    to delegate tasks to sub-researchers, or ResearchComplete when satisfied with findings.
    
    Args:
        state: Current supervisor state with messages and research context
        config: Runtime configuration with model settings
        
    Returns:
        Command to proceed to supervisor_tools for tool execution
    """
    # Step 1: Configure the supervisor model with available tools
    configurable = Configuration.from_runnable_config(config)
    if configurable.enable_dag_research_planning:
        return Command(
            goto="supervisor_tools",
            update={
                "research_iterations": state.get("research_iterations", 0) + 1
            }
        )
    # Available tools: research delegation, completion signaling, and strategic thinking
    lead_researcher_tools = [ConductResearch, ResearchComplete, think_tool]
    
    # Configure model with tools, retry logic, and model settings
    research_model = (
        build_chat_model(
            configurable.research_model,
            configurable.research_model_max_tokens,
            get_api_key_for_model(configurable.research_model, config),
            tags=["langsmith:nostream"],
        )
        .bind_tools(lead_researcher_tools)
        .with_retry(stop_after_attempt=configurable.max_structured_output_retries)
    )
    
    # Step 2: Generate supervisor response based on current context
    supervisor_messages = state.get("supervisor_messages", [])
    response = await research_model.ainvoke(supervisor_messages)
    
    # Step 3: Update state and proceed to tool execution
    return Command(
        goto="supervisor_tools",
        update={
            "supervisor_messages": [response],
            "research_iterations": state.get("research_iterations", 0) + 1
        }
    )

async def supervisor_tools(state: SupervisorState, config: RunnableConfig) -> Command[Literal["supervisor", "__end__"]]:
    """Execute tools called by the supervisor, including research delegation and strategic thinking.
    
    This function handles three types of supervisor tool calls:
    1. think_tool - Strategic reflection that continues the conversation
    2. ConductResearch - Delegates research tasks to sub-researchers
    3. ResearchComplete - Signals completion of research phase
    
    Args:
        state: Current supervisor state with messages and iteration count
        config: Runtime configuration with research limits and model settings
        
    Returns:
        Command to either continue supervision loop or end research phase
    """
    # Step 1: Extract current state and check exit conditions
    configurable = Configuration.from_runnable_config(config)
    if configurable.enable_dag_research_planning:
        dag_result = await run_dag_research_supervisor(state, config)
        if dag_result is not None:
            return Command(goto=END, update=dag_result)
    supervisor_messages = state.get("supervisor_messages", [])
    research_iterations = state.get("research_iterations", 0)
    most_recent_message = supervisor_messages[-1]
    tool_calls = getattr(most_recent_message, "tool_calls", []) or []
    
    # Define exit criteria for research phase
    exceeded_allowed_iterations = research_iterations > configurable.max_researcher_iterations
    no_tool_calls = not tool_calls
    research_complete_tool_call = any(
        tool_call["name"] == "ResearchComplete" 
        for tool_call in tool_calls
    )
    
    # Exit if any termination condition is met
    if exceeded_allowed_iterations or no_tool_calls or research_complete_tool_call:
        return Command(
            goto=END,
            update={
                "notes": get_notes_from_tool_calls(supervisor_messages),
                "research_brief": state.get("research_brief", "")
            }
        )
    
    # Step 2: Process all tool calls together (both think_tool and ConductResearch)
    all_tool_messages = []
    update_payload = {"supervisor_messages": []}
    
    # Handle think_tool calls (strategic reflection)
    think_tool_calls = [
        tool_call for tool_call in tool_calls
        if tool_call["name"] == "think_tool"
    ]
    
    for tool_call in think_tool_calls:
        reflection_content = tool_call["args"]["reflection"]
        all_tool_messages.append(ToolMessage(
            content=f"Reflection recorded: {reflection_content}",
            name="think_tool",
            tool_call_id=tool_call["id"]
        ))
    
    # Handle ConductResearch calls (research delegation)
    conduct_research_calls = [
        tool_call for tool_call in tool_calls
        if tool_call["name"] == "ConductResearch"
    ]
    
    if conduct_research_calls:
        try:
            # Limit concurrent research units to prevent resource exhaustion
            allowed_conduct_research_calls = conduct_research_calls[:configurable.max_concurrent_research_units]
            overflow_conduct_research_calls = conduct_research_calls[configurable.max_concurrent_research_units:]
            
            # Execute research tasks in parallel
            research_tasks = [
                researcher_subgraph.ainvoke({
                    "researcher_messages": [
                        HumanMessage(content=tool_call["args"]["research_topic"])
                    ],
                    "research_topic": tool_call["args"]["research_topic"]
                }, config) 
                for tool_call in allowed_conduct_research_calls
            ]
            
            tool_results = await asyncio.gather(*research_tasks)
            
            # Create tool messages with research results
            for observation, tool_call in zip(tool_results, allowed_conduct_research_calls, strict=False):
                all_tool_messages.append(ToolMessage(
                    content=observation.get("compressed_research", "Error synthesizing research report: Maximum retries exceeded"),
                    name=tool_call["name"],
                    tool_call_id=tool_call["id"]
                ))
            
            # Handle overflow research calls with error messages
            for overflow_call in overflow_conduct_research_calls:
                all_tool_messages.append(ToolMessage(
                    content=f"Error: Did not run this research as you have already exceeded the maximum number of concurrent research units. Please try again with {configurable.max_concurrent_research_units} or fewer research units.",
                    name="ConductResearch",
                    tool_call_id=overflow_call["id"]
                ))
            
            # Aggregate raw notes from all research results
            raw_notes_concat = "\n".join([
                "\n".join(observation.get("raw_notes", [])) 
                for observation in tool_results
            ])
            
            if raw_notes_concat:
                update_payload["raw_notes"] = [raw_notes_concat]
                
        except Exception as e:
            # Handle research execution errors
            if is_token_limit_exceeded(e, configurable.research_model) or True:
                # Token limit exceeded or other error - end research phase
                return Command(
                    goto=END,
                    update={
                        "notes": get_notes_from_tool_calls(supervisor_messages),
                        "research_brief": state.get("research_brief", "")
                    }
                )
    
    # Step 3: Return command with all tool results
    update_payload["supervisor_messages"] = all_tool_messages
    return Command(
        goto="supervisor",
        update=update_payload
    ) 

# Supervisor Subgraph Construction
# Creates the supervisor workflow that manages research delegation and coordination
supervisor_builder = StateGraph(SupervisorState, context_schema=Configuration)

# Add supervisor nodes for research management
supervisor_builder.add_node("supervisor", supervisor)           # Main supervisor logic
supervisor_builder.add_node("supervisor_tools", supervisor_tools)  # Tool execution handler

# Define supervisor workflow edges
supervisor_builder.add_edge(START, "supervisor")  # Entry point to supervisor

# Compile supervisor subgraph for use in main workflow
supervisor_subgraph = supervisor_builder.compile()

async def researcher(state: ResearcherState, config: RunnableConfig) -> Command[Literal["researcher_tools"]]:
    """Individual researcher that conducts focused research on specific topics.
    
    This researcher is given a specific research topic by the supervisor and uses
    available tools (search, think_tool, MCP tools) to gather comprehensive information.
    It can use think_tool for strategic planning between searches.
    
    Args:
        state: Current researcher state with messages and topic context
        config: Runtime configuration with model settings and tool availability
        
    Returns:
        Command to proceed to researcher_tools for tool execution
    """
    # Step 1: Load configuration and validate tool availability
    configurable = Configuration.from_runnable_config(config)
    researcher_messages = state.get("researcher_messages", [])
    
    # Get all available research tools (search, MCP, think_tool)
    tools = await get_all_tools(config)
    if len(tools) == 0:
        raise ValueError(
            "No tools found to conduct research: Please configure either your "
            "search API or add MCP tools to your configuration."
        )
    
    # Step 2: Configure the researcher model with tools
    # Prepare system prompt with MCP context if available
    researcher_prompt = research_system_prompt.format(
        mcp_prompt=configurable.mcp_prompt or "", 
        date=get_today_str()
    )
    
    # Configure model with tools, retry logic, and settings
    research_model = (
        build_chat_model(
            configurable.research_model,
            configurable.research_model_max_tokens,
            get_api_key_for_model(configurable.research_model, config),
            tags=["langsmith:nostream"],
        )
        .bind_tools(tools)
        .with_retry(stop_after_attempt=configurable.max_structured_output_retries)
    )
    
    # Step 3: Generate researcher response with system context
    messages = [SystemMessage(content=researcher_prompt)] + researcher_messages
    response = await research_model.ainvoke(messages)
    
    # Step 4: Update state and proceed to tool execution
    return Command(
        goto="researcher_tools",
        update={
            "researcher_messages": [response],
            "tool_call_iterations": state.get("tool_call_iterations", 0) + 1
        }
    )

# Tool Execution Helper Function
async def execute_tool_safely(tool, args, config):
    """Safely execute a tool with error handling."""
    try:
        return await tool.ainvoke(args, config)
    except Exception as e:
        return f"Error executing tool: {str(e)}"


async def researcher_tools(state: ResearcherState, config: RunnableConfig) -> Command[Literal["researcher", "compress_research"]]:
    """Execute tools called by the researcher, including search tools and strategic thinking.
    
    This function handles various types of researcher tool calls:
    1. think_tool - Strategic reflection that continues the research conversation
    2. Search tools (tavily_search, web_search) - Information gathering
    3. MCP tools - External tool integrations
    4. ResearchComplete - Signals completion of individual research task
    
    Args:
        state: Current researcher state with messages and iteration count
        config: Runtime configuration with research limits and tool settings
        
    Returns:
        Command to either continue research loop or proceed to compression
    """
    # Step 1: Extract current state and check early exit conditions
    configurable = Configuration.from_runnable_config(config)
    researcher_messages = state.get("researcher_messages", [])
    most_recent_message = researcher_messages[-1]
    tool_calls = getattr(most_recent_message, "tool_calls", []) or []
    
    # Early exit if no tool calls were made (including native web search)
    has_tool_calls = bool(tool_calls)
    has_native_search = (
        openai_websearch_called(most_recent_message) or 
        anthropic_websearch_called(most_recent_message)
    )
    
    if not has_tool_calls and not has_native_search:
        return Command(goto="compress_research")
    
    # Step 2: Handle other tool calls (search, MCP tools, etc.)
    tools = await get_all_tools(config)
    tools_by_name = {
        tool.name if hasattr(tool, "name") else tool.get("name", "web_search"): tool 
        for tool in tools
    }
    
    # Execute all tool calls in parallel
    tool_execution_tasks = [
        execute_tool_safely(tools_by_name[tool_call["name"]], tool_call["args"], config) 
        for tool_call in tool_calls
    ]
    observations = await asyncio.gather(*tool_execution_tasks)
    
    # Create tool messages from execution results
    tool_outputs = [
        ToolMessage(
            content=observation,
            name=tool_call["name"],
            tool_call_id=tool_call["id"]
        ) 
        for observation, tool_call in zip(observations, tool_calls, strict=False)
    ]
    
    # Step 3: Check late exit conditions (after processing tools)
    exceeded_iterations = state.get("tool_call_iterations", 0) >= configurable.max_react_tool_calls
    research_complete_called = any(
        tool_call["name"] == "ResearchComplete" 
        for tool_call in tool_calls
    )
    
    if exceeded_iterations or research_complete_called:
        # End research and proceed to compression
        return Command(
            goto="compress_research",
            update={"researcher_messages": tool_outputs}
        )
    
    # Continue research loop with tool results
    return Command(
        goto="researcher",
        update={"researcher_messages": tool_outputs}
    )

async def compress_research(state: ResearcherState, config: RunnableConfig):
    """Compress and synthesize research findings into a concise, structured summary.
    
    This function takes all the research findings, tool outputs, and AI messages from
    a researcher's work and distills them into a clean, comprehensive summary while
    preserving all important information and findings.
    
    Args:
        state: Current researcher state with accumulated research messages
        config: Runtime configuration with compression model settings
        
    Returns:
        Dictionary containing compressed research summary and raw notes
    """
    # Step 1: Configure the compression model
    configurable = Configuration.from_runnable_config(config)
    synthesizer_model = build_chat_model(
        configurable.compression_model,
        configurable.compression_model_max_tokens,
        get_api_key_for_model(configurable.compression_model, config),
        tags=["langsmith:nostream"],
    )
    
    # Step 2: Prepare messages for compression
    researcher_messages = state.get("researcher_messages", [])
    
    # Add instruction to switch from research mode to compression mode
    researcher_messages.append(HumanMessage(content=compress_research_simple_human_message))
    
    # Step 3: Attempt compression with retry logic for token limit issues
    synthesis_attempts = 0
    max_attempts = 3
    
    while synthesis_attempts < max_attempts:
        try:
            # Create system prompt focused on compression task
            compression_prompt = compress_research_system_prompt.format(date=get_today_str())
            messages = [SystemMessage(content=compression_prompt)] + researcher_messages
            
            # Execute compression
            response = await synthesizer_model.ainvoke(messages)
            
            # Extract raw notes from all tool and AI messages
            raw_notes_content = "\n".join([
                str(message.content) 
                for message in filter_messages(researcher_messages, include_types=["tool", "ai"])
            ])
            
            # Return successful compression result
            return {
                "compressed_research": str(response.content),
                "raw_notes": [raw_notes_content]
            }
            
        except Exception as e:
            synthesis_attempts += 1
            
            # Handle token limit exceeded by removing older messages
            if is_token_limit_exceeded(e, configurable.research_model):
                researcher_messages = remove_up_to_last_ai_message(researcher_messages)
                continue
            
            # For other errors, continue retrying
            continue
    
    # Step 4: Return error result if all attempts failed
    raw_notes_content = "\n".join([
        str(message.content) 
        for message in filter_messages(researcher_messages, include_types=["tool", "ai"])
    ])
    
    return {
        "compressed_research": "Error synthesizing research report: Maximum retries exceeded",
        "raw_notes": [raw_notes_content]
    }

# Researcher Subgraph Construction
# Creates individual researcher workflow for conducting focused research on specific topics
researcher_builder = StateGraph(
    ResearcherState,
    output_schema=ResearcherOutputState,
    context_schema=Configuration,
)

# Add researcher nodes for research execution and compression
researcher_builder.add_node("researcher", researcher)                 # Main researcher logic
researcher_builder.add_node("researcher_tools", researcher_tools)     # Tool execution handler
researcher_builder.add_node("compress_research", compress_research)   # Research compression

# Define researcher workflow edges
researcher_builder.add_edge(START, "researcher")           # Entry point to researcher
researcher_builder.add_edge("compress_research", END)      # Exit point after compression

# Compile researcher subgraph for parallel execution by supervisor
researcher_subgraph = researcher_builder.compile()


def _resolve_final_writer_models(configurable: Configuration) -> tuple[str, str | None]:
    """Resolve primary and fallback final writer models from configuration."""

    fallback_model = (
        configurable.final_writer_fallback_model.strip()
        if configurable.final_writer_fallback_model
        else None
    )
    if configurable.enable_pro_final_writer:
        primary_model = configurable.final_report_model
    else:
        primary_model = fallback_model or configurable.final_report_model
        fallback_model = None
    if fallback_model == primary_model:
        fallback_model = None
    return primary_model, fallback_model


async def _invoke_final_writer_with_fallback(
    *,
    prompt: str,
    configurable: Configuration,
    config: RunnableConfig,
) -> tuple[AIMessage, dict[str, object]]:
    """Invoke the final writer and fall back to the original writer if needed."""

    primary_model, fallback_model = _resolve_final_writer_models(configurable)
    started_at = time.perf_counter()
    primary_error: Exception | None = None

    for model_name, fallback_used in (
        (primary_model, False),
        (fallback_model, True),
    ):
        if model_name is None:
            continue
        try:
            writer_model = build_chat_model(
                model_name,
                configurable.final_report_max_tokens,
                get_api_key_for_model(model_name, config),
                tags=["langsmith:nostream"],
            )
            invoke = writer_model.ainvoke([HumanMessage(content=prompt)])
            if configurable.final_report_timeout_seconds > 0:
                message = await asyncio.wait_for(
                    invoke,
                    timeout=float(configurable.final_report_timeout_seconds),
                )
            else:
                message = await invoke
            usage = extract_model_usage(message)
            return message, {
                "writer_model": model_name,
                "input_tokens": usage["input_tokens"],
                "output_tokens": usage["output_tokens"],
                "latency": round(time.perf_counter() - started_at, 3),
                "fallback_used": fallback_used,
                "error": str(primary_error) if primary_error else None,
                "max_tokens": configurable.final_report_max_tokens,
                "context_budget": configurable.final_report_context_budget,
                "timeout_seconds": configurable.final_report_timeout_seconds,
            }
        except TimeoutError as exc:
            timeout_error = TimeoutError(
                f"final writer timed out after "
                f"{configurable.final_report_timeout_seconds}s for {model_name}"
            )
            if not fallback_used and fallback_model:
                primary_error = timeout_error
                continue
            raise timeout_error from exc
        except Exception as exc:
            if not fallback_used and fallback_model:
                primary_error = exc
                continue
            raise

    raise RuntimeError("No final writer model configured.")


def _build_insight_revision_prompt(
    *,
    draft_report: str,
    preflight_payload: dict[str, object],
    writer_argument_input: dict[str, object] | None,
    findings_for_prompt: str,
) -> str:
    """Build a conservative analysis-only revision prompt."""

    instructions = preflight_payload.get("concrete_revision_instructions") or []
    return "\n".join(
        [
            "Revise the draft report to address the Insight preflight feedback.",
            "",
            "Hard constraints:",
            "- Return the full revised report, not a patch or commentary.",
            "- Do not add new facts, citations, sources, papers, metrics, dates, or claims that are not supported by the draft or findings.",
            "- Preserve existing citation style and source constraints.",
            "- Only strengthen analytical structure: mechanism, problem solved, baseline comparison, key difference, trade-off/limitation, and judgment.",
            "- If evidence is insufficient, state the limitation explicitly instead of making a firm claim.",
            "",
            "Preflight missing dimensions:",
            json.dumps(
                preflight_payload.get("missing_dimensions", []),
                ensure_ascii=False,
                indent=2,
            ),
            "",
            "Concrete revision instructions:",
            json.dumps(instructions, ensure_ascii=False, indent=2),
            "",
            "Writer argument input:",
            json.dumps(writer_argument_input or {}, ensure_ascii=False, indent=2),
            "",
            "Original findings context:",
            findings_for_prompt,
            "",
            "Draft report to revise:",
            draft_report,
        ]
    )


def _write_writer_revision_trace(
    *,
    trace_dir: Path,
    payload: dict[str, object],
) -> None:
    (trace_dir / "writer_revision_trace.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


RED_BLUE_TRACE_ARTIFACTS = [
    "claims.json",
    "claim_evidence_bindings.json",
    "rule_flags.json",
    "red_verdicts.json",
    "revision_actions.json",
    "red_blue_audit.json",
    "active_search_trace.json",
    "iterative_retrieval_trace.json",
]


def _copy_red_blue_trace_artifacts(
    *,
    red_blue_artifact_dir: str | None,
    trace_dir: Path,
) -> dict[str, str]:
    """Mirror verifier artifacts into the main trace dir for verified RAG checks."""

    if not red_blue_artifact_dir:
        return {}
    source_dir = Path(red_blue_artifact_dir)
    copied: dict[str, str] = {}
    for filename in RED_BLUE_TRACE_ARTIFACTS:
        source = source_dir / filename
        if not source.exists():
            continue
        destination = trace_dir / filename
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, destination)
        copied[filename] = str(destination)
    return copied


_CLAIM_SUPPORT_STATUS_RANK = {
    "supported": 4,
    "partially_supported": 3,
    "weakly_supported": 3,
    "needs_more_context": 2,
    "unsupported": 1,
    "refuted": 0,
    "contradicted": 0,
}

_ALIGNMENT_V2_NONE_STATUSES = {"missing", "not_required"}
_POSITIVE_SUPPORT_LABELS = {"supported", "partially_supported", "weakly_supported"}
_NORMALIZED_COVERAGE_PRIORITIES = {"high", "medium", "low"}

_COVERAGE_MATCH_STOPWORDS = {
    "the",
    "and",
    "for",
    "that",
    "with",
    "from",
    "this",
    "they",
    "them",
    "into",
    "their",
    "like",
    "such",
    "than",
    "then",
    "have",
    "has",
    "had",
    "how",
    "what",
    "when",
    "where",
    "which",
    "while",
    "will",
    "would",
    "could",
    "should",
    "about",
    "using",
    "through",
    "between",
    "across",
    "other",
    "these",
    "those",
    "your",
    "being",
    "been",
    "ensure",
    "identify",
    "highlight",
    "analysis",
    "current",
    "sources",
    "source",
}


def _refresh_coverage_evidence_pack_claim_support(
    *,
    coverage_evidence_pack: list[dict[str, Any]] | None,
    final_report_coverage_map: dict[str, Any] | None = None,
    store: EvidenceStore,
    run_id: str,
) -> list[dict[str, Any]] | None:
    """Enrich coverage packs with verifier-backed claim support where available."""

    if not coverage_evidence_pack:
        return coverage_evidence_pack
    try:
        claims = {claim.claim_id: claim for claim in store.get_claims(run_id)}
        supports = store.get_claim_supports_for_run(run_id)
    except Exception:
        return coverage_evidence_pack
    if not claims or not supports:
        return coverage_evidence_pack

    support_by_chunk: dict[str, list[dict[str, Any]]] = {}
    support_by_document: dict[str, list[dict[str, Any]]] = {}
    support_by_explicit_coverage: dict[str, list[dict[str, Any]]] = {}
    section_claim_support: dict[str, list[dict[str, Any]]] = {}
    positive_claim_support_records: list[dict[str, Any]] = []
    for support in supports:
        claim = claims.get(support.claim_id)
        if claim is None:
            continue
        support_record = {
            "claim_id": support.claim_id,
            "claim_text": claim.claim_text,
            "support_label": support.support_label,
            "support_score": support.support_score,
            "binding_method": support.binding_method,
            "chunk_id": support.chunk_id,
            "coverage_ids": list((support.metadata or {}).get("coverage_ids") or []),
            "coverage_match_source": str(
                (support.metadata or {}).get("coverage_match_source") or "none"
            ),
            "coverage_match_confidence": str(
                (support.metadata or {}).get("coverage_match_confidence") or "none"
            ),
        }
        support_by_chunk.setdefault(support.chunk_id, []).append(support_record)
        document_id = (support.metadata or {}).get("document_id")
        if document_id:
            support_by_document.setdefault(str(document_id), []).append(support_record)
        if (
            claim.section_id
            and str(support.support_label)
            in _POSITIVE_SUPPORT_LABELS
        ):
            section_claim_support.setdefault(str(claim.section_id), []).append(
                support_record
            )
        if str(support.support_label) in _POSITIVE_SUPPORT_LABELS:
            positive_claim_support_records.append(support_record)
            for coverage_id in support_record["coverage_ids"]:
                coverage_key = str(coverage_id).strip()
                if coverage_key:
                    support_by_explicit_coverage.setdefault(coverage_key, []).append(
                        support_record
                    )

    coverage_section_support = _coverage_section_claim_support(
        final_report_coverage_map=final_report_coverage_map,
        section_claim_support=section_claim_support,
    )

    refreshed: list[dict[str, Any]] = []
    for pack in coverage_evidence_pack:
        if not isinstance(pack, dict):
            refreshed.append(pack)
            continue
        pack_payload = dict(pack)
        enriched_evidence: list[dict[str, Any]] = []
        for evidence in pack.get("top_evidence") or []:
            if not isinstance(evidence, dict):
                continue
            evidence_payload = dict(evidence)
            classified_support = _claim_support_records_for_coverage_evidence(
                evidence=evidence_payload,
                support_by_chunk=support_by_chunk,
                support_by_document=support_by_document,
                coverage_id=str(pack_payload.get("coverage_id") or ""),
            )
            support_records = classified_support["all_records"]
            if support_records:
                evidence_payload["claim_support"] = support_records
                evidence_payload["support_status"] = _best_claim_support_status(
                    [str(record["support_label"]) for record in support_records]
                )
                supported_claims = _dedupe_preserve_order(
                    [
                        str(record["claim_text"])
                        for record in support_records
                        if str(record["support_label"]) in _POSITIVE_SUPPORT_LABELS
                    ]
                )
                if supported_claims:
                    evidence_payload["supported_claims"] = supported_claims
            trusted_supported_claims = _claim_texts_from_support_records(
                classified_support["trusted_records"]
            )
            if trusted_supported_claims:
                evidence_payload["trusted_supported_claims"] = trusted_supported_claims
            medium_supported_claims = _claim_texts_from_support_records(
                classified_support["medium_records"]
            )
            if medium_supported_claims:
                evidence_payload["medium_supported_claims"] = medium_supported_claims
            diagnostic_related_claims = _claim_texts_from_support_records(
                classified_support["diagnostic_records"]
            )
            if diagnostic_related_claims:
                evidence_payload["diagnostic_related_claims"] = diagnostic_related_claims
            enriched_evidence.append(evidence_payload)

        legacy_claim_supported_evidence = [
            evidence for evidence in enriched_evidence if evidence.get("supported_claims")
        ]
        coverage_id = str(pack_payload.get("coverage_id") or "")
        explicitly_supported_evidence = _coverage_pack_evidence_from_claim_support(
            support_records=support_by_explicit_coverage.get(coverage_id) or [],
            store=store,
            existing_evidence=enriched_evidence,
            coverage_id=coverage_id,
            coverage_description=str(pack_payload.get("coverage_description") or ""),
        )
        if explicitly_supported_evidence:
            legacy_claim_supported_evidence.extend(explicitly_supported_evidence)
            legacy_claim_supported_evidence = _dedupe_coverage_evidence_by_chunk(
                legacy_claim_supported_evidence
            )
        section_supported_claims = coverage_section_support.get(
            coverage_id
        ) or []
        description_supported_claims = _coverage_description_claim_support(
            coverage_description=str(pack_payload.get("coverage_description") or ""),
            claim_support_records=positive_claim_support_records,
        )
        if not legacy_claim_supported_evidence:
            fallback_supported_evidence = _coverage_pack_evidence_from_claim_support(
                support_records=[
                    *section_supported_claims,
                    *description_supported_claims,
                ],
                store=store,
                existing_evidence=enriched_evidence,
                coverage_id=coverage_id,
                coverage_description=str(pack_payload.get("coverage_description") or ""),
            )
            if fallback_supported_evidence:
                legacy_claim_supported_evidence.extend(fallback_supported_evidence)
                legacy_claim_supported_evidence = _dedupe_coverage_evidence_by_chunk(
                    legacy_claim_supported_evidence
                )
        trusted_supported_claims = _dedupe_preserve_order(
            [
                str(claim)
                for evidence in enriched_evidence
                for claim in (evidence.get("trusted_supported_claims") or [])
            ]
        )
        medium_supported_claims = _dedupe_preserve_order(
            [
                str(claim)
                for evidence in enriched_evidence
                for claim in (evidence.get("medium_supported_claims") or [])
            ]
            + _claim_texts_from_support_records(section_supported_claims)
        )
        diagnostic_related_claims = _dedupe_preserve_order(
            [
                str(claim)
                for evidence in enriched_evidence
                for claim in (evidence.get("diagnostic_related_claims") or [])
            ]
            + _claim_texts_from_support_records(description_supported_claims)
        )
        combined_supported_claims = _dedupe_preserve_order(
            [
                *trusted_supported_claims,
                *medium_supported_claims,
                *diagnostic_related_claims,
            ]
        )
        if legacy_claim_supported_evidence:
            pack_payload["top_evidence"] = legacy_claim_supported_evidence
            pack_payload["claim_alignment_status"] = "claim_supported"
            excluded_evidence = [
                evidence
                for evidence in enriched_evidence
                if not evidence.get("supported_claims")
            ]
            if excluded_evidence:
                pack_payload["excluded_unverified_evidence"] = excluded_evidence
        elif combined_supported_claims:
            pack_payload["top_evidence"] = []
            pack_payload["claim_alignment_status"] = "claim_supported"
            pack_payload["excluded_unverified_evidence"] = enriched_evidence
        else:
            pack_payload["top_evidence"] = enriched_evidence
            pack_payload["claim_alignment_status"] = "missing_final_claim"
        if section_supported_claims:
            pack_payload["section_claim_support"] = section_supported_claims
        if description_supported_claims:
            pack_payload["description_claim_support"] = description_supported_claims
        pack_payload["trusted_supported_claims"] = trusted_supported_claims
        pack_payload["medium_supported_claims"] = medium_supported_claims
        pack_payload["diagnostic_related_claims"] = diagnostic_related_claims
        pack_payload["evidence_coverage"] = _coverage_pack_evidence_summary(
            pack_payload["top_evidence"]
        )
        refreshed.append(pack_payload)
    return refreshed


def _build_coverage_claim_alignment_trace(
    coverage_evidence_pack: list[dict[str, Any]] | None,
    *,
    final_report: str | None = None,
    red_blue_audit: dict[str, Any] | None = None,
    claim_verifier_required: bool = False,
) -> dict[str, Any]:
    """Summarize whether final verified claims cover each coverage dimension."""

    packs = coverage_evidence_pack or []
    items: list[dict[str, Any]] = []
    for pack in packs:
        if not isinstance(pack, dict):
            continue
        top_evidence = [
            evidence
            for evidence in (pack.get("top_evidence") or [])
            if isinstance(evidence, dict)
        ]
        supported_claims = _dedupe_preserve_order(
            [
                str(claim)
                for evidence in top_evidence
                for claim in (evidence.get("supported_claims") or [])
            ]
        )
        section_supported_claims = _dedupe_preserve_order(
            [
                str(record.get("claim_text") or "")
                for record in (pack.get("section_claim_support") or [])
                if str(record.get("support_label") or "") in _POSITIVE_SUPPORT_LABELS
            ]
        )
        description_supported_claims = _dedupe_preserve_order(
            [
                str(record.get("claim_text") or "")
                for record in (pack.get("description_claim_support") or [])
                if str(record.get("support_label") or "") in _POSITIVE_SUPPORT_LABELS
            ]
        )
        trusted_supported_claims = _dedupe_preserve_order(
            [str(claim) for claim in (pack.get("trusted_supported_claims") or [])]
        )
        medium_supported_claims = _dedupe_preserve_order(
            [
                *[str(claim) for claim in (pack.get("medium_supported_claims") or [])],
                *section_supported_claims,
            ]
        )
        diagnostic_related_claims = _dedupe_preserve_order(
            [
                *[
                    str(claim)
                    for claim in (pack.get("diagnostic_related_claims") or [])
                ],
                *description_supported_claims,
            ]
        )
        combined_supported_claims = _dedupe_preserve_order(
            [
                *supported_claims,
                *section_supported_claims,
                *description_supported_claims,
                *trusted_supported_claims,
                *medium_supported_claims,
                *diagnostic_related_claims,
            ]
        )
        support_status_counts: dict[str, int] = {}
        for evidence in top_evidence:
            status = str(evidence.get("support_status") or "unreviewed")
            support_status_counts[status] = support_status_counts.get(status, 0) + 1
        coverage_status = str(pack.get("coverage_status") or "unknown").lower()
        coverage_priority_raw = str(pack.get("coverage_priority") or "unknown")
        coverage_priority_normalized, coverage_priority_source = (
            _normalize_coverage_priority(coverage_priority_raw)
        )
        alignment_status = (
            "claim_supported"
            if combined_supported_claims
            else "missing_final_claim"
            if coverage_status in {"covered", "weak"}
            else "not_required"
        )
        alignment_status_v2, alignment_gap_type, alignment_severity = (
            _coverage_alignment_status_v2(
                coverage_status=coverage_status,
                has_trusted_supported_claims=bool(trusted_supported_claims),
                has_medium_supported_claims=bool(medium_supported_claims),
                has_diagnostic_related_claims=bool(diagnostic_related_claims),
            )
        )
        alignment_confidence = _infer_alignment_confidence(
            has_trusted_supported_claims=bool(trusted_supported_claims),
            has_medium_supported_claims=bool(medium_supported_claims),
            has_diagnostic_related_claims=bool(diagnostic_related_claims),
            coverage_status=coverage_status,
        )
        gate_decision, gate_reason = _classify_alignment_gate_decision(
            alignment_status_v2=alignment_status_v2,
            coverage_priority_normalized=coverage_priority_normalized,
        )
        fetch_attribution_status = _infer_fetch_attribution_status(
            coverage_status=coverage_status,
            top_evidence_count=len(top_evidence),
        )
        fetch_attribution_gate_decision = _classify_fetch_attribution_gate_decision(
            coverage_priority_normalized=coverage_priority_normalized,
            fetch_attribution_status=fetch_attribution_status,
            coverage_status=coverage_status,
        )
        items.append(
            {
                "coverage_id": pack.get("coverage_id"),
                "coverage_description": pack.get("coverage_description"),
                "coverage_status": coverage_status,
                "alignment_status": alignment_status,
                "alignment_status_v2": alignment_status_v2,
                "alignment_gap_type": alignment_gap_type,
                "alignment_severity": alignment_severity,
                "alignment_confidence": alignment_confidence,
                "legacy_alignment_status": alignment_status,
                "coverage_priority_raw": coverage_priority_raw,
                "coverage_priority_normalized": coverage_priority_normalized,
                "coverage_priority_source": coverage_priority_source,
                "coverage_priority": coverage_priority_normalized,
                "gate_decision": gate_decision,
                "gate_reason": gate_reason,
                "gate_source": "coverage_alignment_v2",
                "affects_mini_eval_success": False,
                "fetch_attribution_status": fetch_attribution_status,
                "fetch_attribution_gate_decision": fetch_attribution_gate_decision,
                "top_evidence_count": len(top_evidence),
                "claim_supported_evidence_count": len(
                    [
                        evidence
                        for evidence in top_evidence
                        if evidence.get("supported_claims")
                    ]
                ),
                "supported_claim_count": len(combined_supported_claims),
                "supported_claims": combined_supported_claims,
                "trusted_supported_claims": trusted_supported_claims,
                "medium_supported_claims": medium_supported_claims,
                "diagnostic_related_claims": diagnostic_related_claims,
                "section_supported_claim_count": len(section_supported_claims),
                "section_supported_claims": section_supported_claims,
                "description_supported_claim_count": len(description_supported_claims),
                "description_supported_claims": description_supported_claims,
                "support_status_counts": support_status_counts,
            }
        )

    gap_items = [
        item for item in items if item["alignment_status"] == "missing_final_claim"
    ]
    alignment_status_v2_counts: dict[str, int] = {}
    gate_decision_counts: dict[str, int] = {
        "none": 0,
        "diagnostic": 0,
        "quality_warning": 0,
        "quality_fail": 0,
        "benchmark_trust_warning": 0,
        "benchmark_trust_fail": 0,
        "gradable_fail": 0,
        "run_blocker": 0,
    }
    for item in items:
        status = str(item.get("alignment_status_v2") or "unknown_alignment")
        alignment_status_v2_counts[status] = (
            alignment_status_v2_counts.get(status, 0) + 1
        )
        gate_decision = str(item.get("gate_decision") or "none")
        gate_decision_counts[gate_decision] = (
            gate_decision_counts.get(gate_decision, 0) + 1
        )
    weak_coverage_unverified_count = alignment_status_v2_counts.get(
        "weak_coverage_unverified", 0
    )
    covered_unverified_count = alignment_status_v2_counts.get("covered_unverified", 0)
    contradicted_coverage_count = alignment_status_v2_counts.get(
        "contradicted_coverage", 0
    )
    gradable_output_gate = _build_gradable_output_gate(final_report)
    benchmark_trust_gate = _build_benchmark_trust_gate(
        red_blue_audit=red_blue_audit,
        claim_verifier_required=claim_verifier_required,
        items=items,
    )
    quality_acceptance_gate = _build_quality_acceptance_gate(items)
    run_success_gate = _build_run_success_gate(final_report)
    return {
        "schema_version": "coverage_claim_alignment_trace_v1",
        "coverage_count": len(items),
        "claim_supported_coverage_count": len(
            [item for item in items if item["alignment_status"] == "claim_supported"]
        ),
        "coverage_claim_gap_count": len(gap_items),
        "alignment_status_v2_counts": alignment_status_v2_counts,
        "gate_decision_counts": gate_decision_counts,
        "run_blocker_count": gate_decision_counts.get("run_blocker", 0),
        "gradable_fail_count": len(gradable_output_gate["failures"]),
        "benchmark_trust_fail_count": len(benchmark_trust_gate["failures"]),
        "benchmark_trust_warning_count": len(benchmark_trust_gate["warnings"]),
        "quality_fail_count": gate_decision_counts.get("quality_fail", 0),
        "quality_warning_count": gate_decision_counts.get("quality_warning", 0),
        "diagnostic_count": gate_decision_counts.get("diagnostic", 0),
        "quality_coverage_claim_gap_count": (
            weak_coverage_unverified_count
            + covered_unverified_count
            + contradicted_coverage_count
        ),
        "blocking_coverage_claim_gap_count": gate_decision_counts.get("run_blocker", 0),
        "weak_coverage_unverified_count": weak_coverage_unverified_count,
        "covered_unverified_count": covered_unverified_count,
        "contradicted_coverage_count": contradicted_coverage_count,
        "run_success_gate": run_success_gate,
        "gradable_output_gate": gradable_output_gate,
        "benchmark_trust_gate": benchmark_trust_gate,
        "quality_acceptance_gate": quality_acceptance_gate,
        "coverage_claim_gaps": gap_items,
        "items": items,
    }


def _coverage_alignment_status_v2(
    *,
    coverage_status: str,
    has_trusted_supported_claims: bool,
    has_medium_supported_claims: bool,
    has_diagnostic_related_claims: bool,
) -> tuple[str, str | None, str]:
    if coverage_status == "missing":
        return ("not_required", "evidence_missing", "none")
    if coverage_status == "contradicted":
        return ("contradicted_coverage", "contradicted_evidence", "quality_warning")
    if has_trusted_supported_claims:
        return ("fully_aligned", None, "none")
    if has_medium_supported_claims:
        return ("weakly_aligned", None, "warning")
    if has_diagnostic_related_claims:
        return ("diagnostic_related_only", "diagnostic_only_support", "diagnostic")
    if coverage_status == "weak":
        return ("weak_coverage_unverified", "weak_evidence_no_verified_claim", "warning")
    if coverage_status == "covered":
        return ("covered_unverified", "covered_but_no_verified_claim", "quality_gap")
    return ("unknown_alignment", "unknown", "warning")


def _infer_alignment_confidence(
    *,
    has_trusted_supported_claims: bool,
    has_medium_supported_claims: bool,
    has_diagnostic_related_claims: bool,
    coverage_status: str,
) -> str:
    if has_trusted_supported_claims:
        return "high"
    if has_medium_supported_claims:
        return "medium"
    if has_diagnostic_related_claims:
        return "low"
    if coverage_status in _ALIGNMENT_V2_NONE_STATUSES:
        return "none"
    return "unknown"


def _coverage_pack_chunk_id(evidence: dict[str, Any]) -> str | None:
    chunk_id = evidence.get("chunk_id")
    if chunk_id:
        return str(chunk_id)
    citation_anchor = evidence.get("citation_anchor")
    if isinstance(citation_anchor, dict) and citation_anchor.get("chunk_id"):
        return str(citation_anchor["chunk_id"])
    evidence_id = evidence.get("evidence_id")
    return str(evidence_id) if evidence_id else None


def _coverage_pack_candidate_chunk_ids(evidence: dict[str, Any]) -> list[str]:
    candidate_ids: list[str] = []
    for candidate in [
        evidence.get("chunk_id"),
        evidence.get("citation_chunk_id"),
        evidence.get("parent_chunk_id"),
        (evidence.get("citation_anchor") or {}).get("chunk_id"),
        (evidence.get("citation_anchor") or {}).get("parent_chunk_id"),
    ]:
        if candidate:
            value = str(candidate).strip()
            if value and value not in candidate_ids:
                candidate_ids.append(value)
    return candidate_ids


def _claim_support_records_for_coverage_evidence(
    *,
    evidence: dict[str, Any],
    support_by_chunk: dict[str, list[dict[str, Any]]],
    support_by_document: dict[str, list[dict[str, Any]]],
    coverage_id: str,
) -> dict[str, list[dict[str, Any]]]:
    trusted_records: list[dict[str, Any]] = []
    medium_records: list[dict[str, Any]] = []
    diagnostic_records: list[dict[str, Any]] = []
    for candidate_chunk_id in _coverage_pack_exact_chunk_ids(evidence):
        trusted_records.extend(support_by_chunk.get(candidate_chunk_id, []))
    for candidate_chunk_id in _coverage_pack_lineage_chunk_ids(evidence):
        medium_records.extend(support_by_chunk.get(candidate_chunk_id, []))
    if not trusted_records and not medium_records:
        document_id = (evidence.get("citation_anchor") or {}).get("document_id")
        if document_id:
            diagnostic_records = list(support_by_document.get(str(document_id), []))
    # Explicit coverage-id matches are always trusted for this coverage item.
    for record in [*medium_records, *diagnostic_records]:
        record_coverage_ids = [str(value) for value in (record.get("coverage_ids") or [])]
        if coverage_id and coverage_id in record_coverage_ids and record not in trusted_records:
            trusted_records.append(record)
    all_records = _dedupe_claim_support_records(
        [*trusted_records, *medium_records, *diagnostic_records]
    )
    return {
        "all_records": all_records,
        "trusted_records": _dedupe_claim_support_records(trusted_records),
        "medium_records": _dedupe_claim_support_records(
            [record for record in medium_records if record not in trusted_records]
        ),
        "diagnostic_records": _dedupe_claim_support_records(
            [
                record
                for record in diagnostic_records
                if record not in trusted_records and record not in medium_records
            ]
        ),
    }


def _coverage_pack_exact_chunk_ids(evidence: dict[str, Any]) -> list[str]:
    candidate_ids: list[str] = []
    for candidate in [
        evidence.get("chunk_id"),
        evidence.get("citation_chunk_id"),
        (evidence.get("citation_anchor") or {}).get("chunk_id"),
    ]:
        if candidate:
            value = str(candidate).strip()
            if value and value not in candidate_ids:
                candidate_ids.append(value)
    return candidate_ids


def _coverage_pack_lineage_chunk_ids(evidence: dict[str, Any]) -> list[str]:
    candidate_ids: list[str] = []
    for candidate in [
        evidence.get("parent_chunk_id"),
        (evidence.get("citation_anchor") or {}).get("parent_chunk_id"),
    ]:
        if candidate:
            value = str(candidate).strip()
            if value and value not in candidate_ids:
                candidate_ids.append(value)
    return candidate_ids


def _coverage_section_claim_support(
    *,
    final_report_coverage_map: dict[str, Any] | None,
    section_claim_support: dict[str, list[dict[str, Any]]],
) -> dict[str, list[dict[str, Any]]]:
    if not final_report_coverage_map or not section_claim_support:
        return {}
    coverage_support: dict[str, list[dict[str, Any]]] = {}
    for section in final_report_coverage_map.get("sections", []):
        if not isinstance(section, dict):
            continue
        section_title = str(section.get("section_title") or "").strip()
        if not section_title:
            continue
        support_records = section_claim_support.get(section_title) or []
        if not support_records:
            continue
        for coverage_id in section.get("coverage_ids") or []:
            key = str(coverage_id).strip()
            if not key:
                continue
            coverage_support.setdefault(key, []).extend(support_records)
    return {
        coverage_id: _dedupe_claim_support_records(records)
        for coverage_id, records in coverage_support.items()
    }


def _coverage_description_claim_support(
    *,
    coverage_description: str,
    claim_support_records: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    description_terms = _coverage_match_terms(coverage_description)
    description_named_terms = _coverage_named_terms(coverage_description)
    if not description_terms:
        return []
    matched: list[dict[str, Any]] = []
    for record in claim_support_records:
        claim_terms = _coverage_match_terms(str(record.get("claim_text") or ""))
        overlap = description_terms & claim_terms
        named_overlap = description_named_terms & _coverage_named_terms(
            str(record.get("claim_text") or "")
        )
        if description_named_terms:
            if named_overlap and overlap:
                matched.append(record)
        elif len(overlap) >= 2:
            matched.append(record)
    return _dedupe_claim_support_records(matched)


def _claim_texts_from_support_records(records: list[dict[str, Any]]) -> list[str]:
    return _dedupe_preserve_order(
        [
            str(record.get("claim_text") or "")
            for record in records
            if str(record.get("support_label") or "") in _POSITIVE_SUPPORT_LABELS
        ]
    )


def _coverage_match_terms(text: str) -> set[str]:
    terms = {
        token.lower()
        for token in re.findall(r"[A-Za-z0-9]+|[\u4e00-\u9fff]+", text or "")
        if len(token) >= 3 and token.lower() not in _COVERAGE_MATCH_STOPWORDS
    }
    return terms


def _coverage_named_terms(text: str) -> set[str]:
    named_terms: set[str] = set()
    normalized = text or ""
    upper_tokens = re.findall(r"\b[A-Z]{2,}\b", normalized)
    named_terms.update(token.lower() for token in upper_tokens)
    lowered = normalized.lower()
    for token in ("google", "anthropic", "a2a", "mcp"):
        if token in lowered:
            named_terms.add(token)
    return named_terms


def _normalize_coverage_priority(priority: str | None) -> tuple[str, str]:
    raw = str(priority or "").strip().lower()
    if raw in _NORMALIZED_COVERAGE_PRIORITIES:
        return raw, "coverage_plan"
    return "unknown", "default_unknown"


def _classify_alignment_gate_decision(
    *,
    alignment_status_v2: str,
    coverage_priority_normalized: str,
) -> tuple[str, str]:
    priority = coverage_priority_normalized
    if alignment_status_v2 in {"fully_aligned", "not_required"}:
        return "none", ""
    if alignment_status_v2 == "contradicted_coverage":
        return "quality_warning", "contradicted coverage requires quality review"
    if alignment_status_v2 == "covered_unverified":
        if priority == "high":
            return "quality_fail", "high-priority covered coverage has no trusted or medium support"
        if priority == "medium":
            return "quality_warning", "covered coverage has no trusted or medium support"
        return "diagnostic", "covered coverage is only weakly attributable"
    if alignment_status_v2 == "weak_coverage_unverified":
        if priority in {"high", "medium"}:
            return "quality_warning", "weak coverage has no trusted or medium support"
        return "diagnostic", "weak coverage is only diagnostic"
    if alignment_status_v2 == "weakly_aligned":
        if priority == "high":
            return "quality_warning", "high-priority coverage is only medium-aligned"
        return "diagnostic", "coverage is medium-aligned but not strongly trusted"
    if alignment_status_v2 == "diagnostic_related_only":
        return "diagnostic", "coverage is supported only by diagnostic-level matches"
    return "diagnostic", "alignment state is unknown and requires manual inspection"


def _infer_fetch_attribution_status(
    *,
    coverage_status: str,
    top_evidence_count: int,
) -> str:
    if coverage_status in {"missing", "not_required"}:
        return "not_required"
    if top_evidence_count > 0:
        return "complete"
    if coverage_status in {"covered", "weak", "contradicted"}:
        return "missing"
    return "unknown"


def _classify_fetch_attribution_gate_decision(
    *,
    coverage_priority_normalized: str,
    fetch_attribution_status: str,
    coverage_status: str,
) -> str:
    if fetch_attribution_status in {"complete", "not_required"}:
        return "none"
    if fetch_attribution_status == "unknown":
        return "diagnostic"
    if coverage_priority_normalized == "high":
        return "quality_warning"
    if coverage_status == "contradicted" and coverage_priority_normalized == "unknown":
        return "quality_warning"
    return "diagnostic"


def _build_run_success_gate(final_report: str | None) -> dict[str, Any]:
    failures: list[str] = []
    report = str(final_report or "")
    if not report.strip():
        failures.append("final_report_missing_or_empty")
    elif report.startswith("Error generating final report"):
        failures.append("final_report_generation_error")
    return {
        "status": "failed" if failures else "passed",
        "failures": failures,
        "warnings": [],
    }


def _build_gradable_output_gate(final_report: str | None) -> dict[str, Any]:
    failures: list[str] = []
    report = str(final_report or "")
    if not report.strip():
        failures.append("final_report_missing_or_empty")
    elif report.startswith("Error generating final report"):
        failures.append("final_report_generation_error")
    elif len(report.strip()) < 80:
        failures.append("final_report_too_short_to_grade")
    return {
        "status": "failed" if failures else "passed",
        "failures": failures,
        "warnings": [],
    }


def _build_benchmark_trust_gate(
    *,
    red_blue_audit: dict[str, Any] | None,
    claim_verifier_required: bool,
    items: list[dict[str, Any]],
) -> dict[str, Any]:
    failures: list[str] = []
    warnings: list[str] = []
    if claim_verifier_required:
        if not red_blue_audit:
            failures.append("claim_verifier_audit_missing")
        elif str(red_blue_audit.get("status") or "").lower() == "failed":
            failures.append("claim_verifier_audit_failed")
    for item in items:
        decision = str(item.get("gate_decision") or "")
        reason = str(item.get("gate_reason") or "")
        if decision == "benchmark_trust_warning" and reason:
            warnings.append(reason)
    if failures:
        status = "failed"
    elif warnings:
        status = "warning"
    else:
        status = "passed"
    return {
        "status": status,
        "failures": failures,
        "warnings": warnings,
    }


def _build_quality_acceptance_gate(items: list[dict[str, Any]]) -> dict[str, Any]:
    failures: list[str] = []
    warnings: list[str] = []
    diagnostics: list[str] = []
    for item in items:
        decision = str(item.get("gate_decision") or "")
        reason = str(item.get("gate_reason") or "")
        if decision == "quality_fail" and reason:
            failures.append(reason)
        elif decision == "quality_warning" and reason:
            warnings.append(reason)
        elif decision == "diagnostic" and reason:
            diagnostics.append(reason)
    if failures:
        status = "failed"
    elif warnings or diagnostics:
        status = "warning"
    else:
        status = "passed"
    return {
        "status": status,
        "failures": failures,
        "warnings": warnings,
        "diagnostics": diagnostics,
    }


def _dedupe_claim_support_records(
    records: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    deduped: list[dict[str, Any]] = []
    seen: set[tuple[str, str, str]] = set()
    for record in records:
        key = (
            str(record.get("claim_id") or ""),
            str(record.get("support_label") or ""),
            str(record.get("binding_method") or ""),
        )
        if key in seen:
            continue
        seen.add(key)
        deduped.append(record)
    return deduped


def _best_claim_support_status(labels: list[str]) -> str:
    if not labels:
        return "unreviewed"
    return max(
        (label.strip().lower() for label in labels),
        key=lambda label: _CLAIM_SUPPORT_STATUS_RANK.get(label, -1),
    )


def _dedupe_preserve_order(values: list[str]) -> list[str]:
    seen: set[str] = set()
    deduped: list[str] = []
    for value in values:
        normalized = " ".join(str(value).split())
        if not normalized or normalized in seen:
            continue
        seen.add(normalized)
        deduped.append(normalized)
    return deduped


def _coverage_pack_evidence_summary(
    top_evidence: list[dict[str, Any]],
) -> dict[str, Any]:
    support_counts: dict[str, int] = {}
    supported_claims: list[str] = []
    unique_sources: set[str] = set()
    traceable_count = 0
    citation_safe_count = 0
    strong_evidence_count = 0
    for evidence in top_evidence:
        status = str(evidence.get("support_status") or "unreviewed")
        support_counts[status] = support_counts.get(status, 0) + 1
        supported_claims.extend(
            str(claim) for claim in (evidence.get("supported_claims") or [])
        )
        source_key = evidence.get("source_url") or evidence.get("title")
        if source_key:
            unique_sources.add(str(source_key))
        if _coverage_pack_chunk_id(evidence):
            traceable_count += 1
        if evidence.get("citation_safe") is True:
            citation_safe_count += 1
        if (
            str(evidence.get("evidence_quality") or "").lower() == "high"
            and status in {"supported", "partially_supported", "unverified"}
            and evidence.get("citation_safe") is not False
        ):
            strong_evidence_count += 1
    deduped_claims = _dedupe_preserve_order(supported_claims)
    return {
        "evidence_count": len(top_evidence),
        "strong_evidence_count": strong_evidence_count,
        "traceable_evidence_count": traceable_count,
        "citation_safe_count": citation_safe_count,
        "unique_source_count": len(unique_sources),
        "support_status_counts": support_counts,
        "supported_claims": deduped_claims,
        "has_claim_support": bool(deduped_claims),
    }


def _coverage_pack_evidence_from_claim_support(
    *,
    support_records: list[dict[str, Any]],
    store: EvidenceStore,
    existing_evidence: list[dict[str, Any]],
    coverage_id: str,
    coverage_description: str,
    limit: int = 5,
) -> list[dict[str, Any]]:
    """Build traceable coverage-pack evidence from verified chunk support records."""

    existing_chunk_ids = {
        chunk_id
        for evidence in existing_evidence
        for chunk_id in _coverage_pack_candidate_chunk_ids(evidence)
    }
    by_chunk: dict[str, list[dict[str, Any]]] = {}
    for record in support_records:
        if str(record.get("support_label") or "") not in _POSITIVE_SUPPORT_LABELS:
            continue
        chunk_id = str(record.get("chunk_id") or "").strip()
        if not chunk_id or chunk_id in existing_chunk_ids:
            continue
        by_chunk.setdefault(chunk_id, []).append(record)

    generated: list[dict[str, Any]] = []
    for chunk_id, records in by_chunk.items():
        if len(generated) >= limit:
            break
        chunk = store.get_chunk(chunk_id)
        if chunk is None:
            continue
        document = store.get_document(chunk.document_id)
        supported_claims = _claim_texts_from_support_records(records)
        if not supported_claims:
            continue
        title = (
            getattr(document, "title", None)
            or chunk.section_title
            or f"Verified evidence for {coverage_id}"
        )
        source_url = (
            getattr(document, "canonical_url", None)
            or getattr(document, "original_url", None)
            or None
        )
        source_family = (
            getattr(document, "source_family", None)
            or chunk.metadata.get("source_family")
            or "unknown"
        )
        citation_safe = (
            bool(getattr(document, "citation_safe", False))
            or chunk.metadata.get("citation_safe") is True
        )
        source_quality_tier = (
            getattr(document, "source_quality_tier", None)
            or chunk.metadata.get("source_quality_tier")
            or "verified"
        )
        parent_chunk_id = chunk.metadata.get("parent_chunk_id")
        citation_anchor = {
            "chunk_id": chunk.chunk_id,
            "document_id": chunk.document_id,
            "title": title,
            "url": source_url,
        }
        if parent_chunk_id:
            citation_anchor["parent_chunk_id"] = parent_chunk_id
        if chunk.section_title:
            citation_anchor["section"] = chunk.section_title
        if chunk.page_num is not None:
            citation_anchor["page"] = chunk.page_num
        generated.append(
            {
                "evidence_id": f"CHUNK:{chunk.chunk_id}",
                "title": str(title),
                "source_url": source_url,
                "source_family": str(source_family),
                "evidence_quality": "high",
                "excerpt": str(chunk.text or "")[:700],
                "why_relevant": (
                    f"Verifier-backed chunk evidence linked to {coverage_id}."
                ),
                "supports": coverage_description,
                "chunk_id": chunk.chunk_id,
                "parent_chunk_id": str(parent_chunk_id) if parent_chunk_id else None,
                "parent_context": chunk.metadata.get("parent_context"),
                "citation_anchor": citation_anchor,
                "citation_safe": citation_safe,
                "source_quality_tier": str(source_quality_tier),
                "support_status": _best_claim_support_status(
                    [str(record["support_label"]) for record in records]
                ),
                "supported_claims": supported_claims,
                "claim_support": _dedupe_claim_support_records(records),
                "trusted_supported_claims": supported_claims,
                "citation_chunk_id": chunk.chunk_id,
                "citation_resolution": "verifier_claim_support",
            }
        )
    return generated


def _dedupe_coverage_evidence_by_chunk(
    evidence_items: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    deduped: list[dict[str, Any]] = []
    seen: set[str] = set()
    for evidence in evidence_items:
        chunk_id = _coverage_pack_chunk_id(evidence)
        evidence_id = str(evidence.get("evidence_id") or "")
        key = chunk_id or evidence_id
        if key and key in seen:
            continue
        if key:
            seen.add(key)
        deduped.append(evidence)
    return deduped


async def final_report_generation(state: AgentState, config: RunnableConfig):
    """Generate the final comprehensive research report with retry logic for token limits.
    
    This function takes all collected research findings and synthesizes them into a 
    well-structured, comprehensive final report using the configured report generation model.
    
    Args:
        state: Agent state containing research findings and context
        config: Runtime configuration with model settings and API keys
        
    Returns:
        Dictionary containing the final report and cleared state
    """
    # Step 1: Extract research findings and prepare state cleanup
    notes = state.get("notes", [])
    cleared_state = {"notes": {"type": "override", "value": []}}
    findings = "\n".join(notes)
    retrieval_context_payload = _final_report_retrieval_context_payload(state)
    findings = _augment_findings_with_retrieval_context(
        findings=findings,
        retrieval_context=retrieval_context_payload,
    )
    final_report_used_dag_context = "[DAG_AGGREGATED_CONTEXT_BEGIN]" in findings
    if final_report_used_dag_context:
        final_report_input_source = "dag"
    elif notes:
        final_report_input_source = "baseline"
    else:
        final_report_input_source = "unknown"
    trace_payload = {
        "final_report_input_notes": list(notes),
        "final_report_input_findings": findings,
        "final_report_used_dag_context": final_report_used_dag_context,
        "final_report_input_source": final_report_input_source,
        "synthesis_trace": state.get("synthesis_trace"),
        "synthesis_findings": state.get("synthesis_findings"),
        "final_report_coverage_map": state.get("final_report_coverage_map"),
        "coverage_evidence_pack": state.get("coverage_evidence_pack"),
        "insight_plan": state.get("insight_plan"),
        "insight_cards": state.get("insight_cards"),
        "insight_card_check_trace": state.get("insight_card_check_trace"),
        "writer_argument_input": state.get("writer_argument_input"),
        "retrieval_context": retrieval_context_payload,
        "writer_trace": state.get("writer_trace"),
        "provider_health_trace": state.get("provider_health_trace"),
        "provider_error_trace": state.get("provider_error_trace"),
        "fallback_trace": state.get("fallback_trace"),
        "budget_trace": state.get("budget_trace"),
        "evidence_canonicalization_trace": state.get(
            "evidence_canonicalization_trace"
        ),
        "contradiction_memory_trace": state.get("contradiction_memory_trace"),
        "run_manifest": state.get("run_manifest"),
    }
    if state.get("dag_enabled"):
        assert state.get("dag_plan"), "DAG enabled but dag_plan missing before final_report_generation"
        assert state.get("dag_task_outputs"), "DAG enabled but dag_task_outputs missing before final_report_generation"
        assert state.get("dag_execution_summary"), "DAG enabled but dag_execution_summary missing before final_report_generation"
        assert state.get("dag_final_context"), "DAG enabled but dag_final_context missing before final_report_generation"
        assert len(notes) > 0, "DAG enabled but notes is empty before final_report_generation"
        assert final_report_used_dag_context, "final_report_generation did not receive DAG aggregated context"
    
    # Step 2: Configure the final report generation model
    configurable = Configuration.from_runnable_config(config)
    trace_dir = Path(configurable.dag_trace_dir)
    trace_dir.mkdir(parents=True, exist_ok=True)
    trace_lines = [
        "# Final Report Input Findings",
        "",
        f"Input source: {final_report_input_source}",
        f"Used DAG context: {str(final_report_used_dag_context).lower()}",
        "",
        "---",
        "",
        findings,
    ]
    (trace_dir / "final_report_input_findings.md").write_text(
        "\n".join(trace_lines),
        encoding="utf-8",
    )
    if state.get("final_report_coverage_map"):
        write_final_report_coverage_map(
            state["final_report_coverage_map"],
            str(trace_dir / "final_report_coverage_map.json"),
        )
    if state.get("coverage_evidence_pack"):
        (trace_dir / "coverage_evidence_pack.json").write_text(
            json.dumps(
                state["coverage_evidence_pack"],
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
    if state.get("writer_trace"):
        write_writer_trace(
            state["writer_trace"],
            str(trace_dir / "writer_trace.json"),
        )
    config_dict = config.get("configurable", {}) if config else {}
    dag_plan = state.get("dag_plan") or {}
    dag_summary = state.get("dag_execution_summary") or {}
    run_id = str(
        config_dict.get("thread_id")
        or config_dict.get("run_id")
        or dag_plan.get("plan_id")
        or ("unknown_dag_run" if dag_plan else "baseline_non_dag")
    )
    if configurable.enable_fulltext_ingestion and configurable.enable_chunk_level_evidence:
        materialization_summary = EvidenceStore(
            configurable.evidence_store_path
        ).materialize_writer_selected_evidence_chunks(run_id)
        if materialization_summary.get("chunks_created") or materialization_summary.get(
            "chunk_scores_created"
        ):
            (trace_dir / "writer_selected_chunk_materialization.json").write_text(
                json.dumps(materialization_summary, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            trace_payload["writer_selected_chunk_materialization"] = (
                materialization_summary
            )
    if configurable.enable_run_manifest:
        run_manifest_payload = build_run_manifest(
            run_id=run_id,
            trace_dir=trace_dir,
            configurable=configurable,
            pipeline_version="agentx_v2_dag" if dag_plan else "baseline_non_dag",
            extra={
                "plan_id": dag_plan.get("plan_id"),
                "coverage_plan_id": dag_summary.get("coverage_plan_id"),
                "total_tasks": dag_summary.get("total_tasks", 0),
                "high_priority_gaps": (
                    (state.get("coverage_trace") or {}).get("high_priority_gaps", [])
                ),
                "red_blue_artifact_dir": state.get("red_blue_artifact_dir"),
            },
        )
        write_run_manifest(
            run_manifest_payload,
            str(trace_dir / "run_manifest.json"),
        )
        trace_payload["run_manifest"] = run_manifest_payload
    
    # Step 3: Attempt report generation with token limit retry logic
    max_retries = 3
    current_retry = 0
    findings_token_limit = None
    writer_trace_payload: dict[str, Any] = dict(state.get("writer_trace") or {})
    
    while current_retry <= max_retries:
        try:
            claim_bound_context = ""
            claim_support_set_payload: dict[str, Any] | None = None
            if configurable.enable_claim_evidence_outline:
                claim_outline = build_claim_evidence_outline(
                    coverage_map=state.get("final_report_coverage_map"),
                    evidence_rows=state.get("evidence_rows"),
                    run_id=run_id,
                )
                claim_outline_payload = claim_outline.to_dict()
                (trace_dir / "claim_evidence_outline.json").write_text(
                    json.dumps(claim_outline_payload, ensure_ascii=False, indent=2),
                    encoding="utf-8",
                )
                trace_payload["claim_evidence_outline"] = claim_outline_payload
                trace_payload["claim_bound_writer_contract"] = (
                    claim_outline.writer_contract_summary()
                )
                claim_bound_context = render_claim_bound_writer_context(claim_outline)
                claim_support_sets = build_claim_support_sets(
                    coverage_map=state.get("final_report_coverage_map"),
                    evidence_rows=state.get("evidence_rows"),
                    claim_outline=claim_outline,
                    run_id=run_id,
                )
                claim_support_set_payload = claim_support_sets.to_dict()
                write_claim_support_sets(
                    claim_support_sets,
                    trace_dir / "claim_support_sets.json",
                )
                trace_payload["claim_support_sets"] = claim_support_set_payload
                support_set_context = render_claim_support_set_writer_context(
                    claim_support_sets
                )
                if support_set_context:
                    claim_bound_context = "\n\n".join(
                        part for part in [claim_bound_context, support_set_context] if part
                    )
                    writer_trace_payload["claim_support_set_summary"] = (
                        claim_support_set_payload.get("summary")
                    )
            findings_for_prompt = findings
            if configurable.final_report_context_budget > 0:
                findings_budget = max(
                    0,
                    configurable.final_report_context_budget - len(claim_bound_context),
                )
                findings_for_prompt = findings[:findings_budget]
            if claim_bound_context:
                findings_for_prompt = "\n\n".join(
                    [
                        findings_for_prompt,
                        claim_bound_context,
                    ]
                )
            # Create comprehensive prompt with all research context
            final_report_prompt = final_report_generation_prompt.format(
                research_brief=state.get("research_brief", ""),
                messages=get_buffer_string(state.get("messages", [])),
                findings=findings_for_prompt,
                date=get_today_str()
            )
            writer_trace_payload = {
                **writer_trace_payload,
                "status": "started",
                "input_chars": len(final_report_prompt),
                "findings_input_chars": len(findings_for_prompt),
                "claim_bound_context_chars": len(claim_bound_context),
                "retrieval_context_present": bool(retrieval_context_payload),
                "retrieval_context_chars": len(
                    str((retrieval_context_payload or {}).get("prompt_context") or "")
                ),
                "context_budget": configurable.final_report_context_budget,
                "timeout_seconds": configurable.final_report_timeout_seconds,
                "writer_model": _resolve_final_writer_models(configurable)[0],
            }
            write_writer_trace(
                writer_trace_payload,
                str(trace_dir / "writer_trace.json"),
            )
            trace_payload["writer_trace"] = writer_trace_payload

            # Generate the final report
            final_report, writer_runtime_trace = await _invoke_final_writer_with_fallback(
                prompt=final_report_prompt,
                configurable=configurable,
                config=config,
            )
            writer_trace_payload = {
                **writer_trace_payload,
                **writer_runtime_trace,
                "status": "completed",
            }
            write_writer_trace(
                writer_trace_payload,
                str(trace_dir / "writer_trace.json"),
            )
            trace_payload["writer_trace"] = writer_trace_payload
            model_usage_trace = build_model_usage_trace(
                model_name=str(writer_runtime_trace["writer_model"]),
                call_type="final_report_generation",
                message=final_report,
                max_tokens=configurable.final_report_max_tokens,
            )
            write_model_usage_trace(
                model_usage_trace,
                trace_dir / "model_usage_trace.json",
            )
            trace_payload["model_usage_trace"] = model_usage_trace

            verifier_payload: dict[str, object] = {}
            final_report_content = str(final_report.content)
            internal_final_report_content = final_report_content
            if (
                configurable.enable_insight_layer
                and configurable.enable_insight_preflight
            ):
                config_dict = config.get("configurable", {}) if config else {}
                dag_plan = state.get("dag_plan") or {}
                preflight_result = assess_insight_preflight(
                    run_id=str(
                        config_dict.get("thread_id")
                        or config_dict.get("run_id")
                        or dag_plan.get("plan_id")
                        or "baseline_non_dag"
                    ),
                    draft_report=final_report_content,
                    writer_argument_input=state.get("writer_argument_input"),
                )
                preflight_payload = preflight_result.to_dict()
                write_insight_preflight(
                    preflight_result,
                    trace_dir / "race_insight_preflight.json",
                )
                trace_payload["race_insight_preflight"] = preflight_payload
                writer_trace_payload = {
                    **writer_trace_payload,
                    "insight_preflight_quality": preflight_payload.get(
                        "estimated_insight_quality"
                    ),
                    "insight_preflight_should_revise": preflight_payload.get(
                        "should_revise"
                    ),
                }
                write_writer_trace(
                    writer_trace_payload,
                    str(trace_dir / "writer_trace.json"),
                )
                trace_payload["writer_trace"] = writer_trace_payload
                if (
                    configurable.enable_insight_one_shot_revision
                    and configurable.max_preflight_revision_rounds > 0
                    and preflight_payload.get("should_revise")
                ):
                    revision_prompt = _build_insight_revision_prompt(
                        draft_report=final_report_content,
                        preflight_payload=preflight_payload,
                        writer_argument_input=state.get("writer_argument_input"),
                        findings_for_prompt=findings_for_prompt,
                    )
                    revised_report, revision_runtime_trace = await _invoke_final_writer_with_fallback(
                        prompt=revision_prompt,
                        configurable=configurable,
                        config=config,
                    )
                    revised_content = str(revised_report.content)
                    revision_trace = {
                        "schema_version": "writer_revision_trace_v1",
                        "revision_rounds": 1,
                        "triggered_by": "race_insight_preflight",
                        "preflight_quality": preflight_payload.get(
                            "estimated_insight_quality"
                        ),
                        "missing_dimensions": preflight_payload.get(
                            "missing_dimensions",
                            [],
                        ),
                        "writer_model": revision_runtime_trace.get("writer_model"),
                        "fallback_used": revision_runtime_trace.get("fallback_used"),
                        "input_tokens": revision_runtime_trace.get("input_tokens"),
                        "output_tokens": revision_runtime_trace.get("output_tokens"),
                        "latency": revision_runtime_trace.get("latency"),
                        "before_chars": len(final_report_content),
                        "after_chars": len(revised_content),
                    }
                    _write_writer_revision_trace(
                        trace_dir=trace_dir,
                        payload=revision_trace,
                    )
                    trace_payload["writer_revision_trace"] = revision_trace
                    final_report_content = revised_content
                    writer_trace_payload = {
                        **writer_trace_payload,
                        "insight_revision_used": True,
                        "insight_revision_rounds": 1,
                        "insight_revision_model": revision_runtime_trace.get(
                            "writer_model"
                        ),
                    }
                    write_writer_trace(
                        writer_trace_payload,
                        str(trace_dir / "writer_trace.json"),
                    )
                    trace_payload["writer_trace"] = writer_trace_payload
                    revision_usage_trace = build_model_usage_trace(
                        model_name=str(revision_runtime_trace["writer_model"]),
                        call_type="insight_writer_revision",
                        message=revised_report,
                        max_tokens=configurable.final_report_max_tokens,
                    )
                    model_usage_trace["calls"].extend(revision_usage_trace["calls"])
                    for key in ("input_tokens", "output_tokens", "total_tokens"):
                        initial_value = model_usage_trace["totals"].get(key)
                        revision_value = revision_usage_trace["totals"].get(key)
                        if initial_value is None and revision_value is None:
                            model_usage_trace["totals"][key] = None
                        else:
                            model_usage_trace["totals"][key] = (
                                initial_value or 0
                            ) + (revision_value or 0)
                    model_usage_trace["totals"]["usage_available"] = any(
                        call.get("usage_available")
                        for call in model_usage_trace["calls"]
                    )
                    write_model_usage_trace(
                        model_usage_trace,
                        trace_dir / "model_usage_trace.json",
                    )
                    trace_payload["model_usage_trace"] = model_usage_trace
                else:
                    writer_trace_payload = {
                        **writer_trace_payload,
                        "insight_revision_used": False,
                        "insight_revision_rounds": 0,
                    }
                    write_writer_trace(
                        writer_trace_payload,
                        str(trace_dir / "writer_trace.json"),
                    )
                    trace_payload["writer_trace"] = writer_trace_payload
            if configurable.red_blue_enabled and configurable.red_blue_mode.lower() != "off":
                red_blue_result = await run_red_blue_verifier(
                    report=final_report_content,
                    evidence_db_path=configurable.evidence_store_path,
                    final_report_input_findings=state.get("final_report_input_findings"),
                    config=config,
                    coverage_trace=state.get("coverage_trace"),
                    final_report_coverage_map=state.get("final_report_coverage_map"),
                    claim_support_sets=claim_support_set_payload,
                )
                final_report_content = red_blue_result.after_report
                internal_final_report_content = final_report_content
                verifier_payload = {
                    "red_blue_audit": red_blue_result.audit,
                    "red_blue_audit_path": f"{red_blue_result.artifact_dir}/red_blue_audit.json",
                    "red_blue_before_report_path": f"{red_blue_result.artifact_dir}/before_report.md",
                    "red_blue_after_report_path": f"{red_blue_result.artifact_dir}/after_report.md",
                    "red_blue_artifact_dir": red_blue_result.artifact_dir,
                }
                red_blue_trace_artifacts = _copy_red_blue_trace_artifacts(
                    red_blue_artifact_dir=red_blue_result.artifact_dir,
                    trace_dir=trace_dir,
                )
                if red_blue_trace_artifacts:
                    trace_payload["red_blue_trace_artifacts"] = red_blue_trace_artifacts
                refreshed_coverage_pack = _refresh_coverage_evidence_pack_claim_support(
                    coverage_evidence_pack=state.get("coverage_evidence_pack"),
                    store=EvidenceStore(configurable.evidence_store_path),
                    run_id=run_id,
                )
                if refreshed_coverage_pack is not None:
                    (trace_dir / "coverage_evidence_pack.json").write_text(
                        json.dumps(
                            refreshed_coverage_pack,
                            ensure_ascii=False,
                            indent=2,
                        ),
                        encoding="utf-8",
                    )
                    trace_payload["coverage_evidence_pack"] = refreshed_coverage_pack
                    coverage_claim_alignment_trace = (
                        _build_coverage_claim_alignment_trace(
                            refreshed_coverage_pack,
                            final_report=internal_final_report_content,
                            red_blue_audit=red_blue_result.audit,
                            claim_verifier_required=bool(
                                configurable.enable_claim_level_verifier
                                and configurable.red_blue_enabled
                            ),
                        )
                    )
                    (trace_dir / "coverage_claim_alignment_trace.json").write_text(
                        json.dumps(
                            coverage_claim_alignment_trace,
                            ensure_ascii=False,
                            indent=2,
                        ),
                        encoding="utf-8",
                    )
                    trace_payload["coverage_claim_alignment_trace"] = (
                        coverage_claim_alignment_trace
                    )
            if configurable.enable_claim_bound_writer:
                citation_render_result = render_chunk_citations(
                    internal_final_report_content,
                    store=EvidenceStore(configurable.evidence_store_path),
                )
                citation_render_payload = enrich_citation_render_trace_with_support_sets(
                    citation_render_result.to_dict(),
                    claim_support_set_payload,
                )
                (trace_dir / "citation_render_trace.json").write_text(
                    json.dumps(citation_render_payload, ensure_ascii=False, indent=2),
                    encoding="utf-8",
                )
                trace_payload["citation_render_trace"] = citation_render_payload
                if citation_render_result.marker_count > 0:
                    rendered_report = citation_render_result.rendered_text
                    formatted_references = format_references(
                        citation_render_result.references,
                        include_page=configurable.include_page_numbers,
                        include_section=configurable.include_section_path,
                        include_bbox=configurable.include_bbox,
                    )
                    if formatted_references:
                        rendered_report = "\n\n".join(
                            [
                                rendered_report.rstrip(),
                                "### Chunk Sources",
                                formatted_references,
                            ]
                        )
                    final_report_content = rendered_report
            if configurable.enable_rag_metrics_export:
                config_dict = config.get("configurable", {}) if config else {}
                dag_plan = state.get("dag_plan") or {}
                run_id = str(
                    config_dict.get("thread_id")
                    or config_dict.get("run_id")
                    or dag_plan.get("plan_id")
                    or ("unknown_dag_run" if dag_plan else "baseline_non_dag")
                )
                rag_metrics = compute_rag_metrics(
                    store=EvidenceStore(configurable.evidence_store_path),
                    run_id=run_id,
                    final_report=internal_final_report_content,
                    rag_profile=configurable.rag_profile,
                )
                write_rag_metrics(
                    metrics=rag_metrics,
                    output_path=trace_dir / "rag_metrics.json",
                )
                trace_payload["rag_metrics"] = rag_metrics.to_dict()
            if configurable.enable_run_manifest:
                config_dict = config.get("configurable", {}) if config else {}
                dag_plan = state.get("dag_plan") or {}
                dag_summary = state.get("dag_execution_summary") or {}
                run_manifest_payload = build_run_manifest(
                    run_id=str(
                        config_dict.get("thread_id")
                        or config_dict.get("run_id")
                        or dag_plan.get("plan_id")
                        or ("unknown_dag_run" if dag_plan else "baseline_non_dag")
                    ),
                    trace_dir=trace_dir,
                    configurable=configurable,
                    pipeline_version=(
                        "agentx_v2_dag" if dag_plan else "baseline_non_dag"
                    ),
                    extra={
                        "plan_id": dag_plan.get("plan_id"),
                        "coverage_plan_id": dag_summary.get("coverage_plan_id"),
                        "total_tasks": dag_summary.get("total_tasks", 0),
                        "high_priority_gaps": (
                            (state.get("coverage_trace") or {}).get(
                                "high_priority_gaps",
                                [],
                            )
                        ),
                        "red_blue_artifact_dir": verifier_payload.get(
                            "red_blue_artifact_dir",
                            state.get("red_blue_artifact_dir"),
                        ),
                    },
                )
                write_run_manifest(
                    run_manifest_payload,
                    str(trace_dir / "run_manifest.json"),
                )
                trace_payload["run_manifest"] = run_manifest_payload

            final_report_message = AIMessage(content=final_report_content)

            if configurable.save_results:
                result_payload = {
                    "final_report": final_report_content,
                    "messages": [final_report_message],
                    **cleared_state,
                    **trace_payload,
                    **verifier_payload,
                }
                save_result_artifacts(
                    state={**state, **result_payload},
                    config=config,
                    final_report=final_report_content,
                )
            
            # Return successful report generation
            return {
                "final_report": final_report_content,
                "messages": [final_report_message],
                **trace_payload,
                **verifier_payload,
                **cleared_state
            }
            
        except Exception as e:
            # Handle token limit exceeded errors with progressive truncation
            if is_token_limit_exceeded(e, configurable.final_report_model):
                current_retry += 1
                
                if current_retry == 1:
                    # First retry: determine initial truncation limit
                    primary_writer_model, _ = _resolve_final_writer_models(configurable)
                    model_token_limit = get_model_token_limit(primary_writer_model)
                    if not model_token_limit:
                        failure_trace = {
                            **writer_trace_payload,
                            "writer_model": primary_writer_model,
                            "input_tokens": None,
                            "output_tokens": None,
                            "latency": None,
                            "fallback_used": False,
                            "error": str(e),
                        }
                        write_writer_trace(
                            failure_trace,
                            str(trace_dir / "writer_trace.json"),
                        )
                        trace_payload["writer_trace"] = failure_trace
                        return {
                            "final_report": f"Error generating final report: Token limit exceeded, however, we could not determine the model's maximum context length. Please update the model map in deep_researcher/utils.py with this information. {e}",
                            "messages": [AIMessage(content="Report generation failed due to token limits")],
                            **trace_payload,
                            **cleared_state
                        }
                    # Use 4x token limit as character approximation for truncation
                    findings_token_limit = model_token_limit * 4
                else:
                    # Subsequent retries: reduce by 10% each time
                    findings_token_limit = int(findings_token_limit * 0.9)
                
                # Truncate findings and retry
                findings = findings[:findings_token_limit]
                continue
            elif isinstance(e, TimeoutError):
                failure_trace = {
                    **writer_trace_payload,
                    "writer_model": _resolve_final_writer_models(configurable)[0],
                    "input_tokens": None,
                    "output_tokens": None,
                    "latency": None,
                    "fallback_used": False,
                    "error": str(e),
                    "timeout_seconds": configurable.final_report_timeout_seconds,
                }
                write_writer_trace(
                    failure_trace,
                    str(trace_dir / "writer_trace.json"),
                )
                trace_payload["writer_trace"] = failure_trace
                return {
                    "final_report": f"Error generating final report: {e}",
                    "messages": [AIMessage(content="Report generation timed out")],
                    **trace_payload,
                    **cleared_state,
                }
            else:
                # Retry transient or unknown errors a few times before failing
                current_retry += 1
                if current_retry <= max_retries:
                    continue
                failure_trace = {
                    **writer_trace_payload,
                    "writer_model": _resolve_final_writer_models(configurable)[0],
                    "input_tokens": None,
                    "output_tokens": None,
                    "latency": None,
                    "fallback_used": False,
                    "error": str(e),
                }
                write_writer_trace(
                    failure_trace,
                    str(trace_dir / "writer_trace.json"),
                )
                trace_payload["writer_trace"] = failure_trace
                return {
                    "final_report": f"Error generating final report: {e}",
                    "messages": [AIMessage(content="Report generation failed due to an error")],
                    **trace_payload,
                    **cleared_state
                }
    
    # Step 4: Return failure result if all retries exhausted
    failure_trace = {
        **writer_trace_payload,
        "writer_model": _resolve_final_writer_models(configurable)[0],
        "input_tokens": None,
        "output_tokens": None,
        "latency": None,
        "fallback_used": False,
        "error": "Maximum retries exceeded",
    }
    write_writer_trace(failure_trace, str(trace_dir / "writer_trace.json"))
    trace_payload["writer_trace"] = failure_trace
    return {
        "final_report": "Error generating final report: Maximum retries exceeded",
        "messages": [AIMessage(content="Report generation failed after maximum retries")],
        **trace_payload,
        **cleared_state
    }


def _final_report_retrieval_context_payload(state: AgentState) -> dict[str, Any] | None:
    """Extract normalized retrieval context carried through DAG writer artifacts."""

    direct_payload = state.get("retrieval_context")
    if isinstance(direct_payload, dict):
        return direct_payload
    coverage_map = state.get("final_report_coverage_map")
    if isinstance(coverage_map, dict):
        nested_payload = coverage_map.get("retrieval_context")
        if isinstance(nested_payload, dict):
            return nested_payload
    return None


def _augment_findings_with_retrieval_context(
    *,
    findings: str,
    retrieval_context: dict[str, Any] | None,
) -> str:
    """Append normalized retrieval context when the findings text does not already include it."""

    if not retrieval_context:
        return findings
    if "[RETRIEVAL_CONTEXT_BEGIN]" in findings:
        return findings
    prompt_context = str(retrieval_context.get("prompt_context") or "").strip()
    if not prompt_context:
        return findings
    block = "\n".join(
        [
            "[RETRIEVAL_CONTEXT_BEGIN]",
            prompt_context,
            "[RETRIEVAL_CONTEXT_END]",
        ]
    )
    if not findings.strip():
        return block
    return "\n\n".join([findings.rstrip(), block])


def _standalone_coverage_trace_from_packs(
    coverage_evidence_pack: list[dict[str, Any]] | None,
) -> dict[str, Any]:
    packs = coverage_evidence_pack or []
    items = []
    high_priority_gaps = []
    for pack in packs:
        coverage_id = str(pack.get("coverage_id") or "")
        status = str(pack.get("coverage_status") or pack.get("status") or "unknown")
        items.append(
            {
                "coverage_id": coverage_id,
                "status": status,
                "title": pack.get("title") or pack.get("description") or coverage_id,
                "evidence_count": len(pack.get("top_evidence") or []),
            }
        )
        if status in {"missing", "weak", "contradicted"}:
            high_priority_gaps.append(coverage_id)
    return {
        "items": items,
        "high_priority_gaps": [item for item in high_priority_gaps if item],
    }


def _standalone_synthesis_from_packs(
    coverage_evidence_pack: list[dict[str, Any]] | None,
) -> list[dict[str, Any]]:
    findings: list[dict[str, Any]] = []
    for index, pack in enumerate(coverage_evidence_pack or [], start=1):
        coverage_id = str(pack.get("coverage_id") or f"COV_{index:03d}")
        evidence_ids = [
            str(item.get("evidence_id"))
            for item in pack.get("top_evidence") or []
            if item.get("evidence_id")
        ]
        statement = (
            str(pack.get("writer_instruction") or "").strip()
            or str(pack.get("description") or "").strip()
            or f"Coverage finding for {coverage_id}"
        )
        findings.append(
            {
                "finding_id": f"SF_{index:03d}",
                "statement": statement,
                "recommended_report_section": pack.get("title") or coverage_id,
                "coverage_ids": [coverage_id],
                "evidence_ids": evidence_ids,
                "confidence": "medium",
                "limitations": list(pack.get("missing_details") or []),
                "contradictions": [],
            }
        )
    return findings


async def generate_final_report_standalone(
    *,
    configurable: Configuration,
    config: RunnableConfig,
    research_brief: str,
    findings: str,
    coverage_evidence_pack: list[dict] | None = None,
    synthesis_findings: list[dict] | None = None,
) -> str:
    """Standalone final report generator usable from Snapshot adapter.

    This path mirrors the final LangGraph writer node for app-driven snapshot
    runs: coverage-aware writer input, claim-bound context, citation rendering,
    and optional Red-Blue verification all emit the same trace artifacts.
    """
    config_dict = config.get("configurable", {}) if config else {}
    trace_dir = Path(configurable.dag_trace_dir or "data/traces")
    trace_dir.mkdir(parents=True, exist_ok=True)
    run_id = str(
        config_dict.get("thread_id")
        or config_dict.get("run_id")
        or "standalone_snapshot_run"
    )

    coverage_trace = _standalone_coverage_trace_from_packs(coverage_evidence_pack)
    synthesis = synthesis_findings or _standalone_synthesis_from_packs(
        coverage_evidence_pack
    )
    coverage_map: dict[str, Any] | None = None
    writer_trace_payload: dict[str, Any] = {
        "schema_version": "writer_trace_v1",
        "mode": "standalone_snapshot",
        "coverage_aware": False,
        "status": "started",
    }

    findings_for_prompt = findings
    if coverage_evidence_pack:
        (trace_dir / "coverage_evidence_pack.json").write_text(
            json.dumps(coverage_evidence_pack, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    if coverage_evidence_pack or synthesis:
        coverage_map, coverage_writer_trace = build_coverage_aware_writer_inputs(
            coverage_trace=coverage_trace,
            synthesis_findings=synthesis,
            gap_repair_summary=None,
            coverage_evidence_packs=coverage_evidence_pack or [],
        )
        write_final_report_coverage_map(
            coverage_map,
            str(trace_dir / "final_report_coverage_map.json"),
        )
        coverage_context = render_coverage_aware_findings(
            synthesis_findings=synthesis,
            coverage_trace=coverage_trace,
            gap_repair_summary=None,
            coverage_evidence_packs=coverage_evidence_pack or [],
        )
        findings_for_prompt = "\n\n".join(
            part for part in [findings_for_prompt, coverage_context] if part
        )
        writer_trace_payload.update(coverage_writer_trace)
        writer_trace_payload["coverage_aware"] = True

    (trace_dir / "final_report_input_findings.md").write_text(
        "\n".join(
            [
                "# Final Report Input Findings",
                "",
                "Input source: standalone_snapshot_adapter",
                "",
                "---",
                "",
                findings_for_prompt,
            ]
        ),
        encoding="utf-8",
    )

    claim_bound_context = ""
    claim_support_set_payload: dict[str, Any] | None = None
    if configurable.enable_claim_evidence_outline:
        claim_outline = build_claim_evidence_outline(
            coverage_map=coverage_map,
            evidence_rows=None,
            run_id=run_id,
        )
        claim_outline_payload = claim_outline.to_dict()
        (trace_dir / "claim_evidence_outline.json").write_text(
            json.dumps(claim_outline_payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        writer_trace_payload["claim_bound_writer_contract"] = (
            claim_outline.writer_contract_summary()
        )
        claim_bound_context = render_claim_bound_writer_context(claim_outline)
        claim_support_sets = build_claim_support_sets(
            coverage_map=coverage_map,
            evidence_rows=None,
            claim_outline=claim_outline,
            run_id=run_id,
        )
        claim_support_set_payload = claim_support_sets.to_dict()
        write_claim_support_sets(claim_support_sets, trace_dir / "claim_support_sets.json")
        writer_trace_payload["claim_support_set_summary"] = (
            claim_support_set_payload.get("summary")
        )
        support_set_context = render_claim_support_set_writer_context(
            claim_support_sets
        )
        if support_set_context:
            claim_bound_context = "\n\n".join(
                part for part in [claim_bound_context, support_set_context] if part
            )

    if configurable.final_report_context_budget > 0:
        findings_budget = max(
            0,
            configurable.final_report_context_budget - len(claim_bound_context),
        )
        findings_for_prompt = findings_for_prompt[:findings_budget]
    if claim_bound_context:
        findings_for_prompt = "\n\n".join(
            [findings_for_prompt, claim_bound_context]
        )

    prompt = final_report_generation_prompt.format(
        date=get_today_str(),
        research_brief=research_brief,
        messages="",
        findings=findings_for_prompt,
    )
    writer_trace_payload.update(
        {
            "input_chars": len(prompt),
            "findings_input_chars": len(findings_for_prompt),
            "claim_bound_context_chars": len(claim_bound_context),
            "context_budget": configurable.final_report_context_budget,
            "timeout_seconds": configurable.final_report_timeout_seconds,
            "writer_model": _resolve_final_writer_models(configurable)[0],
        }
    )
    write_writer_trace(writer_trace_payload, str(trace_dir / "writer_trace.json"))

    final_report, writer_runtime_trace = await _invoke_final_writer_with_fallback(
        prompt=prompt,
        configurable=configurable,
        config=config,
    )
    final_report_content = str(final_report.content)
    writer_trace_payload.update(writer_runtime_trace)
    writer_trace_payload["status"] = "completed"
    write_writer_trace(writer_trace_payload, str(trace_dir / "writer_trace.json"))
    model_usage_trace = build_model_usage_trace(
        model_name=str(writer_runtime_trace["writer_model"]),
        call_type="final_report_generation",
        message=final_report,
        max_tokens=configurable.final_report_max_tokens,
    )
    write_model_usage_trace(model_usage_trace, trace_dir / "model_usage_trace.json")

    if configurable.red_blue_enabled and configurable.red_blue_mode.lower() != "off":
        red_blue_result = await run_red_blue_verifier(
            report=final_report_content,
            evidence_db_path=configurable.evidence_store_path,
            final_report_input_findings=findings_for_prompt,
            config=config,
            coverage_trace=coverage_trace,
            final_report_coverage_map=coverage_map,
            claim_support_sets=claim_support_set_payload,
        )
        final_report_content = red_blue_result.after_report
        _copy_red_blue_trace_artifacts(
            red_blue_artifact_dir=red_blue_result.artifact_dir,
            trace_dir=trace_dir,
        )

    if configurable.enable_claim_bound_writer:
        citation_render_result = render_chunk_citations(
            final_report_content,
            store=EvidenceStore(configurable.evidence_store_path),
        )
        citation_render_payload = enrich_citation_render_trace_with_support_sets(
            citation_render_result.to_dict(),
            claim_support_set_payload,
        )
        (trace_dir / "citation_render_trace.json").write_text(
            json.dumps(citation_render_payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        if citation_render_result.marker_count > 0:
            rendered_report = citation_render_result.rendered_text
            formatted_references = format_references(
                citation_render_result.references,
                include_page=configurable.include_page_numbers,
                include_section=configurable.include_section_path,
                include_bbox=configurable.include_bbox,
            )
            if formatted_references:
                rendered_report = "\n\n".join(
                    [
                        rendered_report.rstrip(),
                        "### Chunk Sources",
                        formatted_references,
                    ]
                )
            final_report_content = rendered_report

    return final_report_content


# Main Deep Researcher Graph Construction
# Creates the complete deep research workflow from user input to final report
deep_researcher_builder = StateGraph(
    AgentState,
    input_schema=AgentInputState,
    context_schema=Configuration,
)

# Add main workflow nodes for the complete research process
deep_researcher_builder.add_node("clarify_with_user", clarify_with_user)           # User clarification phase
deep_researcher_builder.add_node("write_research_brief", write_research_brief)     # Research planning phase
deep_researcher_builder.add_node("research_supervisor", supervisor_subgraph)       # Research execution phase
deep_researcher_builder.add_node("final_report_generation", final_report_generation)  # Report generation phase

# Define main workflow edges for sequential execution
deep_researcher_builder.add_edge(START, "clarify_with_user")                       # Entry point
deep_researcher_builder.add_edge("research_supervisor", "final_report_generation") # Research to report
deep_researcher_builder.add_edge("final_report_generation", END)                   # Final exit point

# Compile the complete deep researcher workflow
deep_researcher = deep_researcher_builder.compile()
