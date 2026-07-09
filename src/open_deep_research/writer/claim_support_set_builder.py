"""Build multi-evidence support sets for claim-bound report writing."""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Literal

from open_deep_research.writer.claim_bound_writer import (
    ClaimEvidenceOutline,
    build_claim_evidence_outline,
)

EvidenceRole = Literal[
    "primary",
    "supporting",
    "comparison_side_a",
    "comparison_side_b",
    "same_section_context",
    "same_table_context",
    "same_figure_context",
    "structured_table",
    "structured_visual",
    "formula_context",
    "limitation",
    "contradiction",
    "background",
]

ClaimType = Literal[
    "factual",
    "comparison",
    "trend",
    "synthesis",
    "table_based",
    "figure_based",
    "formula_based",
    "risk_or_limitation",
    "uncertain",
]


@dataclass(slots=True)
class ClaimSupportEvidenceRef:
    """One chunk-level evidence reference in a claim support set."""

    chunk_id: str
    document_id: str | None = None
    evidence_id: str | None = None
    title: str | None = None
    source_url: str | None = None
    source_family: str | None = None
    role: EvidenceRole = "supporting"
    score: float | None = None
    support_status: str = "unreviewed"
    reason: str = ""
    excerpt: str = ""
    structured_evidence: dict[str, Any] | None = None
    structured_evidence_text: str | None = None
    parent_chunk_id: str | None = None
    section_path: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class ClaimCitationMarkerRef:
    """Primary citation marker associated with a support set."""

    marker: str
    primary_chunk_id: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class ClaimSupportSet:
    """Writer-visible multi-evidence support set for one claim."""

    support_set_id: str
    claim_id: str
    claim_text: str
    claim_type: ClaimType
    support_status: str = "unreviewed"
    confidence: float | None = None
    required_evidence_policy: dict[str, Any] = field(default_factory=dict)
    primary_evidence: list[ClaimSupportEvidenceRef] = field(default_factory=list)
    supporting_evidence: list[ClaimSupportEvidenceRef] = field(default_factory=list)
    context_evidence: list[ClaimSupportEvidenceRef] = field(default_factory=list)
    structured_evidence: list[ClaimSupportEvidenceRef] = field(default_factory=list)
    contradicting_evidence: list[ClaimSupportEvidenceRef] = field(default_factory=list)
    missing_evidence: list[str] = field(default_factory=list)
    citation_markers: list[ClaimCitationMarkerRef] = field(default_factory=list)
    coverage_ids: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["primary_chunk_ids"] = [item.chunk_id for item in self.primary_evidence]
        payload["supporting_chunk_ids"] = [
            item.chunk_id for item in self.supporting_evidence
        ]
        payload["context_chunk_ids"] = [item.chunk_id for item in self.context_evidence]
        payload["structured_chunk_ids"] = [
            item.chunk_id for item in self.structured_evidence
        ]
        payload["contradicting_chunk_ids"] = [
            item.chunk_id for item in self.contradicting_evidence
        ]
        return payload


@dataclass(slots=True)
class ClaimSupportSetCollection:
    """Trace artifact containing claim support sets for one run."""

    support_sets: list[ClaimSupportSet] = field(default_factory=list)
    schema_version: str = "claim_support_set_v1"
    run_id: str | None = None
    builder: str = "rule_based_existing_evidence"

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "run_id": self.run_id,
            "builder": self.builder,
            "support_sets": [item.to_dict() for item in self.support_sets],
            "summary": self.summary(),
        }

    def summary(self) -> dict[str, Any]:
        return {
            "support_set_count": len(self.support_sets),
            "claim_count": len({item.claim_id for item in self.support_sets}),
            "primary_evidence_count": sum(
                len(item.primary_evidence) for item in self.support_sets
            ),
            "supporting_evidence_count": sum(
                len(item.supporting_evidence) for item in self.support_sets
            ),
            "context_evidence_count": sum(
                len(item.context_evidence) for item in self.support_sets
            ),
            "structured_evidence_count": sum(
                len(item.structured_evidence) for item in self.support_sets
            ),
            "contradicting_evidence_count": sum(
                len(item.contradicting_evidence) for item in self.support_sets
            ),
        }

    def by_claim_id(self) -> dict[str, ClaimSupportSet]:
        return {item.claim_id: item for item in self.support_sets}


def build_claim_support_sets(
    *,
    coverage_map: dict[str, Any] | None,
    evidence_rows: list[dict[str, Any]] | None = None,
    claim_outline: ClaimEvidenceOutline | None = None,
    run_id: str | None = None,
    max_supporting_per_claim: int = 4,
    max_context_per_claim: int = 2,
) -> ClaimSupportSetCollection:
    """Build support sets from existing coverage/writer evidence.

    The first implementation intentionally avoids new LLM calls and new broad
    retrieval. It organizes already-selected evidence into primary/supporting
    roles so the final writer sees a richer support set while citations remain
    precise chunk anchors.
    """

    outline = claim_outline or build_claim_evidence_outline(
        coverage_map=coverage_map,
        evidence_rows=evidence_rows,
        run_id=run_id,
    )
    snippets = _collect_snippets(coverage_map=coverage_map, evidence_rows=evidence_rows)
    snippets_by_chunk = {snippet.chunk_id: snippet for snippet in snippets}
    support_sets: list[ClaimSupportSet] = []

    for index, item in enumerate(outline.keepable_items, start=1):
        primary_refs: list[ClaimSupportEvidenceRef] = []
        outline_chunk_ids = _dedupe(item.chunk_ids)
        primary_chunk_ids = outline_chunk_ids[:1]
        outline_support_chunk_ids = set(outline_chunk_ids[1:])
        for chunk_id in primary_chunk_ids:
            ref = snippets_by_chunk.get(chunk_id) or ClaimSupportEvidenceRef(
                chunk_id=chunk_id,
                role="primary",
                reason="Primary citation chunk from claim evidence outline.",
            )
            primary_refs.append(_copy_ref(ref, role="primary"))

        candidate_refs = _candidate_support_refs(
            item=item,
            snippets=snippets,
            primary_chunk_ids=set(primary_chunk_ids),
        )
        outline_support_refs = [
            _copy_ref(
                snippets_by_chunk.get(chunk_id)
                or ClaimSupportEvidenceRef(
                    chunk_id=chunk_id,
                    role="supporting",
                    reason="Additional claim evidence chunk from outline.",
                ),
                role="supporting",
            )
            for chunk_id in outline_support_chunk_ids
        ]
        candidate_refs = _dedupe_refs([*outline_support_refs, *candidate_refs])
        if not primary_refs and candidate_refs:
            primary_refs = [
                _copy_ref(
                    candidate_refs[0],
                    role="primary",
                    reason=(
                        "Promoted from same-claim candidate evidence because the "
                        "outline had no explicit primary citation chunk."
                    ),
                )
            ]
            candidate_refs = [
                ref for ref in candidate_refs if ref.chunk_id != primary_refs[0].chunk_id
            ]
        claim_type = _infer_claim_type(
            claim_text=item.claim_text,
            refs=[*primary_refs, *candidate_refs],
            action=item.action,
        )
        supporting_refs = _select_supporting_refs(
            claim_type=claim_type,
            refs=candidate_refs,
            max_items=max_supporting_per_claim,
        )
        context_refs = _select_context_refs(
            refs=candidate_refs,
            selected_chunk_ids={
                ref.chunk_id for ref in [*primary_refs, *supporting_refs]
            },
            max_items=max_context_per_claim,
        )
        structured_refs = [
            _copy_ref(ref, role=_structured_role(ref))
            for ref in [*primary_refs, *supporting_refs, *context_refs]
            if ref.structured_evidence or ref.structured_evidence_text
        ]
        contradicting_refs = [
            _copy_ref(ref, role="contradiction")
            for ref in candidate_refs
            if _is_contradicting(ref.support_status)
        ]
        missing = _missing_evidence_notes(
            claim_type=claim_type,
            primary_refs=primary_refs,
            supporting_refs=supporting_refs,
            structured_refs=structured_refs,
        )
        primary_marker_refs = [
            ClaimCitationMarkerRef(
                marker=f"[[cite:{ref.chunk_id}]]",
                primary_chunk_id=ref.chunk_id,
            )
            for ref in primary_refs
        ]
        support_sets.append(
            ClaimSupportSet(
                support_set_id=f"CSS_{index:03d}",
                claim_id=item.claim_id,
                claim_text=item.claim_text,
                claim_type=claim_type,
                support_status=_support_status_for_set(
                    item_action=item.action,
                    primary_refs=primary_refs,
                    supporting_refs=supporting_refs,
                    missing_evidence=missing,
                ),
                confidence=_confidence_to_score(item.confidence),
                required_evidence_policy=_required_policy(claim_type),
                primary_evidence=primary_refs,
                supporting_evidence=supporting_refs,
                context_evidence=context_refs,
                structured_evidence=structured_refs,
                contradicting_evidence=contradicting_refs,
                missing_evidence=missing,
                citation_markers=primary_marker_refs,
                coverage_ids=list(item.coverage_ids),
                metadata={
                    "risk_level": item.risk_level,
                    "required_evidence_count": item.required_evidence_count,
                    "section_hint": item.section_hint,
                    "outline_action": item.action,
                    "outline_rationale": item.rationale,
                    "evidence_ids": list(item.evidence_ids),
                },
            )
        )
    return ClaimSupportSetCollection(support_sets=support_sets, run_id=run_id)


def write_claim_support_sets(
    collection: ClaimSupportSetCollection | dict[str, Any],
    output_path: str | Path,
) -> Path:
    """Persist claim support sets as a trace artifact."""

    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = collection.to_dict() if isinstance(collection, ClaimSupportSetCollection) else collection
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def render_claim_support_set_writer_context(
    collection: ClaimSupportSetCollection,
    *,
    max_excerpt_chars: int = 700,
) -> str:
    """Render multi-evidence support sets for the final writer prompt."""

    if not collection.support_sets:
        return ""
    lines = [
        "[CLAIM_SUPPORT_SET_CONTEXT_BEGIN]",
        "",
        "# Multi-evidence Claim Support Sets",
        "- Use Primary Evidence as the precise citation anchor.",
        "- Use Supporting Evidence and Context Evidence to synthesize the claim.",
        "- Keep citations precise: cite the primary marker unless a supporting chunk is explicitly needed.",
        "- If Missing Evidence is present, state the uncertainty instead of inventing support.",
        "",
    ]
    for support_set in collection.support_sets:
        markers = ", ".join(marker.marker for marker in support_set.citation_markers)
        lines.extend(
            [
                f"- {support_set.claim_id} ({support_set.support_set_id})",
                f"  claim_type: {support_set.claim_type}",
                f"  support_status: {support_set.support_status}",
                f"  claim: {support_set.claim_text}",
                f"  primary citation: {markers or '(none)'}",
                f"  coverage_ids: {', '.join(support_set.coverage_ids) or '(none)'}",
                "  Primary Evidence:",
            ]
        )
        _append_refs(lines, support_set.primary_evidence, max_excerpt_chars=max_excerpt_chars)
        lines.append("  Supporting Evidence:")
        _append_refs(lines, support_set.supporting_evidence, max_excerpt_chars=max_excerpt_chars)
        if support_set.context_evidence:
            lines.append("  Context Evidence:")
            _append_refs(lines, support_set.context_evidence, max_excerpt_chars=max_excerpt_chars)
        if support_set.structured_evidence:
            lines.append("  Structured Evidence:")
            for ref in support_set.structured_evidence:
                text = ref.structured_evidence_text or json.dumps(
                    ref.structured_evidence or {},
                    ensure_ascii=False,
                )
                lines.append(f"  - {ref.role} | chunk_id: {ref.chunk_id}")
                for line in str(text).splitlines():
                    if line.strip():
                        lines.append(f"    {line.strip()}")
        if support_set.contradicting_evidence:
            lines.append("  Contradicting / Limitation Evidence:")
            _append_refs(
                lines,
                support_set.contradicting_evidence,
                max_excerpt_chars=max_excerpt_chars,
            )
        if support_set.missing_evidence:
            lines.append("  Missing Evidence:")
            lines.extend(f"  - {note}" for note in support_set.missing_evidence)
        lines.append("")
    lines.append("[CLAIM_SUPPORT_SET_CONTEXT_END]")
    return "\n".join(lines)


def enrich_citation_render_trace_with_support_sets(
    citation_render_payload: dict[str, Any],
    support_sets: ClaimSupportSetCollection | dict[str, Any] | None,
) -> dict[str, Any]:
    """Attach claim/support-set metadata to citation trace references."""

    if not support_sets or not isinstance(citation_render_payload, dict):
        return citation_render_payload
    payload = dict(citation_render_payload)
    collection_payload = (
        support_sets.to_dict()
        if isinstance(support_sets, ClaimSupportSetCollection)
        else support_sets
    )
    raw_sets = collection_payload.get("support_sets") if isinstance(collection_payload, dict) else None
    if not isinstance(raw_sets, list):
        return citation_render_payload
    by_chunk: dict[str, list[tuple[dict[str, Any], str]]] = {}
    by_document: dict[str, list[tuple[dict[str, Any], str]]] = {}
    by_source_url: dict[str, list[tuple[dict[str, Any], str]]] = {}
    for raw_set in raw_sets:
        if not isinstance(raw_set, dict):
            continue
        for field_name, role in (
            ("primary_evidence", "primary"),
            ("supporting_evidence", "supporting"),
            ("context_evidence", "context"),
            ("structured_evidence", "structured"),
            ("contradicting_evidence", "contradiction"),
        ):
            for ref in raw_set.get(field_name) or []:
                if not isinstance(ref, dict):
                    continue
                chunk_id = str(ref.get("chunk_id") or "").strip()
                document_id = str(
                    ref.get("document_id") or _document_id_from_chunk_id(chunk_id) or ""
                ).strip()
                source_url = _normalize_url(ref.get("source_url"))
                if chunk_id:
                    by_chunk.setdefault(chunk_id, []).append((raw_set, role))
                if document_id:
                    by_document.setdefault(document_id, []).append((raw_set, role))
                if source_url:
                    by_source_url.setdefault(source_url, []).append((raw_set, role))
        # Keep compatibility with compact payloads that only contain *_chunk_ids.
        for field_name, role in (
            ("primary_chunk_ids", "primary"),
            ("supporting_chunk_ids", "supporting"),
            ("context_chunk_ids", "context"),
            ("structured_chunk_ids", "structured"),
            ("contradicting_chunk_ids", "contradiction"),
        ):
            for chunk_id in raw_set.get(field_name) or []:
                if chunk_id:
                    by_chunk.setdefault(str(chunk_id), []).append((raw_set, role))
    references = payload.get("references")
    if not isinstance(references, list):
        return payload
    enriched_refs: list[Any] = []
    for reference in references:
        if not isinstance(reference, dict):
            enriched_refs.append(reference)
            continue
        chunk_id = str(reference.get("chunk_id") or "")
        document_id = str(reference.get("document_id") or "")
        source_url = _normalize_url(reference.get("url") or reference.get("source_url"))
        matches_with_roles = list(by_chunk.get(chunk_id, []))
        if not matches_with_roles and document_id:
            matches_with_roles = list(by_document.get(document_id, []))
            matches_with_roles = [
                (raw_set, "related_document") for raw_set, _role in matches_with_roles
            ]
        if not matches_with_roles and source_url:
            matches_with_roles = list(by_source_url.get(source_url, []))
            matches_with_roles = [
                (raw_set, "related_source") for raw_set, _role in matches_with_roles
            ]
        matches = [raw_set for raw_set, _role in matches_with_roles]
        if not matches:
            enriched_refs.append(reference)
            continue
        citation_roles = _dedupe([role for _raw_set, role in matches_with_roles])
        claim_ids = _dedupe(
            [str(item.get("claim_id")) for item in matches if item.get("claim_id")]
        )
        support_set_ids = _dedupe(
            [
                str(item.get("support_set_id"))
                for item in matches
                if item.get("support_set_id")
            ]
        )
        supporting_chunk_ids = _dedupe(
            [
                str(chunk)
                for item in matches
                for chunk in item.get("supporting_chunk_ids") or []
                if chunk
            ]
        )
        context_chunk_ids = _dedupe(
            [
                str(chunk)
                for item in matches
                for chunk in item.get("context_chunk_ids") or []
                if chunk
            ]
        )
        structured_chunk_ids = _dedupe(
            [
                str(chunk)
                for item in matches
                for chunk in item.get("structured_chunk_ids") or []
                if chunk
            ]
        )
        enriched_refs.append(
            {
                **reference,
                "claim_ids": claim_ids,
                "support_set_ids": support_set_ids,
                "supporting_chunk_ids": supporting_chunk_ids,
                "context_chunk_ids": context_chunk_ids,
                "structured_chunk_ids": structured_chunk_ids,
                "citation_role": citation_roles[0] if citation_roles else "related",
                "citation_support_roles": citation_roles,
            }
        )
    payload["references"] = enriched_refs
    payload["claim_support_set_summary"] = (
        collection_payload.get("summary") if isinstance(collection_payload, dict) else None
    )
    return payload


def _collect_snippets(
    *,
    coverage_map: dict[str, Any] | None,
    evidence_rows: list[dict[str, Any]] | None,
) -> list[ClaimSupportEvidenceRef]:
    refs: list[ClaimSupportEvidenceRef] = []
    for section in (coverage_map or {}).get("sections", []) or []:
        if not isinstance(section, dict):
            continue
        coverage_ids = [str(item) for item in section.get("coverage_ids") or []]
        for evidence in section.get("top_evidence") or []:
            if isinstance(evidence, dict):
                refs.append(
                    _ref_from_evidence(
                        evidence,
                        coverage_ids=coverage_ids,
                        section_hint=str(section.get("section_title") or ""),
                    )
                )
    for pack in (coverage_map or {}).get("coverage_evidence_packs", []) or []:
        if not isinstance(pack, dict):
            continue
        coverage_id = str(pack.get("coverage_id") or "")
        for evidence in pack.get("top_evidence") or []:
            if isinstance(evidence, dict):
                refs.append(
                    _ref_from_evidence(
                        evidence,
                        coverage_ids=[coverage_id] if coverage_id else [],
                        section_hint=str(pack.get("coverage_description") or ""),
                    )
                )
    for row in evidence_rows or []:
        if isinstance(row, dict):
            ref = _ref_from_evidence_row(row)
            if ref is not None:
                refs.append(ref)
    return _dedupe_refs(refs)


def _ref_from_evidence(
    evidence: dict[str, Any],
    *,
    coverage_ids: list[str],
    section_hint: str,
) -> ClaimSupportEvidenceRef:
    chunk_id = str(
        evidence.get("citation_chunk_id")
        or evidence.get("resolved_chunk_id")
        or evidence.get("chunk_id")
        or ""
    )
    metadata = {
        "coverage_ids": coverage_ids,
        "section_hint": section_hint,
        "citation_safe": evidence.get("citation_safe"),
        "source_quality_tier": evidence.get("source_quality_tier"),
    }
    return ClaimSupportEvidenceRef(
        chunk_id=chunk_id,
        document_id=_optional_str(evidence.get("document_id"))
        or _document_id_from_chunk_id(chunk_id),
        evidence_id=_optional_str(evidence.get("evidence_id")),
        title=_optional_str(evidence.get("title")),
        source_url=_optional_str(evidence.get("source_url")),
        source_family=_optional_str(evidence.get("source_family")),
        role="supporting",
        score=_optional_float(evidence.get("score") or evidence.get("support_score")),
        support_status=str(evidence.get("support_status") or "unreviewed"),
        reason=str(evidence.get("why_relevant") or "Selected coverage evidence."),
        excerpt=str(evidence.get("excerpt") or ""),
        structured_evidence=(
            evidence.get("structured_evidence")
            if isinstance(evidence.get("structured_evidence"), dict)
            else None
        ),
        structured_evidence_text=_optional_str(evidence.get("structured_evidence_text")),
        parent_chunk_id=_optional_str(evidence.get("parent_chunk_id")),
        section_path=[section_hint] if section_hint else [],
        metadata=metadata,
    )


def _ref_from_evidence_row(row: dict[str, Any]) -> ClaimSupportEvidenceRef | None:
    metadata = row.get("metadata") if isinstance(row.get("metadata"), dict) else {}
    chunk_id = str(metadata.get("chunk_id") or row.get("chunk_id") or "")
    if not chunk_id:
        return None
    return ClaimSupportEvidenceRef(
        chunk_id=chunk_id,
        document_id=_optional_str(row.get("document_id") or metadata.get("document_id"))
        or _document_id_from_chunk_id(chunk_id),
        evidence_id=_optional_str(row.get("id") or row.get("evidence_id")),
        title=_optional_str(row.get("title") or metadata.get("title")),
        source_url=_optional_str(row.get("source_url") or metadata.get("source_url")),
        source_family=_optional_str(row.get("source_family") or metadata.get("source_family")),
        role="supporting",
        score=_optional_float(row.get("score") or row.get("support_score")),
        support_status=str(
            metadata.get("support_status")
            or row.get("support_status")
            or "unreviewed"
        ),
        reason="Selected evidence row.",
        excerpt=str(row.get("summary") or row.get("chunk_text") or ""),
        structured_evidence=(
            metadata.get("structured_evidence")
            if isinstance(metadata.get("structured_evidence"), dict)
            else None
        ),
        structured_evidence_text=_optional_str(metadata.get("structured_evidence_text")),
        parent_chunk_id=_optional_str(metadata.get("parent_chunk_id")),
        section_path=[
            str(item) for item in metadata.get("section_path") or [] if str(item)
        ],
        metadata=dict(metadata),
    )


def _candidate_support_refs(
    *,
    item,
    snippets: list[ClaimSupportEvidenceRef],
    primary_chunk_ids: set[str],
) -> list[ClaimSupportEvidenceRef]:
    coverage_ids = set(item.coverage_ids)
    evidence_ids = set(item.evidence_ids)
    selected: list[ClaimSupportEvidenceRef] = []
    for ref in snippets:
        if not ref.chunk_id or ref.chunk_id in primary_chunk_ids:
            continue
        ref_coverage = set(ref.metadata.get("coverage_ids") or [])
        if coverage_ids and ref_coverage and not coverage_ids.intersection(ref_coverage):
            continue
        if evidence_ids and ref.evidence_id and ref.evidence_id not in evidence_ids:
            if not coverage_ids.intersection(ref_coverage):
                continue
        selected.append(ref)
    if selected:
        return _dedupe_refs(selected)
    return [
        ref
        for ref in snippets
        if ref.chunk_id and ref.chunk_id not in primary_chunk_ids
    ]


def _select_supporting_refs(
    *,
    claim_type: ClaimType,
    refs: list[ClaimSupportEvidenceRef],
    max_items: int,
) -> list[ClaimSupportEvidenceRef]:
    role = "supporting"
    if claim_type == "comparison":
        role = "comparison_side_b"
    sorted_refs = sorted(
        refs,
        key=lambda ref: (
            _is_contradicting(ref.support_status),
            not bool(ref.structured_evidence or ref.structured_evidence_text),
            -(ref.score or 0.0),
            len(ref.excerpt),
        ),
    )
    selected: list[ClaimSupportEvidenceRef] = []
    seen_docs: dict[str, int] = {}
    for ref in sorted_refs:
        if _is_contradicting(ref.support_status):
            continue
        doc_key = ref.document_id or ref.source_url or ref.title or ref.chunk_id
        if doc_key and seen_docs.get(doc_key, 0) >= 3:
            continue
        selected.append(_copy_ref(ref, role=role))
        if doc_key:
            seen_docs[doc_key] = seen_docs.get(doc_key, 0) + 1
        if len(selected) >= max_items:
            break
    return selected


def _select_context_refs(
    *,
    refs: list[ClaimSupportEvidenceRef],
    selected_chunk_ids: set[str],
    max_items: int,
) -> list[ClaimSupportEvidenceRef]:
    context_refs: list[ClaimSupportEvidenceRef] = []
    for ref in refs:
        if ref.chunk_id in selected_chunk_ids:
            continue
        if not (ref.parent_chunk_id or ref.section_path or ref.structured_evidence):
            continue
        context_refs.append(_copy_ref(ref, role=_context_role(ref)))
        if len(context_refs) >= max_items:
            break
    return context_refs


def _infer_claim_type(
    *,
    claim_text: str,
    refs: list[ClaimSupportEvidenceRef],
    action: str,
) -> ClaimType:
    text = claim_text.lower()
    if action == "mark_uncertain":
        return "uncertain"
    if any(ref.structured_evidence_text or ref.structured_evidence for ref in refs):
        payload = " ".join(
            json.dumps(ref.structured_evidence or {}, ensure_ascii=False).lower()
            for ref in refs
        )
        if "table" in payload or "表" in claim_text:
            return "table_based"
        if "figure" in payload or "image" in payload or "图" in claim_text:
            return "figure_based"
        if "equation" in payload or "公式" in claim_text:
            return "formula_based"
    if re.search(r"\b(vs|versus|compare|comparison|better than|worse than)\b", text) or any(
        token in claim_text for token in ["对比", "相比", "比较", "优于", "差异"]
    ):
        return "comparison"
    if re.search(r"\b(trend|increase|decrease|growth|decline|timeline)\b", text) or any(
        token in claim_text for token in ["趋势", "变化", "增长", "下降", "演化"]
    ):
        return "trend"
    if re.search(r"\b(risk|limitation|caveat|challenge|failure)\b", text) or any(
        token in claim_text for token in ["风险", "局限", "限制", "挑战", "失败"]
    ):
        return "risk_or_limitation"
    if len(refs) >= 3:
        return "synthesis"
    return "factual"


def _required_policy(claim_type: ClaimType) -> dict[str, Any]:
    if claim_type == "comparison":
        return {
            "min_primary": 1,
            "min_supporting": 2,
            "requires_comparison_sides": True,
            "requires_structured_evidence": False,
        }
    if claim_type in {"table_based", "figure_based", "formula_based"}:
        return {
            "min_primary": 1,
            "min_supporting": 1,
            "requires_comparison_sides": False,
            "requires_structured_evidence": True,
        }
    if claim_type in {"trend", "synthesis", "risk_or_limitation"}:
        return {
            "min_primary": 1,
            "min_supporting": 2,
            "requires_comparison_sides": False,
            "requires_structured_evidence": False,
        }
    return {
        "min_primary": 1,
        "min_supporting": 0,
        "requires_comparison_sides": False,
        "requires_structured_evidence": False,
    }


def _missing_evidence_notes(
    *,
    claim_type: ClaimType,
    primary_refs: list[ClaimSupportEvidenceRef],
    supporting_refs: list[ClaimSupportEvidenceRef],
    structured_refs: list[ClaimSupportEvidenceRef],
) -> list[str]:
    notes: list[str] = []
    policy = _required_policy(claim_type)
    if len(primary_refs) < int(policy["min_primary"]):
        notes.append("No primary evidence chunk is available.")
    if len(supporting_refs) < int(policy["min_supporting"]):
        notes.append(
            f"{claim_type} claim has fewer supporting chunks than recommended."
        )
    if policy["requires_structured_evidence"] and not structured_refs:
        notes.append(f"{claim_type} claim lacks structured evidence context.")
    return notes


def _support_status_for_set(
    *,
    item_action: str,
    primary_refs: list[ClaimSupportEvidenceRef],
    supporting_refs: list[ClaimSupportEvidenceRef],
    missing_evidence: list[str],
) -> str:
    if item_action == "mark_uncertain" or missing_evidence:
        return "partially_supported"
    if not primary_refs:
        return "unsupported"
    if supporting_refs:
        return "supported"
    return "primary_only"


def _append_refs(
    lines: list[str],
    refs: list[ClaimSupportEvidenceRef],
    *,
    max_excerpt_chars: int,
) -> None:
    if not refs:
        lines.append("  - (none)")
        return
    for ref in refs:
        excerpt = _truncate(ref.excerpt, max_excerpt_chars)
        lines.extend(
            [
                f"  - {ref.role} | chunk_id: {ref.chunk_id}",
                f"    title: {ref.title or '(unknown)'}",
                f"    source: {ref.source_url or ref.source_family or '(unknown)'}",
                f"    support_status: {ref.support_status}",
                f"    reason: {ref.reason or '(none)'}",
                f"    excerpt: {excerpt or '(none)'}",
            ]
        )


def _copy_ref(
    ref: ClaimSupportEvidenceRef,
    *,
    role: EvidenceRole,
    reason: str | None = None,
) -> ClaimSupportEvidenceRef:
    return ClaimSupportEvidenceRef(
        chunk_id=ref.chunk_id,
        document_id=ref.document_id or _document_id_from_chunk_id(ref.chunk_id),
        evidence_id=ref.evidence_id,
        title=ref.title,
        source_url=ref.source_url,
        source_family=ref.source_family,
        role=role,
        score=ref.score,
        support_status=ref.support_status,
        reason=reason if reason is not None else ref.reason,
        excerpt=ref.excerpt,
        structured_evidence=ref.structured_evidence,
        structured_evidence_text=ref.structured_evidence_text,
        parent_chunk_id=ref.parent_chunk_id,
        section_path=list(ref.section_path),
        metadata=dict(ref.metadata),
    )


def _structured_role(ref: ClaimSupportEvidenceRef) -> EvidenceRole:
    payload = json.dumps(ref.structured_evidence or {}, ensure_ascii=False).lower()
    if "table" in payload:
        return "structured_table"
    if "figure" in payload or "image" in payload or "visual" in payload:
        return "structured_visual"
    if "equation" in payload:
        return "formula_context"
    return "supporting"


def _context_role(ref: ClaimSupportEvidenceRef) -> EvidenceRole:
    payload = json.dumps(ref.structured_evidence or {}, ensure_ascii=False).lower()
    if "table" in payload:
        return "same_table_context"
    if "figure" in payload or "image" in payload:
        return "same_figure_context"
    if "equation" in payload:
        return "formula_context"
    return "same_section_context"


def _is_contradicting(status: str) -> bool:
    return status.lower() in {"contradicted", "contradict", "refuted", "unsupported"}


def _dedupe_refs(refs: list[ClaimSupportEvidenceRef]) -> list[ClaimSupportEvidenceRef]:
    seen: set[str] = set()
    deduped: list[ClaimSupportEvidenceRef] = []
    for ref in refs:
        if not ref.chunk_id or ref.chunk_id in seen:
            continue
        seen.add(ref.chunk_id)
        deduped.append(ref)
    return deduped


def _dedupe(values: list[str]) -> list[str]:
    seen: set[str] = set()
    deduped: list[str] = []
    for value in values:
        if not value or value in seen:
            continue
        seen.add(value)
        deduped.append(value)
    return deduped


def _confidence_to_score(value: str | None) -> float | None:
    normalized = str(value or "").lower()
    if normalized == "high":
        return 0.85
    if normalized == "medium":
        return 0.65
    if normalized == "low":
        return 0.35
    return None


def _optional_str(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _optional_float(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _document_id_from_chunk_id(chunk_id: str | None) -> str | None:
    match = re.match(r"^(DOC_[A-Za-z0-9]+)_(?:C|P)\d+_", str(chunk_id or ""))
    return match.group(1) if match else None


def _normalize_url(value: Any) -> str:
    return re.sub(r"#.*$", "", str(value or "").strip()).rstrip("/").lower()


def _truncate(text: str, limit: int) -> str:
    cleaned = re.sub(r"\s+", " ", text or "").strip()
    if len(cleaned) <= limit:
        return cleaned
    return cleaned[: limit - 3].rstrip() + "..."
