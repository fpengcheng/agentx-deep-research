"""Candidate document providers for the full-text RAG ingestion path."""

from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import urlparse

from langchain_core.runnables import RunnableConfig

from open_deep_research.evidence.schema import SearchResult
from open_deep_research.evidence.search_provider import make_search_provider
from open_deep_research.retrieval.providers.base import SearchResultCandidate
from open_deep_research.retrieval.query_constraints import (
    JOURNAL_DOMAINS,
    QueryConstraint,
    requires_peer_reviewed_journal_sources,
)

PREPRINT_DOMAINS = (
    "arxiv.org",
    "biorxiv.org",
    "medrxiv.org",
    "openreview.net",
    "papers.ssrn.com",
)

OFFICIAL_DOMAINS = (
    ".gov",
    ".edu",
    ".int",
    "who.int",
    "oecd.org",
    "un.org",
    "worldbank.org",
    "europa.eu",
)

CODE_DOMAINS = (
    "github.com",
    "raw.githubusercontent.com",
    "gitlab.com",
    "bitbucket.org",
)


@dataclass
class SearchProviderCandidateAdapter:
    """Wrap an existing SearchProvider and expose candidate-document results."""

    name: str
    provider_name: str
    source_family: str
    config: RunnableConfig | None = None
    query_suffix: str = ""

    async def search_candidates(
        self,
        query: str,
        *,
        max_results: int = 5,
        source_family: str | None = None,
        constraints: dict | None = None,
    ) -> list[SearchResultCandidate]:
        del constraints
        provider = make_search_provider(self.provider_name, config=self.config)
        provider_query = self._query(query)
        response = await provider.search(provider_query, max_results=max_results)
        results = [
            SearchResult(
                title=r.title, url=r.url, snippet=r.snippet or "",
                provider=r.provider, score=r.score or 0.0, raw=r.raw or {},
            )
            for r in response
        ]
        requested_family = source_family or self.source_family
        return [
            search_result_to_candidate(result, source_family=requested_family)
            for result in results
        ]

    def _query(self, query: str) -> str:
        if not self.query_suffix:
            return query
        if self.query_suffix.lower() in query.lower():
            return query
        return f"{query} {self.query_suffix}".strip()


class WebCandidateProvider(SearchProviderCandidateAdapter):
    """General web candidate provider."""

    def __init__(self, *, provider_name: str, config: RunnableConfig | None = None) -> None:
        super().__init__(
            name=f"{provider_name}_web_candidates",
            provider_name=provider_name,
            source_family="web",
            config=config,
        )


class AcademicCandidateProvider(SearchProviderCandidateAdapter):
    """Academic candidate provider with conservative journal/preprint labeling."""

    def __init__(self, *, provider_name: str, config: RunnableConfig | None = None) -> None:
        super().__init__(
            name=f"{provider_name}_academic_candidates",
            provider_name=provider_name,
            source_family="academic_preprint",
            config=config,
            query_suffix="academic paper DOI journal",
        )


class OfficialDocCandidateProvider(SearchProviderCandidateAdapter):
    """Official-document candidate provider using domain/query hints."""

    def __init__(self, *, provider_name: str, config: RunnableConfig | None = None) -> None:
        super().__init__(
            name=f"{provider_name}_official_doc_candidates",
            provider_name=provider_name,
            source_family="official_doc",
            config=config,
            query_suffix="official report site:.gov OR site:.edu OR site:.int",
        )


class CodeCandidateProvider(SearchProviderCandidateAdapter):
    """Code/repository candidate provider using repository search hints."""

    def __init__(self, *, provider_name: str, config: RunnableConfig | None = None) -> None:
        super().__init__(
            name=f"{provider_name}_code_candidates",
            provider_name=provider_name,
            source_family="code",
            config=config,
            query_suffix="site:github.com OR site:gitlab.com repository source code",
        )


def search_result_to_candidate(
    result: SearchResult,
    *,
    source_family: str = "web",
) -> SearchResultCandidate:
    """Convert a normalized search result into a full-text ingestion candidate."""

    metadata = dict(result.raw or {})
    raw_content = None
    raw_content_value = metadata.get("raw_content") or metadata.get("content")
    raw_content_is_fulltext = any(
        bool(metadata.get(key))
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
    inferred_family = infer_source_family(
        url=result.url,
        title=result.title,
        snippet=result.snippet,
        requested_source_family=source_family,
    )
    metadata["source_family_hint"] = inferred_family
    return SearchResultCandidate(
        title=result.title,
        url=result.url,
        snippet=result.snippet,
        provider=result.provider,
        source_family_hint=inferred_family,
        raw_content=raw_content,
        metadata=metadata,
    )


def infer_source_family(
    *,
    url: str,
    title: str | None = None,
    snippet: str | None = None,
    requested_source_family: str = "web",
) -> str:
    """Infer source family without overstating academic or official status."""

    host = urlparse(url or "").netloc.lower()
    text = " ".join([title or "", snippet or "", url or ""]).lower()
    if any(domain in host for domain in CODE_DOMAINS):
        return "code"
    if any(domain in host for domain in PREPRINT_DOMAINS):
        return "academic_preprint"
    if any(domain in host for domain in JOURNAL_DOMAINS):
        return "peer_reviewed_journal"
    if "doi" in text and "journal" in text:
        return "peer_reviewed_journal"
    if any(domain in host for domain in OFFICIAL_DOMAINS):
        return "official_doc"
    if requested_source_family == "official_doc":
        return "official_doc"
    if requested_source_family in {"academic", "academic_preprint", "peer_reviewed_journal"}:
        return "academic_preprint"
    if requested_source_family == "local_file":
        return "local"
    if requested_source_family in {"code", "local", "news", "company_doc"}:
        return requested_source_family
    return "web"


def make_candidate_search_provider(
    *,
    source_family: str,
    provider_name: str,
    config: RunnableConfig | None = None,
) -> SearchProviderCandidateAdapter:
    """Create a full-text candidate provider for a requested source family."""

    normalized = (source_family or "web").strip().lower()
    if normalized in {"academic", "academic_preprint", "peer_reviewed_journal"}:
        return AcademicCandidateProvider(provider_name=provider_name, config=config)
    if normalized in {"official_doc", "company_doc"}:
        return OfficialDocCandidateProvider(provider_name=provider_name, config=config)
    if normalized == "code":
        return CodeCandidateProvider(provider_name=provider_name, config=config)
    return WebCandidateProvider(provider_name=provider_name, config=config)


def select_candidate_source_family(
    *,
    preferred_source_families: list[str] | None = None,
    retrieval_broker_trace: dict | None = None,
    task_source_text: str = "",
    query_constraint: QueryConstraint | dict | None = None,
    fallback: str = "web",
) -> str:
    """Choose the source family used by full-text candidate retrieval."""

    if requires_peer_reviewed_journal_sources(task_source_text):
        return "peer_reviewed_journal"
    constrained_family = _source_family_from_query_constraint(query_constraint)
    if constrained_family is not None:
        return constrained_family
    for family in preferred_source_families or []:
        normalized = _normalize_candidate_family(family)
        if normalized:
            return normalized
    if retrieval_broker_trace:
        for family in retrieval_broker_trace.get("preferred_source_families") or []:
            normalized = _normalize_candidate_family(str(family))
            if normalized and normalized not in {"memory", "mcp", "local"}:
                return normalized
        for family in retrieval_broker_trace.get("actual_source_families") or []:
            normalized = _normalize_candidate_family(str(family))
            if normalized and normalized not in {"memory", "mcp", "local"}:
                return normalized
    return _normalize_candidate_family(fallback) or "web"


def _source_family_from_query_constraint(
    query_constraint: QueryConstraint | dict | None,
) -> str | None:
    if query_constraint is None:
        return None
    payload = (
        query_constraint.to_dict()
        if isinstance(query_constraint, QueryConstraint)
        else query_constraint
    )
    if not isinstance(payload, dict):
        return None
    allowed = [
        _normalize_candidate_family(str(family))
        for family in payload.get("allowed_source_families") or []
    ]
    allowed = [family for family in allowed if family]
    if payload.get("requires_journal_only") or payload.get("requires_peer_reviewed"):
        if "peer_reviewed_journal" in allowed:
            return "peer_reviewed_journal"
        return "peer_reviewed_journal"
    if payload.get("requires_official_source"):
        for family in ("official_doc", "company_doc"):
            if family in allowed:
                return family
        return "official_doc"
    if payload.get("requires_code"):
        return "code"
    if payload.get("requires_local_files"):
        return "local"
    return allowed[0] if allowed else None


def _normalize_candidate_family(value: str | None) -> str | None:
    normalized = (value or "").strip().lower()
    if normalized in {"academic", "academic_preprint", "peer_reviewed_journal"}:
        return normalized
    if normalized in {"official_doc", "company_doc", "code", "web", "news"}:
        return normalized
    if normalized == "local_file":
        return "local"
    if normalized in {"memory", "mcp", "local"}:
        return normalized
    return None
