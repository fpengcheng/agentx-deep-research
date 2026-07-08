"""Coverage-aware audit helpers for Red-Blue verifier v2."""

from __future__ import annotations

from collections import Counter, defaultdict
from typing import Any

from open_deep_research.verifier.schemas import AtomicClaim, RedVerdict

UNSUPPORTED_VERDICTS = {"unsupported", "contradicted"}
WEAK_VERDICTS = {"weakly_supported"}


def build_section_unsupported_density(
    *,
    claims: list[AtomicClaim],
    verdicts: list[RedVerdict],
) -> dict[str, float]:
    """Compute unsupported/contradicted claim density per report section."""

    verdict_by_id = {verdict.claim_id: verdict.verdict for verdict in verdicts}
    total_by_section: Counter[str] = Counter()
    unsupported_by_section: Counter[str] = Counter()
    for claim in claims:
        section = claim.section or "Unsectioned"
        total_by_section[section] += 1
        if verdict_by_id.get(claim.claim_id) in UNSUPPORTED_VERDICTS:
            unsupported_by_section[section] += 1

    return {
        section: round(unsupported_by_section[section] / total, 3)
        for section, total in total_by_section.items()
        if total
    }


def build_coverage_verdicts(
    *,
    coverage_trace: dict[str, Any] | None,
    final_report_coverage_map: dict[str, Any] | None,
    claims: list[AtomicClaim],
    verdicts: list[RedVerdict],
) -> list[dict[str, Any]]:
    """Build coverage-level support verdicts from section map and claim verdicts."""

    if not final_report_coverage_map:
        return []

    verdict_by_id = {verdict.claim_id: verdict.verdict for verdict in verdicts}
    claims_by_section: dict[str, list[AtomicClaim]] = defaultdict(list)
    for claim in claims:
        claims_by_section[claim.section or "Unsectioned"].append(claim)

    coverage_status_by_id = {
        item.get("coverage_id"): item.get("status")
        for item in (coverage_trace or {}).get("items", [])
    }
    coverage_verdicts: dict[str, dict[str, Any]] = {}
    for section in final_report_coverage_map.get("sections", []):
        section_title = section.get("section_title") or "Unsectioned"
        section_claims = claims_by_section.get(section_title, [])
        section_verdicts = [
            verdict_by_id.get(claim.claim_id, "unreviewed")
            for claim in section_claims
        ]
        for coverage_id in section.get("coverage_ids", []):
            current = coverage_verdicts.setdefault(
                coverage_id,
                {
                    "coverage_id": coverage_id,
                    "support_status": "unreviewed",
                    "evidence_ids": [],
                    "sections": [],
                    "claim_ids": [],
                    "source_coverage_status": coverage_status_by_id.get(coverage_id),
                },
            )
            current["evidence_ids"] = sorted(
                set(current["evidence_ids"]) | set(section.get("evidence_ids", []))
            )
            current["sections"] = sorted(
                set(current["sections"]) | {section_title}
            )
            current["claim_ids"] = sorted(
                set(current["claim_ids"]) | {claim.claim_id for claim in section_claims}
            )
            current["support_status"] = _merge_support_status(
                current["support_status"],
                _status_from_verdicts(
                    section_verdicts,
                    fallback_status=section.get("coverage_status"),
                ),
            )

    return list(coverage_verdicts.values())


def _status_from_verdicts(
    verdicts: list[str],
    *,
    fallback_status: str | None,
) -> str:
    if any(verdict in UNSUPPORTED_VERDICTS for verdict in verdicts):
        return "unsupported"
    if any(verdict in WEAK_VERDICTS for verdict in verdicts):
        return "weakly_supported"
    if any(verdict == "supported" for verdict in verdicts):
        return "supported"
    if fallback_status == "covered":
        return "supported"
    if fallback_status == "weak":
        return "weakly_supported"
    if fallback_status == "missing":
        return "unsupported"
    if fallback_status == "contradicted":
        return "unsupported"
    return "unreviewed"


def _merge_support_status(current: str, candidate: str) -> str:
    rank = {
        "unsupported": 4,
        "weakly_supported": 3,
        "supported": 2,
        "unreviewed": 1,
    }
    return candidate if rank.get(candidate, 0) > rank.get(current, 0) else current
