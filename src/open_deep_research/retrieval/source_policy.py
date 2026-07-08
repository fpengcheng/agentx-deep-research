"""Source-family policy for DAG task types and chunk-level RAG constraints."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from pathlib import Path

try:
    import yaml
except ImportError:  # pragma: no cover - exercised only in minimal installs.
    yaml = None
from pydantic import BaseModel, Field

from open_deep_research.evidence.document_models import DocumentRecord
from open_deep_research.retrieval.schemas import (
    SourceFamily,
    normalize_source_family_label,
)

SOURCE_POLICY: dict[str, list[str]] = {
    "research": [SourceFamily.WEB.value],
    "analysis": [SourceFamily.WEB.value],
    "background_research": [SourceFamily.WEB.value],
    "literature_review": [
        SourceFamily.ACADEMIC.value,
        SourceFamily.WEB.value,
    ],
    "technical_comparison": [
        SourceFamily.ACADEMIC.value,
        SourceFamily.WEB.value,
    ],
    "official_doc_analysis": [
        SourceFamily.OFFICIAL_DOC.value,
        SourceFamily.WEB.value,
    ],
    "code_or_repo_analysis": [
        SourceFamily.CODE.value,
        SourceFamily.OFFICIAL_DOC.value,
        SourceFamily.WEB.value,
    ],
    "policy_or_industry_analysis": [
        SourceFamily.OFFICIAL_DOC.value,
        SourceFamily.WEB.value,
        SourceFamily.ACADEMIC.value,
    ],
    "benchmark_analysis": [
        SourceFamily.ACADEMIC.value,
        SourceFamily.WEB.value,
    ],
    "gap_repair": [
        SourceFamily.ACADEMIC.value,
        SourceFamily.WEB.value,
        SourceFamily.MCP.value,
    ],
}

FULLTEXT_SOURCE_FAMILIES = {
    "web",
    "news",
    "academic_preprint",
    "peer_reviewed_journal",
    "official_doc",
    "company_doc",
    "code",
    "local",
    "local_file",
    "unknown",
}

OFFICIAL_SOURCE_FAMILIES = {"official_doc", "company_doc"}
ACADEMIC_SOURCE_FAMILIES = {"academic_preprint", "peer_reviewed_journal"}
PRIMARY_SOURCE_FAMILIES = {"official_doc", "company_doc", "code", "local"}


@dataclass(frozen=True)
class SourcePolicyConfig:
    """YAML-backed source policy used for provider routing and trace metadata."""

    name: str
    allowed_source_families: list[str] = field(default_factory=list)
    blocked_source_families: list[str] = field(default_factory=list)
    min_source_constraint_score: float = 0.0
    fallback_policy: dict[str, object] = field(default_factory=dict)

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


def default_source_policy_dir() -> Path:
    """Return the repository-local source policy directory."""

    return Path(__file__).resolve().parents[3] / "configs" / "source_policies"


def load_source_policy(path: str | Path) -> SourcePolicyConfig:
    """Load one source policy YAML file."""

    payload = _load_policy_payload(Path(path))
    if not isinstance(payload, dict):
        raise ValueError(f"Source policy must be a mapping: {path}")
    name = str(payload.get("name") or Path(path).stem)
    return SourcePolicyConfig(
        name=name,
        allowed_source_families=[
            str(item) for item in payload.get("allowed_source_families", []) or []
        ],
        blocked_source_families=[
            str(item) for item in payload.get("blocked_source_families", []) or []
        ],
        min_source_constraint_score=float(
            payload.get("min_source_constraint_score") or 0.0
        ),
        fallback_policy=dict(payload.get("fallback_policy") or {}),
    )


def load_named_source_policy(
    name: str,
    *,
    policy_dir: str | Path | None = None,
) -> SourcePolicyConfig:
    """Load a named policy from configs/source_policies."""

    base_dir = Path(policy_dir) if policy_dir is not None else default_source_policy_dir()
    path = base_dir / f"{name}.yaml"
    if not path.exists():
        raise FileNotFoundError(f"Source policy not found: {path}")
    return load_source_policy(path)


def _load_policy_payload(path: Path) -> dict[str, object]:
    text = path.read_text(encoding="utf-8")
    if yaml is not None:
        payload = yaml.safe_load(text) or {}
        if not isinstance(payload, dict):
            raise ValueError(f"Source policy must be a mapping: {path}")
        return payload
    return _parse_simple_policy_yaml(text)


def _parse_simple_policy_yaml(text: str) -> dict[str, object]:
    payload: dict[str, object] = {}
    current_key: str | None = None
    for raw_line in text.splitlines():
        line = raw_line.split("#", 1)[0].rstrip()
        if not line.strip():
            continue
        if not line.startswith(" "):
            key, _, value = line.partition(":")
            current_key = key.strip()
            payload[current_key] = _parse_policy_scalar(value.strip()) if value.strip() else []
            continue
        if current_key is None:
            continue
        stripped = line.strip()
        if stripped.startswith("- "):
            if not isinstance(payload.get(current_key), list):
                payload[current_key] = []
            payload[current_key].append(stripped[2:].strip())  # type: ignore[union-attr]
            continue
        key, _, value = stripped.partition(":")
        if not isinstance(payload.get(current_key), dict):
            payload[current_key] = {}
        payload[current_key][key.strip()] = _parse_policy_scalar(value.strip())  # type: ignore[index]
    return payload


def _parse_policy_scalar(value: str) -> object:
    if value.lower() == "true":
        return True
    if value.lower() == "false":
        return False
    try:
        return float(value) if "." in value else int(value)
    except ValueError:
        return value


class SourceRequirement(BaseModel):
    """Hard and soft source constraints for chunk-level retrieval."""

    allowed_families: list[str] = Field(default_factory=list)
    preferred_families: list[str] = Field(default_factory=list)
    disallowed_families: list[str] = Field(default_factory=list)
    require_peer_reviewed: bool = False
    require_official: bool = False
    require_primary_source: bool = False
    min_publication_year: int | None = None
    max_age_years: int | None = None
    citation_safe_only: bool = False
    min_source_quality: float | None = None
    allowed_domains: list[str] = Field(default_factory=list)
    denied_domains: list[str] = Field(default_factory=list)
    allowed_languages: list[str] = Field(default_factory=list)
    notes: str | None = None

    def normalized_allowed_families(self) -> list[str]:
        families = [_normalize_fulltext_family(family) for family in self.allowed_families]
        families = [family for family in families if family]
        if self.require_peer_reviewed and "peer_reviewed_journal" not in families:
            families.append("peer_reviewed_journal")
        if self.require_official:
            for family in OFFICIAL_SOURCE_FAMILIES:
                if family not in families:
                    families.append(family)
        if self.require_primary_source:
            for family in PRIMARY_SOURCE_FAMILIES:
                if family not in families:
                    families.append(family)
        return families


def _normalize_fulltext_family(value: str | None) -> str | None:
    normalized = (value or "").strip().lower()
    if normalized == "local_file":
        normalized = "local"
    return normalized if normalized in FULLTEXT_SOURCE_FAMILIES else None


def allowed_source_families(requirement: SourceRequirement | None) -> list[str] | None:
    """Return source-family prefilter values implied by a requirement."""

    if requirement is None:
        return None
    allowed = requirement.normalized_allowed_families()
    disallowed = {
        family
        for family in (_normalize_fulltext_family(item) for item in requirement.disallowed_families)
        if family
    }
    return [family for family in allowed if family not in disallowed] or None


def document_matches_source_requirement(
    document: DocumentRecord,
    requirement: SourceRequirement | None,
) -> bool:
    """Apply hard source requirements before chunks can enter retrieval/writer context."""

    return not document_source_filter_reasons(document, requirement)


def document_source_filter_reasons(
    document: DocumentRecord,
    requirement: SourceRequirement | None,
) -> list[str]:
    """Return source-compliance rejection reasons for retrieval traces."""

    if requirement is None:
        return []

    reasons: list[str] = []
    source_family = _normalize_fulltext_family(document.source_family) or "unknown"
    disallowed = {
        family
        for family in (_normalize_fulltext_family(item) for item in requirement.disallowed_families)
        if family
    }
    if source_family in disallowed:
        reasons.append("source_family_disallowed")

    allowed = set(requirement.normalized_allowed_families())
    if allowed and source_family not in allowed:
        reasons.append("source_family_not_allowed")
    if requirement.require_peer_reviewed and source_family != "peer_reviewed_journal":
        reasons.append("peer_reviewed_required")
    if requirement.require_official and source_family not in OFFICIAL_SOURCE_FAMILIES:
        reasons.append("official_source_required")
    if requirement.require_primary_source and source_family not in PRIMARY_SOURCE_FAMILIES:
        reasons.append("primary_source_required")
    if requirement.min_publication_year is not None:
        year = _publication_year(document.published_at)
        if year is None or year < requirement.min_publication_year:
            reasons.append("publication_year_too_old")
    if requirement.citation_safe_only and not document_citation_safe(document):
        reasons.append("citation_safe_required")
    if requirement.min_source_quality is not None:
        if document_source_quality_score(document) < requirement.min_source_quality:
            reasons.append("source_quality_too_low")
    allowed_domains = {_normalize_domain(item) for item in requirement.allowed_domains}
    allowed_domains.discard("")
    denied_domains = {_normalize_domain(item) for item in requirement.denied_domains}
    denied_domains.discard("")
    document_domain = _normalize_domain(document.domain or document.canonical_url or document.original_url)
    if allowed_domains and not _domain_matches(document_domain, allowed_domains):
        reasons.append("domain_not_allowed")
    if denied_domains and _domain_matches(document_domain, denied_domains):
        reasons.append("domain_denied")
    allowed_languages = {_normalize_language(item) for item in requirement.allowed_languages}
    allowed_languages.discard("")
    if allowed_languages:
        document_language = _normalize_language(document.language)
        if not document_language or document_language not in allowed_languages:
            reasons.append("language_not_allowed")
    return reasons


def source_requirement_score(
    document: DocumentRecord,
    requirement: SourceRequirement | None,
) -> float:
    """Return a deterministic compliance score for chunk ranking and traces."""

    if requirement is None:
        return 1.0
    if document_source_filter_reasons(document, requirement):
        return 0.0
    source_family = _normalize_fulltext_family(document.source_family) or "unknown"
    preferred = {
        family
        for family in (_normalize_fulltext_family(item) for item in requirement.preferred_families)
        if family
    }
    if preferred and source_family in preferred:
        return 1.0
    if requirement.allowed_families or requirement.require_peer_reviewed or requirement.require_official:
        return 0.8
    return 1.0


def document_citation_safe(document: DocumentRecord) -> bool:
    """Return the source-level citation-safe flag with metadata fallback."""

    if document.citation_safe:
        return True
    metadata_value = document.metadata.get("citation_safe")
    if isinstance(metadata_value, bool):
        return metadata_value
    if isinstance(metadata_value, str):
        return metadata_value.strip().lower() in {"1", "true", "yes", "y"}
    return False


def document_source_quality_score(document: DocumentRecord) -> float:
    """Return deterministic source-quality score for filtering and ranking."""

    if document.credibility_score > 0:
        return _clamp(document.credibility_score)
    tier = (document.source_quality_tier or document.metadata.get("source_quality_tier") or "").strip().lower()
    tier_scores = {
        "primary": 0.9,
        "high": 0.85,
        "medium": 0.65,
        "low": 0.35,
        "unsafe": 0.0,
    }
    if tier in tier_scores:
        return tier_scores[tier]
    family_scores = {
        "peer_reviewed_journal": 0.9,
        "official_doc": 0.85,
        "academic_preprint": 0.78,
        "company_doc": 0.72,
        "code": 0.68,
        "news": 0.55,
        "web": 0.5,
        "local": 0.5,
        "unknown": 0.3,
    }
    return family_scores.get(document.source_family, 0.3)


def _normalize_domain(value: str | None) -> str:
    normalized = (value or "").strip().lower()
    if not normalized:
        return ""
    if "://" in normalized:
        from urllib.parse import urlsplit

        normalized = urlsplit(normalized).netloc
    return normalized.removeprefix("www.")


def _domain_matches(domain: str, patterns: set[str]) -> bool:
    if not domain:
        return False
    for pattern in patterns:
        if domain == pattern or domain.endswith(f".{pattern}"):
            return True
    return False


def _normalize_language(value: str | None) -> str:
    return (value or "").strip().lower().split("-", 1)[0]


def _clamp(value: float) -> float:
    return max(0.0, min(1.0, float(value)))


def _publication_year(value: str | None) -> int | None:
    if not value:
        return None
    for token in value.replace("/", "-").split("-"):
        if len(token) == 4 and token.isdigit():
            return int(token)
    return None


def normalize_source_family(value: str) -> str | None:
    """Return a valid source family value, or None for unsupported input."""

    return normalize_source_family_label(value)


def choose_source_families(
    *,
    task_type: str,
    preferred_source_families: list[str] | None = None,
) -> list[str]:
    """Choose ordered source families from task preference and policy fallback."""

    chosen: list[str] = []
    for family in preferred_source_families or []:
        normalized = normalize_source_family(family)
        if normalized and normalized not in chosen:
            chosen.append(normalized)

    for family in SOURCE_POLICY.get(task_type, [SourceFamily.WEB.value]):
        if family not in chosen:
            chosen.append(family)

    return chosen or [SourceFamily.WEB.value]
