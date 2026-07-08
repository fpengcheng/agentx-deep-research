"""Deterministic claim risk scanning."""

from __future__ import annotations

from open_deep_research.verifier.schemas import AtomicClaim, ClaimEvidenceBinding, RuleScanResult

OVERCLAIM_KEYWORDS = {
    "显著",
    "大多数",
    "完全",
    "必然",
    "首次",
    "唯一",
    "证明",
    "彻底",
    "所有",
    "从根本上",
    "state-of-the-art",
    "best",
    "always",
    "never",
}


def scan_claim_risks(
    claims: list[AtomicClaim],
    bindings: list[ClaimEvidenceBinding],
) -> list[RuleScanResult]:
    """Scan claims for deterministic verifier risk signals."""

    bindings_by_id = {binding.claim_id: binding for binding in bindings}
    results: list[RuleScanResult] = []

    for claim in claims:
        binding = bindings_by_id[claim.claim_id]
        flags: list[str] = []
        risk_score = 0.0

        if not binding.bound_evidence:
            flags.append("no_evidence")
            risk_score += 1.0
        if binding.missing_citations:
            flags.append("citation_missing")
            risk_score += 0.7
        if any(evidence.evidence_quality in {"low", "none"} for evidence in binding.bound_evidence):
            flags.append("low_quality_evidence")
            risk_score += 0.5
        if any(
            evidence.evidence_quality == "source_constraint_violation"
            for evidence in binding.bound_evidence
        ):
            flags.append("source_constraint_violation")
            risk_score += 0.8
        if any(evidence.citation_safe is False for evidence in binding.bound_evidence):
            flags.append("citation_unsafe_source")
            risk_score += 0.5
        if any(
            evidence.source_quality_score is not None
            and evidence.source_quality_score < 0.5
            for evidence in binding.bound_evidence
        ):
            flags.append("low_source_quality")
            risk_score += 0.4
        if any(evidence.fallback_used for evidence in binding.bound_evidence):
            flags.append("fallback_evidence")
            risk_score += 0.4
        if any(not evidence.selected_for_writer for evidence in binding.bound_evidence):
            flags.append("not_selected_for_writer")
            risk_score += 0.2
        if claim.risk_level == "high":
            flags.append("high_risk_claim")
            risk_score += 0.3
        if claim.requires_citation and not claim.citation_markers:
            flags.append("citation_required")
            risk_score += 0.2
        lowered = claim.claim_text.lower()
        if any(keyword in lowered or keyword in claim.claim_text for keyword in OVERCLAIM_KEYWORDS):
            flags.append("overclaim_risk")
            risk_score += 0.4

        results.append(
            RuleScanResult(
                claim_id=claim.claim_id,
                flags=flags,
                risk_score=round(risk_score, 3),
                need_llm_review=bool(flags),
            )
        )

    return results
