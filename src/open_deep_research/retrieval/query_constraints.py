"""Heuristics for preserving user-specified source constraints during retrieval."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from urllib.parse import urlparse

from open_deep_research.evidence.schema import SearchResult
from open_deep_research.retrieval.source_policy import SourceRequirement


@dataclass(frozen=True)
class QueryConstraint:
    """Structured source and routing constraints inferred for one retrieval query."""

    requires_peer_reviewed: bool = False
    requires_journal_only: bool = False
    requires_official_source: bool = False
    requires_recent: bool = False
    requires_code: bool = False
    requires_local_files: bool = False
    allowed_source_families: list[str] = field(default_factory=list)
    blocked_source_families: list[str] = field(default_factory=list)
    time_range: tuple[str, str] | None = None
    language: str | None = None
    domain_hints: list[str] = field(default_factory=list)
    rationale: str | None = None

    def to_dict(self) -> dict[str, object]:
        return asdict(self)

    def to_source_requirement(self) -> SourceRequirement:
        """Convert full-text query constraints into chunk-retrieval constraints."""

        return SourceRequirement(
            allowed_families=list(self.allowed_source_families),
            disallowed_families=list(self.blocked_source_families),
            require_peer_reviewed=bool(
                self.requires_peer_reviewed or self.requires_journal_only
            ),
            require_official=bool(self.requires_official_source),
            require_primary_source=bool(
                self.requires_official_source
                or self.requires_code
                or self.requires_local_files
            ),
            notes=self.rationale,
        )

JOURNAL_ONLY_MARKERS = (
    "only cite",
    "only cites",
    "only citing",
    "only use",
    "journal article",
    "journal articles",
    "peer-reviewed",
    "peer reviewed",
    "academic literature",
    "scholarly literature",
)

JOURNAL_DOMAINS = (
    "annualreviews.org",
    "cambridge.org",
    "degruyterbrill.com",
    "doi.org",
    "emerald.com",
    "frontiersin.org",
    "jstor.org",
    "mdpi.com",
    "nature.com",
    "ncbi.nlm.nih.gov",
    "onlinelibrary.wiley.com",
    "oup.com",
    "oxfordacademic.com",
    "plos.org",
    "pubmed.ncbi.nlm.nih.gov",
    "sagepub.com",
    "sciencedirect.com",
    "springer.com",
    "springeropen.com",
    "tandfonline.com",
    "wiley.com",
)

NON_JOURNAL_DOMAINS = (
    "academia.edu",
    "arxiv.org",
    "brookings.edu",
    "giga-hamburg.de",
    "iedconline.org",
    "ifr.org",
    "imf.org",
    "papers.ssrn.com",
    "researchgate.net",
    "retobuergisser.com",
    "scitepress.org",
    "suerf.org",
)

RECENT_MARKERS = (
    "latest",
    "recent",
    "newly released",
    "current",
    "this year",
    "2025",
    "2026",
)

OFFICIAL_SOURCE_MARKERS = (
    "official",
    "official documentation",
    "docs",
    "specification",
    "protocol",
    "standard",
    "vendor documentation",
)

CODE_SOURCE_MARKERS = (
    "github",
    "repository",
    "repo",
    "source code",
    "sdk",
    "api reference",
)

LOCAL_FILE_MARKERS = (
    "local file",
    "uploaded file",
    "attached file",
    "my documents",
    "project files",
)


def infer_query_constraint(
    *,
    query: str,
    task_text: str = "",
    language: str | None = None,
) -> QueryConstraint:
    """Infer a conservative QueryConstraint from user/task wording."""

    combined = " ".join([task_text or "", query or ""]).lower()
    requires_journal_only = requires_peer_reviewed_journal_sources(combined)
    requires_peer_reviewed = requires_journal_only or (
        "peer-reviewed" in combined or "peer reviewed" in combined
    )
    requires_official_source = any(marker in combined for marker in OFFICIAL_SOURCE_MARKERS)
    requires_code = any(marker in combined for marker in CODE_SOURCE_MARKERS)
    requires_local_files = any(marker in combined for marker in LOCAL_FILE_MARKERS)
    requires_recent = any(marker in combined for marker in RECENT_MARKERS)

    allowed_source_families: list[str] = []
    if requires_journal_only:
        allowed_source_families.append("peer_reviewed_journal")
    elif requires_peer_reviewed:
        allowed_source_families.extend(["peer_reviewed_journal", "academic_preprint"])
    if requires_official_source:
        allowed_source_families.extend(["official_doc", "company_doc"])
    if requires_code:
        allowed_source_families.append("code")
    if requires_local_files:
        allowed_source_families.append("local")

    rationale_parts: list[str] = []
    if requires_journal_only:
        rationale_parts.append("Task wording requires journal-only academic sources.")
    elif requires_peer_reviewed:
        rationale_parts.append("Task wording requests peer-reviewed sources.")
    if requires_official_source:
        rationale_parts.append("Task wording requests official/protocol documentation.")
    if requires_code:
        rationale_parts.append("Task wording requests code or repository evidence.")
    if requires_local_files:
        rationale_parts.append("Task wording requests local/project file evidence.")
    if requires_recent:
        rationale_parts.append("Task wording emphasizes recency.")

    return QueryConstraint(
        requires_peer_reviewed=requires_peer_reviewed,
        requires_journal_only=requires_journal_only,
        requires_official_source=requires_official_source,
        requires_recent=requires_recent,
        requires_code=requires_code,
        requires_local_files=requires_local_files,
        allowed_source_families=list(dict.fromkeys(allowed_source_families)),
        blocked_source_families=["low_quality_web", "content_farm"]
        if allowed_source_families
        else [],
        language=language,
        rationale=" ".join(rationale_parts) or None,
    )


def requires_peer_reviewed_journal_sources(text: str) -> bool:
    """Return whether the task text contains a strict academic-source constraint."""

    normalized = text.lower()
    return (
        ("journal article" in normalized or "journal articles" in normalized)
        and any(marker in normalized for marker in JOURNAL_ONLY_MARKERS)
    ) or ("peer-reviewed" in normalized and "journal" in normalized)


def augment_query_for_source_constraints(query: str, task_text: str) -> str:
    """Append concise academic-source hints when a task has a journal-only constraint."""

    if not requires_peer_reviewed_journal_sources(task_text):
        return query
    hints = "peer-reviewed journal article DOI English-language academic journal"
    if hints.lower() in query.lower():
        return query
    return f"{query} {hints}".strip()


def filter_results_for_source_constraints(
    *,
    results: list[SearchResult],
    task_text: str,
) -> tuple[list[SearchResult], dict[str, object]]:
    """Prefer results compatible with strict journal-only citation constraints."""

    if not requires_peer_reviewed_journal_sources(task_text):
        return results, {
            "source_constraint": "none",
            "source_constraint_filter_applied": False,
            "source_constraint_filtered_count": 0,
            "source_constraint_rejected_candidates": [],
        }

    filtered: list[SearchResult] = []
    rejected: list[dict[str, object]] = []
    for result in results:
        if is_likely_journal_article(result):
            filtered.append(result)
            continue
        rejected.append(_rejected_candidate_trace(result))
    return (
        filtered,
        {
            "source_constraint": "peer_reviewed_journal_articles",
            "source_constraint_filter_applied": True,
            "source_constraint_filtered_count": len(results) - len(filtered),
            "source_constraint_no_compliant_results": not bool(filtered),
            "source_constraint_rejected_candidates": rejected,
        },
    )


def is_likely_journal_article(result: SearchResult) -> bool:
    """Best-effort classifier for journal-like search results."""

    url = result.url or ""
    hostname = urlparse(url).netloc.lower()
    text = " ".join([result.title or "", result.snippet or "", url]).lower()
    if any(domain in hostname for domain in NON_JOURNAL_DOMAINS):
        return False
    if any(domain in hostname for domain in JOURNAL_DOMAINS):
        return True
    if "doi" in text and any(marker in text for marker in ("journal", "article")):
        return True
    return False


def _rejected_candidate_trace(result: SearchResult) -> dict[str, object]:
    url = result.url or ""
    hostname = urlparse(url).netloc.lower()
    raw = result.raw if isinstance(result.raw, dict) else {}
    if any(domain in hostname for domain in NON_JOURNAL_DOMAINS):
        reason = "non_journal_domain"
    else:
        reason = "not_peer_reviewed_journal_article"
    return {
        "title": result.title,
        "url": result.url,
        "provider": result.provider,
        "source_family": raw.get("source_family")
        or raw.get("source_family_hint")
        or "unknown",
        "rejection_reason": reason,
    }
