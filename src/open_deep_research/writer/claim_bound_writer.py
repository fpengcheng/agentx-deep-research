"""Claim-bound writer context helpers for chunk-level RAG evidence."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from typing import Any, Literal

from open_deep_research.evidence.citation_contract import should_cite_chunk

ClaimAction = Literal["keep", "mark_uncertain", "drop", "repair"]


@dataclass
class ClaimEvidenceOutlineItem:
    """One writer-allowed claim bound to chunk citation markers."""

    claim_id: str
    claim_text: str
    action: ClaimAction
    chunk_ids: list[str] = field(default_factory=list)
    evidence_ids: list[str] = field(default_factory=list)
    risk_level: str = "medium"
    required_evidence_count: int = 1
    coverage_ids: list[str] = field(default_factory=list)
    section_hint: str | None = None
    confidence: str = "medium"
    rationale: str = ""

    @property
    def citation_markers(self) -> list[str]:
        return [f"[[cite:{chunk_id}]]" for chunk_id in self.chunk_ids]

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["citation_markers"] = self.citation_markers
        return payload


@dataclass
class ClaimEvidenceOutline:
    """Claim-bound writer outline derived from available evidence packs."""

    items: list[ClaimEvidenceOutlineItem] = field(default_factory=list)
    outline_id: str = "claim_outline"
    run_id: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "outline_id": self.outline_id,
            "run_id": self.run_id,
            "items": [item.to_dict() for item in self.items],
            "summary": self.summary(),
        }

    @property
    def keepable_items(self) -> list[ClaimEvidenceOutlineItem]:
        return [item for item in self.items if item.action in {"keep", "mark_uncertain"}]

    @property
    def excluded_items(self) -> list[ClaimEvidenceOutlineItem]:
        return [item for item in self.items if item.action in {"drop", "repair"}]

    def writer_contract_summary(self) -> dict[str, Any]:
        """Return a traceable summary of what the final writer may see."""

        return {
            "total_items": len(self.items),
            "writer_visible_items": len(self.keepable_items),
            "excluded_items": len(self.excluded_items),
            "writer_visible_claim_ids": [item.claim_id for item in self.keepable_items],
            "excluded_claims": [
                {
                    "claim_id": item.claim_id,
                    "action": item.action,
                    "rationale": item.rationale,
                }
                for item in self.excluded_items
            ],
        }

    def summary(self) -> dict[str, Any]:
        """Return v3 outline metrics for trace and verified-run checks."""

        keep_items = [item for item in self.items if item.action == "keep"]
        drop_items = [item for item in self.items if item.action == "drop"]
        repair_items = [item for item in self.items if item.action == "repair"]
        claims_without_evidence = len(
            [item for item in self.items if not item.chunk_ids]
        )
        coverage_ids_covered = sorted(
            {
                coverage_id
                for item in self.items
                if item.chunk_ids
                for coverage_id in item.coverage_ids
            }
        )
        coverage_ids_missing = sorted(
            {
                coverage_id
                for item in self.items
                if not item.chunk_ids
                for coverage_id in item.coverage_ids
            }
        )
        return {
            "keep_claim_count": len(keep_items),
            "drop_claim_count": len(drop_items),
            "repair_claim_count": len(repair_items),
            "claims_without_evidence": claims_without_evidence,
            "avg_chunks_per_keep_claim": (
                sum(len(item.chunk_ids) for item in keep_items) / len(keep_items)
                if keep_items
                else 0.0
            ),
            "coverage_ids_covered": coverage_ids_covered,
            "coverage_ids_missing": coverage_ids_missing,
        }


def build_claim_evidence_outline(
    *,
    coverage_map: dict[str, Any] | None,
    evidence_rows: list[dict[str, Any]] | None = None,
    run_id: str | None = None,
) -> ClaimEvidenceOutline:
    """Build a conservative claim outline from writer evidence packs."""

    items: list[ClaimEvidenceOutlineItem] = []
    seen_claims: set[str] = set()
    sections = (coverage_map or {}).get("sections", [])
    for section_index, section in enumerate(sections, start=1):
        section_items = _outline_items_from_supported_claims(
            section=section,
            section_index=section_index,
            seen_claims=seen_claims,
        )
        if section_items:
            items.extend(section_items)
            continue

        top_evidence = section.get("top_evidence") or []
        chunk_ids = _chunk_ids_from_top_evidence(top_evidence)
        statement = _claim_text_from_section(section)
        if not statement or statement in seen_claims:
            continue
        seen_claims.add(statement)
        status = str(section.get("coverage_status") or "").lower()
        action: ClaimAction = "keep" if chunk_ids else "mark_uncertain"
        if status in {"missing", "contradicted"} and not chunk_ids:
            action = "mark_uncertain"
        items.append(
            ClaimEvidenceOutlineItem(
                claim_id=f"CO{section_index}",
                claim_text=statement,
                action=action,
                chunk_ids=chunk_ids,
                evidence_ids=[str(item) for item in section.get("evidence_ids", [])],
                risk_level=str(section.get("risk_level") or "medium"),
                required_evidence_count=_positive_int(
                    section.get("required_evidence_count"),
                    fallback=1,
                ),
                coverage_ids=[str(item) for item in section.get("coverage_ids", [])],
                section_hint=str(section.get("section_title") or "") or None,
                confidence="high" if chunk_ids and status == "covered" else "medium",
                rationale=(
                    "Bound to chunk-level evidence."
                    if chunk_ids
                    else "No chunk-level citation marker is available; write only as uncertainty."
                ),
            )
        )

    if not items:
        for index, row in enumerate(evidence_rows or [], start=1):
            metadata = row.get("metadata") if isinstance(row.get("metadata"), dict) else {}
            chunk_id = metadata.get("chunk_id")
            text = _compact_claim_text(str(row.get("summary") or row.get("chunk_text") or ""))
            if not chunk_id or not text or text in seen_claims or not should_cite_chunk(row):
                continue
            seen_claims.add(text)
            items.append(
                ClaimEvidenceOutlineItem(
                    claim_id=f"CO{index}",
                    claim_text=text,
                    action="keep",
                    chunk_ids=[str(chunk_id)],
                    evidence_ids=[f"E{row['id']}"] if row.get("id") is not None else [],
                    coverage_ids=[
                        str(item)
                        for item in (
                            metadata.get("coverage_ids")
                            if isinstance(metadata.get("coverage_ids"), list)
                            else []
                        )
                    ],
                    section_hint=metadata.get("section_hint"),
                    rationale="Fallback outline item derived from selected full-text evidence.",
                )
            )
    return ClaimEvidenceOutline(
        items=items,
        outline_id=f"claim_outline:{run_id}" if run_id else "claim_outline",
        run_id=run_id,
    )


def render_claim_bound_writer_context(outline: ClaimEvidenceOutline) -> str:
    """Render claim-bound writer instructions for the final writer prompt."""

    coverage_ids = sorted(
        {
            coverage_id
            for item in outline.items
            for coverage_id in item.coverage_ids
        }
    )
    writer_items = outline.keepable_items
    repair_items = [item for item in outline.items if item.action == "repair"]
    drop_items = [item for item in outline.items if item.action == "drop"]
    lines = [
        "[CLAIM_BOUND_WRITER_CONTEXT_BEGIN]",
        "",
        "# Writer Contract",
        "- Only use KEEPABLE CLAIMS as factual claims.",
        "- Every factual claim must include exact [[cite:CHUNK_ID]].",
        "- Do not invent citation IDs.",
        "- Do not include REPAIR claims unless repaired.",
        "- Do not include DROP claims.",
        "- Mark uncertain claims may be discussed only with explicit uncertainty or evidence-gap language.",
        "- Do not invent URLs, statistics, paper names, benchmarks, or dates.",
        "",
        "# Coverage Requirements",
    ]
    if coverage_ids:
        lines.extend(f"- {coverage_id}" for coverage_id in coverage_ids)
    else:
        lines.append("- No explicit coverage ids were provided.")
    lines.extend(["", "# KEEPABLE CLAIMS"])
    if not writer_items:
        lines.append("- No chunk-bound claims are available. Write evidence gaps instead of unsupported claims.")
    for item in writer_items:
        markers = ", ".join(item.citation_markers) or "(none)"
        coverage = ", ".join(item.coverage_ids) or "(none)"
        section = item.section_hint or "(none)"
        lines.extend(
            [
                f"- {item.claim_id}",
                f"  action: {item.action}",
                f"  claim: {item.claim_text} {markers}",
                f"  risk_level: {item.risk_level}",
                f"  required_evidence_count: {item.required_evidence_count}",
                f"  coverage_ids: {coverage}",
                f"  section_hint: {section}",
                "  Evidence:",
            ]
        )
        if item.chunk_ids:
            for chunk_id in item.chunk_ids:
                lines.extend(
                    [
                        f"  - chunk_id: {chunk_id}",
                        f"    marker: [[cite:{chunk_id}]]",
                        f"    evidence_ids: {', '.join(item.evidence_ids) or '(none)'}",
                        f"    page/section: {section}",
                    ]
                )
        else:
            lines.append("  - chunk_id: (none)")
        lines.extend(
            [
                f"  confidence: {item.confidence}",
                f"  rationale: {item.rationale or '(none)'}",
            ]
        )
    lines.extend(["", "# REPAIR CLAIMS"])
    if not repair_items:
        lines.append("- None.")
    for item in repair_items:
        lines.append(
            f"- {item.claim_id}: action=repair; rationale={item.rationale or '(none)'}"
        )
    lines.extend(["", "# DROP CLAIMS"])
    if not drop_items:
        lines.append("- None.")
    for item in drop_items:
        lines.append(
            f"- {item.claim_id}: action=drop; rationale={item.rationale or '(none)'}"
        )
    lines.extend(["", "[CLAIM_BOUND_WRITER_CONTEXT_END]"])
    return "\n".join(lines)


def _chunk_ids_from_top_evidence(top_evidence: list[dict[str, Any]]) -> list[str]:
    chunk_ids: list[str] = []
    for evidence in top_evidence:
        chunk_id = (
            evidence.get("citation_chunk_id")
            or evidence.get("resolved_chunk_id")
            or evidence.get("chunk_id")
        )
        if not chunk_id or not should_cite_chunk(evidence):
            continue
        if chunk_id and str(chunk_id) not in chunk_ids:
            chunk_ids.append(str(chunk_id))
    return chunk_ids


def _outline_items_from_supported_claims(
    *,
    section: dict[str, Any],
    section_index: int,
    seen_claims: set[str],
) -> list[ClaimEvidenceOutlineItem]:
    items: list[ClaimEvidenceOutlineItem] = []
    coverage_ids = [str(item) for item in section.get("coverage_ids", [])]
    section_hint = str(section.get("section_title") or "") or None
    for evidence_index, evidence in enumerate(section.get("top_evidence") or [], start=1):
        chunk_id = (
            evidence.get("citation_chunk_id")
            or evidence.get("resolved_chunk_id")
            or evidence.get("chunk_id")
        )
        claims = [
            _compact_claim_text(str(claim))
            for claim in (evidence.get("supported_claims") or [])
            if _compact_claim_text(str(claim))
        ]
        if not chunk_id or not claims or not should_cite_chunk(evidence):
            continue
        support_status = str(evidence.get("support_status") or "unreviewed").lower()
        action = _claim_action_from_support_status(support_status)
        for claim_index, claim_text in enumerate(claims, start=1):
            if claim_text in seen_claims:
                continue
            seen_claims.add(claim_text)
            items.append(
                ClaimEvidenceOutlineItem(
                    claim_id=f"CO{section_index}_{evidence_index}_{claim_index}",
                    claim_text=claim_text,
                    action=action,
                    chunk_ids=[str(chunk_id)] if action in {"keep", "mark_uncertain"} else [],
                    evidence_ids=[
                        str(evidence_id)
                        for evidence_id in [evidence.get("evidence_id")]
                        if evidence_id
                    ],
                    risk_level=str(section.get("risk_level") or "medium"),
                    required_evidence_count=_positive_int(
                        section.get("required_evidence_count"),
                        fallback=1,
                    ),
                    coverage_ids=coverage_ids,
                    section_hint=section_hint,
                    confidence=_confidence_from_support_status(support_status),
                    rationale=(
                        f"Derived from claim-bound coverage evidence with support_status={support_status}."
                    ),
                )
            )
    return items


def _claim_action_from_support_status(support_status: str) -> ClaimAction:
    if support_status in {"supported", "unverified"}:
        return "keep"
    if support_status in {"partially_supported", "needs_more_context", "weak"}:
        return "mark_uncertain"
    if support_status in {"unsupported", "contradicted", "source_constraint_violation"}:
        return "repair"
    return "mark_uncertain"


def _confidence_from_support_status(support_status: str) -> str:
    if support_status == "supported":
        return "high"
    if support_status in {"unverified", "partially_supported"}:
        return "medium"
    return "low"


def _claim_text_from_section(section: dict[str, Any]) -> str:
    top_evidence = section.get("top_evidence") or []
    for evidence in top_evidence:
        excerpt = _compact_claim_text(str(evidence.get("excerpt") or ""))
        if excerpt:
            return excerpt
    title = str(section.get("section_title") or "").strip()
    limitations = "; ".join(str(item) for item in section.get("limitations", []) if item)
    return _compact_claim_text(" ".join(part for part in [title, limitations] if part))


def _compact_claim_text(text: str, limit: int = 260) -> str:
    cleaned = re.sub(r"\s+", " ", text).strip()
    if len(cleaned) <= limit:
        return cleaned
    return cleaned[: limit - 3].rstrip() + "..."


def _positive_int(value: Any, *, fallback: int) -> int:
    try:
        return max(1, int(value))
    except (TypeError, ValueError):
        return fallback
