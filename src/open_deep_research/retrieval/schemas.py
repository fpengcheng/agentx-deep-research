"""Schemas for source-aware retrieval routing."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any

from open_deep_research.evidence.schema import RetrievalResult


class SourceFamily(str, Enum):
    """Supported source families for v2 source-aware retrieval."""

    WEB = "web"
    ACADEMIC = "academic"
    OFFICIAL_DOC = "official_doc"
    CODE = "code"
    MCP = "mcp"
    MEMORY = "memory"
    LOCAL = "local"


SOURCE_FAMILY_ALIASES: dict[str, str] = {
    "academic_literature": SourceFamily.ACADEMIC.value,
    "academic_literatures": SourceFamily.ACADEMIC.value,
    "academic_sources": SourceFamily.ACADEMIC.value,
    "academic_paper": SourceFamily.ACADEMIC.value,
    "academic_papers": SourceFamily.ACADEMIC.value,
    "academic_preprint": SourceFamily.ACADEMIC.value,
    "academic_preprints": SourceFamily.ACADEMIC.value,
    "journal_article": SourceFamily.ACADEMIC.value,
    "journal_articles": SourceFamily.ACADEMIC.value,
    "paper": SourceFamily.ACADEMIC.value,
    "papers": SourceFamily.ACADEMIC.value,
    "peer_reviewed": SourceFamily.ACADEMIC.value,
    "peer_reviewed_journal": SourceFamily.ACADEMIC.value,
    "peer_reviewed_journals": SourceFamily.ACADEMIC.value,
    "research_article": SourceFamily.ACADEMIC.value,
    "research_articles": SourceFamily.ACADEMIC.value,
    "research_paper": SourceFamily.ACADEMIC.value,
    "research_papers": SourceFamily.ACADEMIC.value,
    "scholarly_article": SourceFamily.ACADEMIC.value,
    "scholarly_articles": SourceFamily.ACADEMIC.value,
    "benchmark_report": SourceFamily.WEB.value,
    "benchmark_reports": SourceFamily.WEB.value,
    "code_repository": SourceFamily.CODE.value,
    "code_repositories": SourceFamily.CODE.value,
    "github": SourceFamily.CODE.value,
    "repository": SourceFamily.CODE.value,
    "repositories": SourceFamily.CODE.value,
    "source_code": SourceFamily.CODE.value,
    "company_doc": SourceFamily.OFFICIAL_DOC.value,
    "company_docs": SourceFamily.OFFICIAL_DOC.value,
    "government_doc": SourceFamily.OFFICIAL_DOC.value,
    "government_docs": SourceFamily.OFFICIAL_DOC.value,
    "official": SourceFamily.OFFICIAL_DOC.value,
    "official_communication": SourceFamily.OFFICIAL_DOC.value,
    "official_communications": SourceFamily.OFFICIAL_DOC.value,
    "official_document": SourceFamily.OFFICIAL_DOC.value,
    "official_documentation": SourceFamily.OFFICIAL_DOC.value,
    "official_documents": SourceFamily.OFFICIAL_DOC.value,
    "official_docs": SourceFamily.OFFICIAL_DOC.value,
    "official_source": SourceFamily.OFFICIAL_DOC.value,
    "official_sources": SourceFamily.OFFICIAL_DOC.value,
    "regulatory_document": SourceFamily.OFFICIAL_DOC.value,
    "regulatory_documents": SourceFamily.OFFICIAL_DOC.value,
    "local_file": SourceFamily.LOCAL.value,
    "local_files": SourceFamily.LOCAL.value,
    "pdf": SourceFamily.LOCAL.value,
    "pdf_file": SourceFamily.LOCAL.value,
    "pdf_files": SourceFamily.LOCAL.value,
    "uploaded_file": SourceFamily.LOCAL.value,
    "uploaded_files": SourceFamily.LOCAL.value,
    "workspace": SourceFamily.LOCAL.value,
    "workspace_source": SourceFamily.LOCAL.value,
    "workspace_sources": SourceFamily.LOCAL.value,
    "analysis_article": SourceFamily.WEB.value,
    "analysis_articles": SourceFamily.WEB.value,
    "blog": SourceFamily.WEB.value,
    "blogs": SourceFamily.WEB.value,
    "conference_presentation": SourceFamily.WEB.value,
    "conference_presentations": SourceFamily.WEB.value,
    "external_web": SourceFamily.WEB.value,
    "industry_analysis": SourceFamily.WEB.value,
    "industry_report": SourceFamily.WEB.value,
    "industry_reports": SourceFamily.WEB.value,
    "media_report": SourceFamily.WEB.value,
    "media_reports": SourceFamily.WEB.value,
    "news": SourceFamily.WEB.value,
    "news_article": SourceFamily.WEB.value,
    "news_articles": SourceFamily.WEB.value,
    "technical_blog": SourceFamily.WEB.value,
    "technical_blogs": SourceFamily.WEB.value,
    "tech_blog": SourceFamily.WEB.value,
    "tech_blogs": SourceFamily.WEB.value,
    "expert_commentary": SourceFamily.WEB.value,
    "expert_commentaries": SourceFamily.WEB.value,
    "expert_opinion": SourceFamily.WEB.value,
    "expert_opinions": SourceFamily.WEB.value,
    "web_article": SourceFamily.WEB.value,
    "web_articles": SourceFamily.WEB.value,
    "web_search": SourceFamily.WEB.value,
    "web_source": SourceFamily.WEB.value,
    "web_sources": SourceFamily.WEB.value,
}


def normalize_source_family_label(
    value: str,
    *,
    preserve_internal: bool = False,
) -> str | None:
    """Normalize planner/source-policy labels to core retrieval families."""

    normalized = (value or "").strip().lower().replace("-", "_").replace(" ", "_")
    if not normalized:
        return None
    if preserve_internal and normalized == "internal":
        return normalized
    valid = {family.value for family in SourceFamily}
    if normalized in valid:
        return normalized
    return SOURCE_FAMILY_ALIASES.get(normalized)


def normalize_source_family_labels(
    values: list[str] | None,
    *,
    keep_unknown: bool = True,
    preserve_internal: bool = False,
) -> list[str]:
    """Normalize, de-duplicate, and optionally keep unsupported labels."""

    normalized_values: list[str] = []
    for value in values or []:
        cleaned = (value or "").strip().lower().replace("-", "_").replace(" ", "_")
        if not cleaned:
            continue
        normalized = normalize_source_family_label(
            cleaned,
            preserve_internal=preserve_internal,
        )
        if normalized is None and keep_unknown:
            normalized = cleaned
        if normalized is not None and normalized not in normalized_values:
            normalized_values.append(normalized)
    return normalized_values


@dataclass
class RetrievalRequest:
    """Source-aware retrieval request derived from a DAG task."""

    run_id: str
    task_id: str
    coverage_ids: list[str]
    task_type: str
    query: str
    preferred_source_families: list[str]
    max_results_per_family: int
    require_external_sources: bool
    allow_memory_recall: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class RetrievalTrace:
    """Routing trace emitted by the retrieval broker."""

    task_id: str
    task_type: str
    coverage_ids: list[str]
    preferred_source_families: list[str]
    actual_source_families: list[str] = field(default_factory=list)
    fallbacks: list[dict[str, str]] = field(default_factory=list)
    results_by_family: dict[str, int] = field(default_factory=dict)
    provider_by_family: dict[str, str] = field(default_factory=dict)
    provider_attempts_by_family: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    memory_recall: dict[str, Any] | None = None
    retrieval_status: str = "failed"
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class BrokerRetrievalResult:
    """Compatibility result containing existing retrieval output plus v2 trace."""

    retrieval: RetrievalResult
    trace: RetrievalTrace

    def to_dict(self) -> dict[str, Any]:
        return {
            "retrieval": self.retrieval.to_dict(),
            "trace": self.trace.to_dict(),
        }
