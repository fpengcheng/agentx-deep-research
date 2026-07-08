"""Schemas for provider reliability policy traces."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class ProviderHealthRecord:
    """Per-provider routing outcome inferred from retrieval broker traces."""

    task_id: str
    provider: str
    source_family: str
    status: str
    retrieval_status: str
    result_count: int
    coverage_ids: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ProviderErrorRecord:
    """Provider or source-family error observed during retrieval routing."""

    task_id: str
    provider: str
    source_family: str
    error_type: str
    message: str
    coverage_ids: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class FallbackRecord:
    """Fallback decision made while attempting source-aware retrieval."""

    task_id: str
    from_source_family: str
    to_source_family: str | None
    reason: str
    provider: str | None = None
    coverage_ids: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ReliabilityTraces:
    """Grouped provider reliability traces written as separate artifacts."""

    provider_health_trace: list[ProviderHealthRecord] = field(default_factory=list)
    provider_error_trace: list[ProviderErrorRecord] = field(default_factory=list)
    fallback_trace: list[FallbackRecord] = field(default_factory=list)

    def to_dict(self) -> dict[str, list[dict[str, Any]]]:
        return {
            "provider_health_trace": [
                record.to_dict() for record in self.provider_health_trace
            ],
            "provider_error_trace": [
                record.to_dict() for record in self.provider_error_trace
            ],
            "fallback_trace": [record.to_dict() for record in self.fallback_trace],
        }
