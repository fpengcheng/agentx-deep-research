"""Build compact evidence packs for coverage-aware final writing."""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from open_deep_research.evidence.citation_contract import (
    citation_rejection_reason,
    get_child_chunk_ids,
    should_cite_chunk,
)
from open_deep_research.retrieval.structured_evidence import (
    build_structured_evidence_summary,
    has_structured_evidence,
    render_structured_evidence,
)

_QUALITY_RANK = {
    "none": 0,
    "low": 1,
    "medium": 2,
    "high": 3,
}

_HIGH_VALUE_PATTERN = re.compile(
    r"\b("
    r"\d{4}|%|percent|dataset|database|benchmark|metric|paper|study|"
    r"evaluation|accuracy|precision|recall|auc|f1|trial|deployment|"
    r"industrial|timeline|limitation|challenge|risk|database|数据|"
    r"论文|指标|评测|产业|时间线|局限|挑战"
    r")\b",
    re.IGNORECASE,
)


@dataclass(slots=True)
class EvidenceSnippet:
    """A writer-safe evidence excerpt selected for one coverage item."""

    evidence_id: str
    title: str
    source_url: str | None
    source_family: str
    evidence_quality: str
    excerpt: str
    why_relevant: str
    supports: str
    chunk_id: str | None = None
    parent_chunk_id: str | None = None
    parent_context: str | None = None
    citation_anchor: dict[str, Any] | None = None
    citation_safe: bool | None = None
    source_quality_tier: str | None = None
    support_status: str = "unreviewed"
    supported_claims: list[str] | None = None
    citation_chunk_id: str | None = None
    citation_resolution: str | None = None
    citation_rejected_reason: str | None = None
    structured_evidence: dict[str, Any] | None = None
    structured_evidence_text: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class CoverageEvidencePack:
    """Coverage-level evidence packet passed to the final writer."""

    coverage_id: str
    coverage_description: str
    coverage_status: str
    coverage_priority: str | None
    coverage_depth_score: float | None
    top_evidence: list[EvidenceSnippet]
    source_diversity: dict[str, int]
    evidence_coverage: dict[str, Any]
    high_value_excerpts: list[str]
    missing_details: list[str]
    writer_instruction: str

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["top_evidence"] = [
            evidence.to_dict() for evidence in self.top_evidence
        ]
        return payload


def build_coverage_evidence_packs(
    *,
    coverage_trace: dict[str, Any],
    evidence_rows: list[dict[str, Any]],
    per_coverage_limit: int = 5,
    excerpt_chars: int = 700,
) -> list[CoverageEvidencePack]:
    """Build one compact evidence pack per coverage item."""

    evidence_by_id = _index_evidence_rows(evidence_rows)
    packs: list[CoverageEvidencePack] = []

    for item in coverage_trace.get("items", []):
        coverage_id = str(item.get("coverage_id") or "").strip()
        if not coverage_id:
            continue

        description = str(item.get("description") or "").strip()
        status = str(item.get("status") or "unknown").strip().lower()
        top_evidence = _select_evidence_for_item(
            item=item,
            coverage_id=coverage_id,
            description=description,
            evidence_by_id=evidence_by_id,
            per_coverage_limit=per_coverage_limit,
            excerpt_chars=excerpt_chars,
        )
        source_diversity = _count_source_diversity(top_evidence)
        evidence_coverage = _evidence_coverage_summary(top_evidence)
        depth_score = _score_depth(status, top_evidence, source_diversity)
        missing_details = _missing_details(item, top_evidence, status)
        high_value_excerpts = _high_value_excerpts(top_evidence)
        packs.append(
            CoverageEvidencePack(
                coverage_id=coverage_id,
                coverage_description=description,
                coverage_status=status,
                coverage_priority=str(item.get("priority") or "").strip() or None,
                coverage_depth_score=depth_score,
                top_evidence=top_evidence,
                source_diversity=source_diversity,
                evidence_coverage=evidence_coverage,
                high_value_excerpts=high_value_excerpts,
                missing_details=missing_details,
                writer_instruction=_writer_instruction(
                    status=status,
                    depth_score=depth_score,
                    has_evidence=bool(top_evidence),
                ),
            )
        )
    return packs


def write_coverage_evidence_pack(
    packs: list[CoverageEvidencePack] | list[dict[str, Any]],
    output_path: str | Path,
) -> Path:
    """Persist coverage evidence packs as JSON."""

    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = [
        pack.to_dict() if isinstance(pack, CoverageEvidencePack) else pack
        for pack in packs
    ]
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def _index_evidence_rows(
    evidence_rows: list[dict[str, Any]],
) -> dict[str, dict[str, Any]]:
    evidence_by_id: dict[str, dict[str, Any]] = {}
    for row in evidence_rows:
        evidence_id = row.get("id") or row.get("evidence_id")
        if evidence_id is None:
            continue
        raw_id = str(evidence_id).strip()
        normalized_id = raw_id if raw_id.startswith("E") else f"E{raw_id}"
        evidence_by_id[raw_id] = row
        evidence_by_id[normalized_id] = row
    return evidence_by_id


def _select_evidence_for_item(
    *,
    item: dict[str, Any],
    coverage_id: str,
    description: str,
    evidence_by_id: dict[str, dict[str, Any]],
    per_coverage_limit: int,
    excerpt_chars: int,
) -> list[EvidenceSnippet]:
    selected: list[EvidenceSnippet] = []
    seen_keys: set[str] = set()
    seen_excerpt_fingerprints: set[str] = set()

    for evidence_id in item.get("evidence_ids", []):
        row = evidence_by_id.get(str(evidence_id).strip())
        if row is None:
            continue
        if not _selected_for_writer(row):
            continue
        quality = str(row.get("evidence_quality") or "").strip().lower()
        if _QUALITY_RANK.get(quality, 0) < _QUALITY_RANK["medium"]:
            continue

        title = str(row.get("title") or "Source").strip()
        source_url = str(row.get("source_url") or "").strip() or None
        dedupe_key = f"{_normalize(source_url or '')}|{_normalize(title)}"
        text = str(row.get("chunk_text") or row.get("summary") or "").strip()
        excerpt = _compact_snippet(text, excerpt_chars)
        excerpt_fingerprint = _excerpt_fingerprint(excerpt)
        if dedupe_key in seen_keys or excerpt_fingerprint in seen_excerpt_fingerprints:
            continue

        seen_keys.add(dedupe_key)
        if excerpt_fingerprint:
            seen_excerpt_fingerprints.add(excerpt_fingerprint)

        resolved = _resolve_writer_safe_evidence(
            row=row,
            evidence_id=evidence_id,
            title=title,
            source_url=source_url,
            quality=quality,
            excerpt=excerpt,
            supports=description,
            coverage_id=coverage_id,
        )
        if resolved is None:
            continue
        selected.append(resolved)
        if len(selected) >= per_coverage_limit:
            break

    return selected


def _selected_for_writer(row: dict[str, Any]) -> bool:
    value = row.get("selected_for_writer")
    if value is None:
        metadata = row.get("metadata")
        if isinstance(metadata, dict):
            value = metadata.get("selected_for_writer")
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes", "y"}
    return bool(value)


def _source_family(row: dict[str, Any]) -> str:
    metadata = row.get("metadata")
    if isinstance(metadata, dict) and metadata.get("source_family"):
        return str(metadata["source_family"]).strip()
    return str(row.get("source_family") or row.get("search_provider") or "unknown").strip()


def _chunk_id(row: dict[str, Any]) -> str | None:
    return _metadata_value(row, "chunk_id")


def _resolve_writer_safe_evidence(
    *,
    row: dict[str, Any],
    evidence_id: Any,
    title: str,
    source_url: str | None,
    quality: str,
    excerpt: str,
    supports: str,
    coverage_id: str,
) -> EvidenceSnippet | None:
    chunk_id = _chunk_id(row)
    parent_chunk_id = _metadata_value(row, "parent_chunk_id")
    parent_context = _metadata_value(row, "parent_context")
    citation_chunk_id = chunk_id
    citation_resolution = "direct"
    citation_rejected_reason: str | None = None

    if not should_cite_chunk(row):
        child_chunk_ids = get_child_chunk_ids(row)
        if child_chunk_ids:
            citation_chunk_id = child_chunk_ids[0]
            citation_resolution = "parent_to_child"
            if not parent_chunk_id:
                parent_chunk_id = chunk_id
        else:
            citation_rejected_reason = (
                citation_rejection_reason(row) or "no_citable_child"
            )
            return None

    citation_anchor = _citation_anchor(row)
    if citation_anchor and citation_chunk_id:
        citation_anchor = {**citation_anchor, "chunk_id": citation_chunk_id}
    structured_evidence = _structured_evidence(row)
    structured_evidence_text = _structured_evidence_text(row)

    return EvidenceSnippet(
        evidence_id=_display_evidence_id(evidence_id),
        title=title,
        source_url=source_url,
        source_family=_source_family(row),
        evidence_quality=quality,
        excerpt=excerpt,
        why_relevant=f"Selected writer evidence linked to {coverage_id}.",
        supports=supports,
        chunk_id=citation_chunk_id,
        parent_chunk_id=parent_chunk_id,
        parent_context=parent_context,
        citation_anchor=citation_anchor,
        citation_safe=_metadata_bool(row, "citation_safe"),
        source_quality_tier=_metadata_value(row, "source_quality_tier"),
        support_status=_support_status(row),
        supported_claims=_supported_claims(row),
        citation_chunk_id=citation_chunk_id,
        citation_resolution=citation_resolution,
        citation_rejected_reason=citation_rejected_reason,
        structured_evidence=structured_evidence,
        structured_evidence_text=structured_evidence_text,
    )


def _structured_evidence(row: dict[str, Any]) -> dict[str, Any] | None:
    metadata = row.get("metadata")
    if not isinstance(metadata, dict) or not has_structured_evidence(metadata):
        return None
    summary = build_structured_evidence_summary(metadata)
    return summary or None


def _structured_evidence_text(row: dict[str, Any]) -> str | None:
    metadata = row.get("metadata")
    if not isinstance(metadata, dict):
        return None
    rendered = render_structured_evidence(metadata, max_chars=1200)
    return rendered or None


def _metadata_value(row: dict[str, Any], key: str) -> str | None:
    metadata = row.get("metadata")
    if isinstance(metadata, dict) and metadata.get(key):
        return str(metadata[key]).strip()
    if row.get(key):
        return str(row[key]).strip()
    return None


def _metadata_bool(row: dict[str, Any], key: str) -> bool | None:
    metadata = row.get("metadata")
    if isinstance(metadata, dict) and key in metadata:
        value = metadata.get(key)
    elif key in row:
        value = row.get(key)
    else:
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes", "y"}
    return bool(value)


def _metadata_list(row: dict[str, Any], key: str) -> list[str]:
    metadata = row.get("metadata")
    raw_value: Any = None
    if isinstance(metadata, dict) and key in metadata:
        raw_value = metadata.get(key)
    elif key in row:
        raw_value = row.get(key)
    if raw_value is None:
        return []
    if isinstance(raw_value, str):
        return [item.strip() for item in raw_value.split(";") if item.strip()]
    if isinstance(raw_value, list | tuple | set):
        return [str(item).strip() for item in raw_value if str(item).strip()]
    return [str(raw_value).strip()] if str(raw_value).strip() else []


def _support_status(row: dict[str, Any]) -> str:
    metadata = row.get("metadata")
    candidates: list[Any] = []
    if isinstance(metadata, dict):
        candidates.extend(
            [
                metadata.get("support_status"),
                metadata.get("support_label"),
                metadata.get("claim_support_status"),
            ]
        )
    candidates.extend(
        [
            row.get("support_status"),
            row.get("support_label"),
            row.get("claim_support_status"),
        ]
    )
    normalized_map = {
        "supported": "supported",
        "partially_supported": "partially_supported",
        "weakly_supported": "partially_supported",
        "weak": "partially_supported",
        "unsupported": "unsupported",
        "refuted": "contradicted",
        "contradicted": "contradicted",
        "source_constraint_violation": "source_constraint_violation",
        "needs_more_context": "needs_more_context",
    }
    for candidate in candidates:
        normalized = str(candidate or "").strip().lower()
        if normalized in normalized_map:
            return normalized_map[normalized]
    quality = str(row.get("evidence_quality") or "").strip().lower()
    if quality in {"high", "medium"}:
        return "unverified"
    if quality in {"low", "none"}:
        return "weak"
    return "unreviewed"


def _supported_claims(row: dict[str, Any]) -> list[str]:
    claims = _metadata_list(row, "supported_claims")
    claims.extend(_metadata_list(row, "claim_ids"))
    claim_id = _metadata_value(row, "claim_id") or row.get("claim_id")
    if claim_id:
        claims.append(str(claim_id).strip())
    supported_claim = _metadata_value(row, "supported_claim")
    if supported_claim:
        claims.append(supported_claim)
    seen: set[str] = set()
    deduped: list[str] = []
    for claim in claims:
        normalized = " ".join(str(claim).split())
        if not normalized or normalized in seen:
            continue
        seen.add(normalized)
        deduped.append(normalized)
    return deduped


def _citation_anchor(row: dict[str, Any]) -> dict[str, Any] | None:
    metadata = row.get("metadata")
    if isinstance(metadata, dict) and isinstance(metadata.get("citation_anchor"), dict):
        return dict(metadata["citation_anchor"])
    chunk_id = _chunk_id(row)
    if not chunk_id:
        return None
    return {
        "chunk_id": chunk_id,
        "url": row.get("source_url"),
        "title": row.get("title"),
    }


def _count_source_diversity(snippets: list[EvidenceSnippet]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for snippet in snippets:
        counts[snippet.source_family] = counts.get(snippet.source_family, 0) + 1
    return counts


def _evidence_coverage_summary(snippets: list[EvidenceSnippet]) -> dict[str, Any]:
    support_counts: dict[str, int] = {}
    unique_sources: set[str] = set()
    supported_claims: set[str] = set()
    citation_safe_count = 0
    traceable_count = 0
    strong_evidence_count = 0
    for snippet in snippets:
        support_counts[snippet.support_status] = (
            support_counts.get(snippet.support_status, 0) + 1
        )
        if snippet.source_url:
            unique_sources.add(snippet.source_url)
        elif snippet.title:
            unique_sources.add(snippet.title)
        for claim in snippet.supported_claims or []:
            supported_claims.add(claim)
        if snippet.citation_safe is True:
            citation_safe_count += 1
        if snippet.chunk_id or snippet.citation_anchor:
            traceable_count += 1
        if (
            snippet.evidence_quality == "high"
            and snippet.support_status in {"supported", "unverified"}
            and snippet.citation_safe is not False
        ):
            strong_evidence_count += 1
    return {
        "evidence_count": len(snippets),
        "strong_evidence_count": strong_evidence_count,
        "traceable_evidence_count": traceable_count,
        "citation_safe_count": citation_safe_count,
        "unique_source_count": len(unique_sources),
        "support_status_counts": support_counts,
        "supported_claims": sorted(supported_claims),
        "has_claim_support": bool(supported_claims),
    }


def _score_depth(
    status: str,
    snippets: list[EvidenceSnippet],
    source_diversity: dict[str, int],
) -> float | None:
    if not snippets:
        return 0.0 if status in {"missing", "weak", "contradicted"} else None
    score = 0.4
    score += min(len(snippets) - 1, 3) * 0.1
    if len(source_diversity) >= 2:
        score += 0.15
    if any(snippet.evidence_quality == "high" for snippet in snippets):
        score += 0.15
    if status == "covered":
        score += 0.1
    if status in {"weak", "contradicted"}:
        score -= 0.1
    return round(max(0.0, min(score, 1.0)), 2)


def _missing_details(
    item: dict[str, Any],
    top_evidence: list[EvidenceSnippet],
    status: str,
) -> list[str]:
    missing: list[str] = []
    if not top_evidence:
        missing.append(
            "No selected medium-or-better writer evidence is available for this coverage item."
        )
    gap_reason = str(item.get("gap_reason") or "").strip()
    if gap_reason and status in {"missing", "weak", "contradicted"}:
        missing.append(gap_reason)
    recommended_action = str(item.get("recommended_action") or "").strip()
    if recommended_action and status in {"missing", "weak", "contradicted"}:
        missing.append(f"Recommended action: {recommended_action}")
    return missing


def _high_value_excerpts(snippets: list[EvidenceSnippet]) -> list[str]:
    high_value = [
        snippet.excerpt
        for snippet in snippets
        if _HIGH_VALUE_PATTERN.search(snippet.excerpt)
    ]
    return high_value[:3]


def _writer_instruction(
    *,
    status: str,
    depth_score: float | None,
    has_evidence: bool,
) -> str:
    if status == "missing" or not has_evidence:
        return (
            "Write an explicit Evidence Gap Note. Say 当前证据不足以支持确定结论; "
            "do not invent papers, databases, metrics, benchmarks, timelines, or "
            "industrialization claims."
        )
    if status in {"weak", "contradicted"} or (depth_score is not None and depth_score < 0.6):
        return (
            "Write a conservative, evidence-backed paragraph and clearly state "
            "limitations, uncertainty, and unresolved conflicts."
        )
    return (
        "Write a detailed evidence-backed paragraph with concrete papers, systems, "
        "datasets, metrics, comparisons, limitations, and citations when supported."
    )


def _display_evidence_id(evidence_id: Any) -> str:
    text = str(evidence_id).strip()
    return text if text.startswith("E") else f"E{text}"


def _compact_snippet(text: str, limit: int) -> str:
    cleaned = " ".join(text.split())
    if len(cleaned) <= limit:
        return cleaned
    return cleaned[: limit - 3].rstrip() + "..."


def _normalize(text: str) -> str:
    return re.sub(r"\W+", " ", text.lower()).strip()


def _excerpt_fingerprint(excerpt: str) -> str:
    normalized = _normalize(excerpt)
    return normalized[:220]
