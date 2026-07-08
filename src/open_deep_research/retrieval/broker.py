"""Source-aware retrieval broker built on the existing provider router."""

from __future__ import annotations

from langchain_core.runnables import RunnableConfig

from open_deep_research.configuration import Configuration
from open_deep_research.evidence.provider_router import ProviderRouter
from open_deep_research.evidence.schema import RetrievalResult
from open_deep_research.retrieval.providers.mcp_provider import retrieve_mcp
from open_deep_research.retrieval.schemas import (
    BrokerRetrievalResult,
    RetrievalRequest,
    RetrievalTrace,
    SourceFamily,
)
from open_deep_research.retrieval.source_policy import choose_source_families
from open_deep_research.utils import get_config_value


class RetrievalBroker:
    """Route DAG retrieval through source families while preserving old behavior."""

    def __init__(
        self,
        *,
        configurable: Configuration,
        config: RunnableConfig | None = None,
    ) -> None:
        self.configurable = configurable
        self.config = config

    async def retrieve(self, request: RetrievalRequest) -> BrokerRetrievalResult:
        """Retrieve evidence through the first configured executable source family."""

        source_families = choose_source_families(
            task_type=request.task_type,
            preferred_source_families=request.preferred_source_families,
        )
        if self.configurable.retrieval_source_families:
            allowed_families = list(
                dict.fromkeys(self.configurable.retrieval_source_families)
            )
            filtered_families = [
                family for family in source_families if family in allowed_families
            ]
            filtered_families.extend(
                family for family in allowed_families if family not in filtered_families
            )
            source_families = filtered_families
        trace = RetrievalTrace(
            task_id=request.task_id,
            task_type=request.task_type,
            coverage_ids=list(request.coverage_ids),
            preferred_source_families=source_families,
        )

        for source_family in source_families:
            if source_family == SourceFamily.MEMORY.value:
                # Memory recall has been retired for same-run retrieval.
                # Cross-run memory is a future feature.
                trace.fallbacks.append(
                    {
                        "source_family": source_family,
                        "reason": "memory recall retired",
                    }
                )
                continue

            if source_family == SourceFamily.MCP.value:
                retrieval = await retrieve_mcp(
                    task_id=request.task_id,
                    query=request.query,
                    max_results=request.max_results_per_family,
                    config=self.config,
                )
                trace.actual_source_families.append(source_family)
                trace.results_by_family[source_family] = retrieval.source_count
                trace.provider_by_family[source_family] = retrieval.provider
                trace.retrieval_status = retrieval.retrieval_status
                if retrieval.retrieval_status in {"success", "partial"}:
                    return BrokerRetrievalResult(retrieval=retrieval, trace=trace)
                trace.fallbacks.append(
                    {
                        "source_family": source_family,
                        "reason": f"retrieval_status={retrieval.retrieval_status}",
                    }
                )
                continue

            provider_name = self._provider_for_source_family(source_family)
            if provider_name is None:
                trace.fallbacks.append(
                    {
                        "source_family": source_family,
                        "reason": "source family provider not configured",
                    }
                )
                continue

            router = ProviderRouter(
                provider_chain=self.configurable.search_provider_chain,
                max_results=request.max_results_per_family,
                min_effective_sources=self.configurable.min_effective_sources,
                retry_attempts=self.configurable.provider_retry_attempts,
                timeout_seconds=self.configurable.provider_timeout_seconds,
                config=self.config,
            )
            retrieval = await router.retrieve(
                task_id=request.task_id,
                query=request.query,
            )
            trace.actual_source_families.append(source_family)
            trace.results_by_family[source_family] = retrieval.source_count
            trace.provider_by_family[source_family] = retrieval.provider
            trace.provider_attempts_by_family[source_family] = list(
                retrieval.provider_attempts
            )
            trace.retrieval_status = retrieval.retrieval_status
            if retrieval.retrieval_status in {"success", "partial"}:
                return BrokerRetrievalResult(retrieval=retrieval, trace=trace)
            trace.fallbacks.append(
                {
                    "source_family": source_family,
                    "reason": f"retrieval_status={retrieval.retrieval_status}",
                }
            )

        fallback_retrieval = RetrievalResult(
            task_id=request.task_id,
            query=request.query,
            provider="none",
            retrieval_status="failed",
            fallback_used=bool(trace.fallbacks),
            source_count=0,
            effective_source_count=0,
            search_errors=[
                f"{fallback['source_family']}: {fallback['reason']}"
                for fallback in trace.fallbacks
            ],
            results=[],
        )
        trace.error = "No executable source family produced evidence."
        return BrokerRetrievalResult(retrieval=fallback_retrieval, trace=trace)

    def _provider_for_source_family(self, source_family: str) -> str | None:
        """Map source families to currently configured provider implementations."""

        if source_family in {
            SourceFamily.WEB.value,
            SourceFamily.ACADEMIC.value,
            SourceFamily.OFFICIAL_DOC.value,
            SourceFamily.CODE.value,
            "academic_preprint",
            "peer_reviewed_journal",
            "company_doc",
            "news",
        }:
            return get_config_value(self.configurable.search_api)
        if source_family == SourceFamily.LOCAL.value:
            return "local_mock"
        return None
