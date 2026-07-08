"""Reliability policy derived from source-aware retrieval traces."""

from __future__ import annotations

from typing import Any

from open_deep_research.reliability.schemas import (
    FallbackRecord,
    ProviderErrorRecord,
    ProviderHealthRecord,
    ReliabilityTraces,
)


def _provider_for_family(row: dict[str, Any], source_family: str) -> str:
    provider = (row.get("provider_by_family") or {}).get(source_family)
    if provider:
        return str(provider)
    if source_family == "memory":
        return "evidence_memory"
    return "unconfigured"


def _health_status(retrieval_status: str, result_count: int) -> str:
    if retrieval_status == "success" and result_count > 0:
        return "healthy"
    if retrieval_status == "partial" or result_count > 0:
        return "degraded"
    return "unhealthy"


def _error_type(reason: str) -> str:
    normalized = reason.lower()
    if "not configured" in normalized or "unconfigured" in normalized:
        return "provider_unconfigured"
    if "disabled" in normalized:
        return "provider_disabled"
    if "retrieval_status=failed" in normalized:
        return "retrieval_failed"
    return "fallback"


def build_reliability_traces(
    retrieval_broker_trace: list[dict[str, Any]],
) -> ReliabilityTraces:
    """Build provider health, error, and fallback traces from broker rows."""

    traces = ReliabilityTraces()
    for row in retrieval_broker_trace:
        task_id = str(row.get("task_id") or "")
        coverage_ids = list(row.get("coverage_ids") or [])
        retrieval_status = str(row.get("retrieval_status") or "failed")
        actual_source_families = list(row.get("actual_source_families") or [])
        preferred_source_families = list(row.get("preferred_source_families") or [])
        results_by_family = row.get("results_by_family") or {}
        fallbacks = list(row.get("fallbacks") or [])

        observed_families = [
            family
            for family in preferred_source_families
            if family in results_by_family or family in actual_source_families
        ]
        for family in observed_families:
            result_count = int(results_by_family.get(family, 0) or 0)
            family_status = retrieval_status if family in actual_source_families else "failed"
            provider = _provider_for_family(row, family)
            traces.provider_health_trace.append(
                ProviderHealthRecord(
                    task_id=task_id,
                    provider=provider,
                    source_family=str(family),
                    status=_health_status(family_status, result_count),
                    retrieval_status=family_status,
                    result_count=result_count,
                    coverage_ids=coverage_ids,
                )
            )

        for index, fallback in enumerate(fallbacks):
            source_family = str(fallback.get("source_family") or "")
            reason = str(fallback.get("reason") or "")
            provider = _provider_for_family(row, source_family)
            next_family = None
            if source_family in preferred_source_families:
                next_index = preferred_source_families.index(source_family) + 1
                if next_index < len(preferred_source_families):
                    next_family = str(preferred_source_families[next_index])
            elif index + 1 < len(fallbacks):
                next_family = str(fallbacks[index + 1].get("source_family") or "")

            traces.fallback_trace.append(
                FallbackRecord(
                    task_id=task_id,
                    from_source_family=source_family,
                    to_source_family=next_family,
                    reason=reason,
                    provider=provider,
                    coverage_ids=coverage_ids,
                )
            )
            traces.provider_error_trace.append(
                ProviderErrorRecord(
                    task_id=task_id,
                    provider=provider,
                    source_family=source_family,
                    error_type=_error_type(reason),
                    message=reason,
                    coverage_ids=coverage_ids,
                )
            )

        if row.get("error"):
            traces.provider_error_trace.append(
                ProviderErrorRecord(
                    task_id=task_id,
                    provider="broker",
                    source_family="broker",
                    error_type="broker_failed",
                    message=str(row["error"]),
                    coverage_ids=coverage_ids,
                )
            )

    return traces
