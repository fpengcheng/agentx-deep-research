"""Minimal Blue-side revision planning."""

from __future__ import annotations

from open_deep_research.verifier.schemas import (
    AtomicClaim,
    BoundEvidence,
    ClaimEvidenceBinding,
    RedVerdict,
    RevisionAction,
)

MAX_CITATION_EVIDENCE_PER_CLAIM = 2


def _evidence_ids(binding: ClaimEvidenceBinding) -> list[str]:
    return [evidence.evidence_id for evidence in binding.bound_evidence]


def _citation_evidence_ids(binding: ClaimEvidenceBinding) -> list[str]:
    """Return a small, claim-local citation set ordered by citation safety and relevance."""

    def _rank(evidence: BoundEvidence) -> tuple[int, float, float, float, str]:
        citation_safe_rank = 1 if evidence.citation_safe is not False else 0
        writer_rank = 1 if evidence.selected_for_writer else 0
        relevance = float(evidence.relevance_score or evidence.mmr_score or 0.0)
        quality = float(evidence.source_quality_score or 0.0)
        return (
            citation_safe_rank,
            relevance,
            quality,
            float(writer_rank),
            evidence.evidence_id,
        )

    deduped: dict[str, BoundEvidence] = {}
    for evidence in binding.bound_evidence:
        deduped.setdefault(evidence.evidence_id, evidence)
    ranked = sorted(deduped.values(), key=_rank, reverse=True)
    return [
        evidence.evidence_id
        for evidence in ranked[:MAX_CITATION_EVIDENCE_PER_CLAIM]
    ]


def _v3_required_action(action: str) -> str:
    """Map legacy executor actions to the v3 Blue action vocabulary."""

    if action in {"VERIFY", "ADD_CITATION"}:
        return "keep_with_citation"
    if action == "MODIFY":
        return "downgrade_claim"
    if action == "DELETE":
        return "delete_claim"
    return "repair_with_new_evidence"


def generate_revision_actions(
    *,
    claims: list[AtomicClaim],
    bindings: list[ClaimEvidenceBinding],
    verdicts: list[RedVerdict],
    max_claims_to_revise: int,
) -> list[RevisionAction]:
    """Generate minimal revision actions from Red verdicts."""

    claims_by_id = {claim.claim_id: claim for claim in claims}
    bindings_by_id = {binding.claim_id: binding for binding in bindings}

    actions: list[RevisionAction] = []
    revision_count = 0
    for verdict in verdicts:
        claim = claims_by_id[verdict.claim_id]
        binding = bindings_by_id[verdict.claim_id]
        evidence_ids = _evidence_ids(binding)
        citation_evidence_ids = _citation_evidence_ids(binding)
        if verdict.verdict == "supported":
            if (
                evidence_ids
                and claim.requires_citation
                and not claim.citation_markers
                and binding.binding_method != "active_search"
            ):
                actions.append(
                    RevisionAction(
                        claim_id=claim.claim_id,
                        action="ADD_CITATION",
                        required_action=_v3_required_action("ADD_CITATION"),
                        old_text=claim.source_sentence,
                        evidence_ids=citation_evidence_ids,
                        reason=verdict.reason,
                        start_char=claim.start_char,
                        end_char=claim.end_char,
                    )
                )
                continue
            actions.append(
                RevisionAction(
                    claim_id=claim.claim_id,
                    action="VERIFY",
                    required_action=_v3_required_action("VERIFY"),
                    old_text=claim.source_sentence,
                    reason=verdict.reason,
                    start_char=claim.start_char,
                    end_char=claim.end_char,
                )
            )
            continue

        if verdict.verdict in {"unsupported", "contradicted", "source_constraint_violation"}:
            if revision_count >= max_claims_to_revise:
                actions.append(
                    RevisionAction(
                        claim_id=claim.claim_id,
                        action="NEEDS_HUMAN_REVIEW",
                        required_action=_v3_required_action("NEEDS_HUMAN_REVIEW"),
                        old_text=claim.source_sentence,
                        evidence_ids=evidence_ids,
                        reason="Revision budget exhausted; manual review required.",
                        start_char=claim.start_char,
                        end_char=claim.end_char,
                    )
                )
                continue
            action = "DELETE"
            new_text = None
            if verdict.verdict == "unsupported" and verdict.confidence < 0.8:
                action = "MODIFY"
                new_text = (
                    "The available evidence does not establish this claim with "
                    "enough confidence."
                )
            actions.append(
                RevisionAction(
                    claim_id=claim.claim_id,
                    action=action,
                    required_action=_v3_required_action(action),
                    old_text=claim.source_sentence,
                    new_text=new_text,
                    evidence_ids=evidence_ids if action == "MODIFY" else [],
                    reason=verdict.reason,
                    start_char=claim.start_char,
                    end_char=claim.end_char,
                )
            )
            revision_count += 1
            continue

        if revision_count >= max_claims_to_revise:
            actions.append(
                RevisionAction(
                    claim_id=claim.claim_id,
                    action="NEEDS_HUMAN_REVIEW",
                    required_action=_v3_required_action("NEEDS_HUMAN_REVIEW"),
                    old_text=claim.source_sentence,
                    evidence_ids=evidence_ids,
                    reason="Revision budget exhausted; manual review required.",
                    start_char=claim.start_char,
                    end_char=claim.end_char,
                )
            )
            continue

        if evidence_ids and not claim.citation_markers:
            actions.append(
                RevisionAction(
                    claim_id=claim.claim_id,
                        action="ADD_CITATION",
                        required_action=_v3_required_action("ADD_CITATION"),
                        old_text=claim.source_sentence,
                        evidence_ids=citation_evidence_ids,
                        reason=verdict.reason,
                        start_char=claim.start_char,
                        end_char=claim.end_char,
                )
            )
            continue

        if verdict.verdict == "weakly_supported":
            hedged_text = claim.claim_text
            if not hedged_text.lower().startswith(("likely", "possibly", "based on the available evidence")):
                hedged_text = f"Based on the available evidence, {claim.claim_text[0].lower()}{claim.claim_text[1:]}" if len(claim.claim_text) > 1 else claim.claim_text
            actions.append(
                RevisionAction(
                    claim_id=claim.claim_id,
                    action="MODIFY",
                    required_action=_v3_required_action("MODIFY"),
                    old_text=claim.source_sentence,
                    new_text=hedged_text,
                    evidence_ids=evidence_ids,
                    reason=verdict.reason,
                    start_char=claim.start_char,
                    end_char=claim.end_char,
                )
            )
            revision_count += 1
            continue

        actions.append(
            RevisionAction(
                claim_id=claim.claim_id,
                action="NEEDS_HUMAN_REVIEW",
                required_action=_v3_required_action("NEEDS_HUMAN_REVIEW"),
                old_text=claim.source_sentence,
                evidence_ids=evidence_ids,
                reason=verdict.reason,
                start_char=claim.start_char,
                end_char=claim.end_char,
            )
        )

    return actions
