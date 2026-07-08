"""RetrievalGateway — bridge workspace retrieval during research execution."""

from __future__ import annotations

import json
import logging
import uuid
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol

from open_deep_research.configuration import Configuration
from open_deep_research.evidence.evidence_store import EvidenceStore
from open_deep_research.retrieval.broker import RetrievalBroker
from open_deep_research.retrieval.chunk_retriever import HybridChunkRetriever
from open_deep_research.retrieval.schemas import (
    RetrievalRequest,
    normalize_source_family_labels,
)
from open_deep_research.retrieval.source_policy import SourceRequirement

logger = logging.getLogger(__name__)


class ResearchRetrievalGateway(Protocol):
    """Protocol for retrieval during research run execution."""

    async def retrieve(
        self,
        *,
        run_id: str,
        attempt_id: str,
        task_id: str,
        query: str,
        coverage_ids: list[str],
        preferred_source_families: list[str],
        allowed_document_ids: list[str],
        allow_external_search: bool,
    ) -> list[dict[str, Any]]:
        ...


class SnapshotHybridRetrievalGateway:
    """Workspace retrieval backed by EvidenceStore + optional external search."""

    def __init__(
        self,
        *,
        workspace_id: str,
        evidence_store: EvidenceStore | None = None,
        allowed_document_ids: list[str] | None = None,
        allow_external_search: bool = True,
        frozen_document_ids: list[str] | None = None,
        source_mode: str | None = None,
        trace_dir: str | None = None,
        configurable: Configuration | None = None,
        min_workspace_results: int = 5,
        source_policy: Any | None = None,
    ) -> None:
        self.workspace_id = workspace_id
        self.evidence_store = evidence_store
        self.allowed_document_ids = allowed_document_ids or []
        self.allow_external_search = allow_external_search
        self.frozen_document_ids = frozen_document_ids or []
        self.source_mode = source_mode or "hybrid"
        self.trace_dir = trace_dir or ""
        self.configurable = configurable or Configuration(
            retrieval_ranking_profile="fts_only",
            enable_llm_reranker=False,
            embedding_provider="mock",
        )
        self.min_workspace_results = max(1, min_workspace_results)
        self.source_policy = source_policy
        self._retrieval_calls: list[dict[str, Any]] = []
        self._source_routes: list[dict[str, Any]] = []
        self._provider_events: list[dict[str, Any]] = []
        self._provider_errors: list[dict[str, Any]] = []
        self._fallbacks: list[dict[str, Any]] = []
        self._broker_traces: list[dict[str, Any]] = []
        if self.source_mode == "workspace_only":
            self.allow_external_search = False

    def configure(
        self,
        *,
        configurable: Configuration | None = None,
        trace_dir: str | None = None,
    ) -> None:
        if configurable is not None:
            self.configurable = configurable
        if trace_dir is not None:
            self.trace_dir = trace_dir

    async def retrieve(
        self,
        *,
        run_id: str,
        attempt_id: str,
        task_id: str,
        query: str,
        coverage_ids: list[str],
        preferred_source_families: list[str],
        allowed_document_ids: list[str],
        allow_external_search: bool,
    ) -> list[dict[str, Any]]:
        started_at = datetime.now(UTC)
        effective_external_search = (
            allow_external_search and self.allow_external_search
        )
        source_mode = self.source_mode or "hybrid"
        route = {
            "task_id": task_id,
            "query": query,
            "coverage_ids": list(coverage_ids or []),
            "preferred_source_families": list(preferred_source_families or []),
            "requested_allowed_document_ids": list(allowed_document_ids or []),
            "frozen_document_ids": list(self.frozen_document_ids),
            "source_mode": source_mode,
            "workspace_allowed": True,
            "external_allowed": bool(effective_external_search),
            "external_strategy": self._external_strategy(source_mode),
            "source_policy": self._source_policy_payload(),
        }

        results: list[dict[str, Any]] = []
        workspace_error: str | None = None

        if self.evidence_store is not None:
            try:
                results.extend(
                    self._retrieve_workspace_chunks(
                        run_id=run_id,
                        task_id=task_id,
                        query=query,
                        allowed_document_ids=allowed_document_ids,
                    )
                )
                self._provider_events.append(
                    {
                        "provider": "hybrid_chunk_retriever",
                        "status": "success",
                        "task_id": task_id,
                        "result_count": len(results),
                    }
                )
            except Exception as exc:
                workspace_error = str(exc)
                self._provider_errors.append(
                    {
                        "provider": "hybrid_chunk_retriever",
                        "task_id": task_id,
                        "error": workspace_error,
                    }
                )
                logger.warning(
                    "Evidence store retrieval failed for task %s, continuing",
                    task_id,
                    exc_info=True,
                )

        should_search_external = self._should_search_external(
            source_mode=source_mode,
            effective_external_search=effective_external_search,
            workspace_result_count=len(results),
        )
        route["workspace_result_count"] = len(results)
        route["external_invoked"] = should_search_external
        if should_search_external:
            try:
                external, provider_trace = await self._external_provider_chain_search(
                    task_id=task_id,
                    query=query,
                    coverage_ids=coverage_ids,
                    preferred_source_families=preferred_source_families,
                source_mode=source_mode,
                top_k=5,
                source_policy=self.source_policy,
            )
                results.extend(external)
                if provider_trace.get("broker_trace"):
                    self._broker_traces.append(provider_trace["broker_trace"])
                self._provider_events.append(
                    {
                        "provider": provider_trace["provider"],
                        "status": provider_trace["retrieval_status"],
                        "task_id": task_id,
                        "result_count": len(external),
                        "provider_attempts": provider_trace["provider_attempts"],
                        "fallback_used": provider_trace["fallback_used"],
                    }
                )
            except Exception:
                error = {
                    "provider": "provider_chain",
                    "task_id": task_id,
                    "error": "external_search_failed",
                }
                self._provider_errors.append(error)
                self._fallbacks.append(
                    {
                        "task_id": task_id,
                        "from": "provider_chain_search",
                        "to": "workspace_only_results",
                        "reason": "external_search_failed",
                    }
                )
                logger.warning(
                    "External search failed for task %s, continuing",
                    task_id,
                    exc_info=True,
                )
        elif effective_external_search and source_mode == "web_for_gaps":
            self._fallbacks.append(
                {
                    "task_id": task_id,
                    "from": "web_for_gaps",
                    "to": "workspace_results",
                    "reason": "workspace_results_met_threshold",
                    "workspace_result_count": len(results),
                    "threshold": self.min_workspace_results,
                }
            )

        elapsed_ms = round(
            (datetime.now(UTC) - started_at).total_seconds() * 1000,
            3,
        )
        route["final_result_count"] = len(results)
        route["workspace_error"] = workspace_error
        route["latency_ms"] = elapsed_ms
        self._source_routes.append(route)
        self._retrieval_calls.append(
            {
                "run_id": run_id,
                "attempt_id": attempt_id,
                "task_id": task_id,
                "query": query,
                "source_mode": source_mode,
                "coverage_ids": list(coverage_ids or []),
                "result_count": len(results),
                "workspace_result_count": route["workspace_result_count"],
                "external_invoked": should_search_external,
                "latency_ms": elapsed_ms,
                "results": [
                    {
                        "rank": index,
                        "origin": item.get("origin") or item.get("source_type") or "",
                        "document_id": item.get("document_id") or "",
                        "chunk_id": item.get("chunk_id") or "",
                        "title": item.get("title") or "",
                        "url": item.get("source_url") or item.get("url") or "",
                        "score": item.get("score"),
                        "citation_safe": item.get("citation_safe"),
                    }
                    for index, item in enumerate(results[:20], start=1)
                ],
            }
        )
        return results

    def _retrieve_workspace_chunks(
        self,
        *,
        run_id: str,
        task_id: str,
        query: str,
        allowed_document_ids: list[str],
    ) -> list[dict[str, Any]]:
        document_filter = set(self.frozen_document_ids or self.allowed_document_ids)
        document_filter.update(allowed_document_ids or [])

        try:
            retriever = HybridChunkRetriever(
                store=self.evidence_store,
                configurable=self.configurable,
            )
            matches = retriever.retrieve(
                query=query,
                run_id=run_id,
                task_id=task_id,
                event_id=f"RET_{uuid.uuid4().hex[:16]}",
                limit=20,
                source_families=self._workspace_source_families(),
                source_requirement=self._workspace_source_requirement(),
                ranking_profile=self.configurable.retrieval_ranking_profile,
            )
            return [
                self._match_to_result(match)
                for match in matches
                if not document_filter or match.document.document_id in document_filter
            ]
        except Exception as exc:
            self._fallbacks.append(
                {
                    "task_id": task_id,
                    "from": "hybrid_chunk_retriever",
                    "to": "fts",
                    "reason": str(exc),
                }
            )
            return self._retrieve_workspace_fts(
                query=query,
                document_filter=document_filter,
            )

    def _retrieve_workspace_fts(
        self,
        *,
        query: str,
        document_filter: set[str],
    ) -> list[dict[str, Any]]:
        store_results = self.evidence_store.search_chunks_fts(
            query=query,
            limit=20,
            source_families=self._workspace_source_families(),
        )
        results: list[dict[str, Any]] = []
        for row in store_results:
            chunk = row.get("chunk") if isinstance(row, dict) else getattr(row, "chunk", None)
            document = row.get("document") if isinstance(row, dict) else getattr(row, "document", None)
            if chunk is None:
                continue
            document_id = chunk.document_id if hasattr(chunk, "document_id") else chunk.get("document_id", "")
            if document_filter and document_id not in document_filter:
                continue
            bm25_score = row.get("bm25_score", 0.0) if isinstance(row, dict) else float(getattr(row, "bm25_score", 0.0))

            title = ""
            source_url = ""
            citation_safe = False
            source_family = "local"
            if document is not None:
                title = document.title or ""
                source_url = document.canonical_url or document.original_url or ""
                citation_safe = getattr(document, "citation_safe", False)
                source_family = getattr(document, "source_family", "local")
            if not self._workspace_source_family_allowed(source_family):
                continue

            results.append({
                "title": title,
                "content": chunk.text if hasattr(chunk, "text") else chunk.get("text", ""),
                "score": float(bm25_score),
                "source_url": source_url,
                "workspace_id": self.workspace_id,
                "workspace_source_id": "",
                "document_id": document_id,
                "chunk_id": chunk.chunk_id if hasattr(chunk, "chunk_id") else chunk.get("chunk_id", ""),
                "source_family": source_family,
                "origin": "workspace",
                "citation_safe": citation_safe,
            })
        return results

    @staticmethod
    def _match_to_result(match: Any) -> dict[str, Any]:
        document = match.document
        chunk = match.chunk
        return {
            "title": document.title or "",
            "content": chunk.text,
            "score": float(match.final_score),
            "source_url": document.canonical_url or document.original_url or "",
            "workspace_id": "",
            "workspace_source_id": "",
            "document_id": document.document_id,
            "chunk_id": chunk.chunk_id,
            "source_family": document.source_family,
            "origin": "workspace",
            "citation_safe": document.citation_safe,
            "retrieval_rank": match.rank,
            "retrieval_rationale": match.rationale,
        }

    def _should_search_external(
        self,
        *,
        source_mode: str,
        effective_external_search: bool,
        workspace_result_count: int,
    ) -> bool:
        if not effective_external_search or source_mode == "workspace_only":
            return False
        if source_mode == "web_for_gaps":
            return workspace_result_count < self.min_workspace_results
        return True

    @staticmethod
    def _external_strategy(source_mode: str) -> str:
        if source_mode == "workspace_only":
            return "disabled"
        if source_mode == "web_for_gaps":
            return "only_when_workspace_results_below_threshold"
        return "allowed_as_supplement"

    def _source_policy_payload(self) -> dict[str, Any]:
        source_policy = self.source_policy
        if source_policy is None:
            return {}
        if hasattr(source_policy, "model_dump"):
            return source_policy.model_dump(mode="json")
        if isinstance(source_policy, dict):
            return dict(source_policy)
        return {}

    def _workspace_source_families(self) -> list[str] | None:
        payload = self._source_policy_payload()
        excluded = set(normalize_source_family_labels(
            payload.get("excluded_source_families") or [],
            keep_unknown=True,
        ))
        families = normalize_source_family_labels(
            payload.get("allowed_source_families") or [],
            keep_unknown=True,
        )
        if self.frozen_document_ids or self.allowed_document_ids:
            families.append("local")
        return [
            str(family)
            for family in dict.fromkeys(families)
            if family and family not in excluded
        ] or None

    def _workspace_source_requirement(self) -> SourceRequirement | None:
        payload = self._source_policy_payload()
        allowed = normalize_source_family_labels(
            payload.get("allowed_source_families") or [],
            keep_unknown=True,
        )
        excluded = normalize_source_family_labels(
            payload.get("excluded_source_families") or [],
            keep_unknown=True,
        )
        if self.frozen_document_ids or self.allowed_document_ids:
            allowed.append("local")
        languages = payload.get("preferred_languages") or []
        if not allowed and not excluded and not languages:
            return None
        return SourceRequirement(
            allowed_families=list(allowed),
            disallowed_families=list(excluded),
            allowed_languages=list(languages),
        )

    def _workspace_source_family_allowed(self, source_family: str) -> bool:
        payload = self._source_policy_payload()
        allowed = set(normalize_source_family_labels(
            payload.get("allowed_source_families") or [],
            keep_unknown=True,
        ))
        excluded = set(normalize_source_family_labels(
            payload.get("excluded_source_families") or [],
            keep_unknown=True,
        ))
        if self.frozen_document_ids or self.allowed_document_ids:
            allowed.add("local")
        normalized_family = normalize_source_family_labels(
            [source_family],
            keep_unknown=True,
        )
        family = normalized_family[0] if normalized_family else source_family
        if family in excluded:
            return False
        return not allowed or family in allowed

    def flush_trace_artifacts(
        self,
        *,
        trace_dir: str | None = None,
        run_id: str | None = None,
        attempt_id: str | None = None,
    ) -> None:
        target = trace_dir or self.trace_dir
        if not target:
            return
        path = Path(target)
        path.mkdir(parents=True, exist_ok=True)
        provider_counts = Counter(
            event["provider"] for event in self._provider_events
        )
        provider_errors = Counter(
            error["provider"] for error in self._provider_errors
        )
        self._write_trace_json(
            path / "retrieval_trace.json",
            {
                "schema_version": "agentx_retrieval_trace_v1",
                "run_id": run_id,
                "attempt_id": attempt_id,
                "source_mode": self.source_mode,
                "calls": self._retrieval_calls,
            },
        )
        self._write_trace_json(
            path / "retrieval_broker_trace.json",
            {
                "schema_version": "agentx_app_retrieval_broker_trace_v1",
                "source_mode": self.source_mode,
                "routes": self._source_routes,
                "broker_traces": self._broker_traces,
                "fallbacks": self._fallbacks,
            },
        )
        self._write_trace_json(
            path / "source_routing_trace.json",
            {
                "schema_version": "agentx_source_routing_trace_v1",
                "workspace_id": self.workspace_id,
                "source_mode": self.source_mode,
                "routes": self._source_routes,
            },
        )
        self._write_trace_json(
            path / "provider_health_trace.json",
            {
                "schema_version": "agentx_provider_health_trace_v1",
                "providers": [
                    {
                        "provider": provider,
                        "success_count": provider_counts.get(provider, 0),
                        "error_count": provider_errors.get(provider, 0),
                        "status": "degraded"
                        if provider_errors.get(provider, 0)
                        else "healthy",
                    }
                    for provider in sorted(set(provider_counts) | set(provider_errors))
                ],
            },
        )
        self._write_trace_json(
            path / "provider_error_trace.json",
            {
                "schema_version": "agentx_provider_error_trace_v1",
                "errors": self._provider_errors,
            },
        )
        self._write_trace_json(
            path / "fallback_trace.json",
            {
                "schema_version": "agentx_fallback_trace_v1",
                "fallbacks": self._fallbacks,
            },
        )

    @staticmethod
    def _write_trace_json(path: Path, payload: dict[str, Any]) -> None:
        path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2, default=str),
            encoding="utf-8",
        )

    async def _external_provider_chain_search(
        self,
        *,
        task_id: str,
        query: str,
        coverage_ids: list[str],
        preferred_source_families: list[str],
        source_mode: str,
        top_k: int = 5,
        source_policy: Any | None = None,
    ) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        broker_families = self._broker_source_families(
            preferred_source_families=preferred_source_families,
            source_policy=source_policy,
        )
        broker_configurable = self.configurable
        broker_allowlist = self._broker_source_family_allowlist(source_policy)
        if broker_allowlist:
            broker_configurable = self.configurable.model_copy(
                update={"retrieval_source_families": broker_allowlist}
            )
        broker = RetrievalBroker(
            configurable=broker_configurable,
            config={"configurable": broker_configurable.model_dump()},
        )
        broker_result = await broker.retrieve(
            RetrievalRequest(
                run_id="",
                task_id=task_id,
                coverage_ids=list(coverage_ids or []),
                task_type="gap_repair" if source_mode == "web_for_gaps" else "research",
                query=query,
                preferred_source_families=broker_families,
                max_results_per_family=top_k,
                require_external_sources=True,
            )
        )
        retrieval = broker_result.retrieval
        parsed = [
            {
                "chunk_id": "",
                "document_id": "",
                "content": result.snippet,
                "score": float(result.score or 0.0),
                "source_type": retrieval.provider,
                "provider": result.provider or retrieval.provider,
                "url": result.url,
                "source_url": result.url,
                "title": result.title,
                "source_family": "web",
                "origin": "external_search",
                "citation_safe": True,
            }
            for result in retrieval.results
        ]
        broker_trace = broker_result.trace.to_dict()
        provider_trace = {
            "provider": retrieval.provider,
            "retrieval_status": retrieval.retrieval_status,
            "fallback_used": retrieval.fallback_used,
            "source_count": retrieval.source_count,
            "effective_source_count": retrieval.effective_source_count,
            "search_errors": retrieval.search_errors,
            "provider_attempts": retrieval.provider_attempts,
            "provider_query": retrieval.provider_query,
            "query_was_truncated": retrieval.query_was_truncated,
            "broker_trace": broker_trace,
        }
        if retrieval.search_errors:
            self._provider_errors.extend(
                {
                    "provider": retrieval.provider,
                    "task_id": task_id,
                    "error": error,
                }
                for error in retrieval.search_errors
            )
        return parsed, provider_trace

    @staticmethod
    def _broker_source_family_allowlist(source_policy: Any | None) -> list[str]:
        if source_policy is None:
            return []
        if hasattr(source_policy, "model_dump"):
            payload = source_policy.model_dump(mode="json")
        elif isinstance(source_policy, dict):
            payload = dict(source_policy)
        else:
            payload = {}
        excluded = set(normalize_source_family_labels(
            payload.get("excluded_source_families") or [],
            keep_unknown=True,
        ))
        families = normalize_source_family_labels(
            payload.get("allowed_source_families") or [],
            keep_unknown=True,
        )
        return [
            str(family)
            for family in dict.fromkeys(families)
            if family and family not in excluded
        ]

    @staticmethod
    def _broker_source_families(
        *,
        preferred_source_families: list[str],
        source_policy: Any | None,
    ) -> list[str]:
        if source_policy is None:
            return list(preferred_source_families or [])
        if hasattr(source_policy, "model_dump"):
            payload = source_policy.model_dump(mode="json")
        elif isinstance(source_policy, dict):
            payload = dict(source_policy)
        else:
            payload = {}
        excluded = set(normalize_source_family_labels(
            payload.get("excluded_source_families") or [],
            keep_unknown=True,
        ))
        allowed = normalize_source_family_labels(
            payload.get("allowed_source_families") or [],
            keep_unknown=True,
        )
        required = normalize_source_family_labels(
            payload.get("required_source_families") or [],
            keep_unknown=True,
        )
        preferred = (
            normalize_source_family_labels(
                list(preferred_source_families or [])
                + list(payload.get("preferred_source_families") or []),
                keep_unknown=True,
            )
            + list(required)
        )
        if allowed:
            allowed_set = set(allowed)
            preferred = [family for family in preferred if family in allowed_set]
            preferred.extend(family for family in allowed if family not in preferred)
        return [
            str(family)
            for family in dict.fromkeys(preferred)
            if family and family not in excluded
        ]
