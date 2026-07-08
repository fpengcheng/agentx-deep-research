"""Selective Red-side fact review for risky claims."""

from __future__ import annotations

import json
import re
from typing import Any

from langchain_core.messages import AIMessage, HumanMessage
from langchain_core.runnables import RunnableConfig

from open_deep_research.configuration import Configuration
from open_deep_research.utils import (
    build_chat_model,
    get_api_key_for_model,
    get_structured_output_kwargs,
    prepare_structured_output_messages,
)
from open_deep_research.verifier.schemas import (
    AtomicClaim,
    ClaimEvidenceBinding,
    RedVerdict,
    RuleScanResult,
)

VERDICT_ALIASES = {
    "supported": "supported",
    "support": "supported",
    "weakly_supported": "weakly_supported",
    "weakly supported": "weakly_supported",
    "partially_supported": "weakly_supported",
    "partial_support": "weakly_supported",
    "unsupported": "unsupported",
    "not_supported": "unsupported",
    "not supported": "unsupported",
    "contradicted": "contradicted",
    "contradiction": "contradicted",
    "refuted": "contradicted",
    "needs_more_context": "needs_more_context",
    "needs more context": "needs_more_context",
    "source_constraint_violation": "source_constraint_violation",
    "source constraint violation": "source_constraint_violation",
}
SEVERITY_ALIASES = {
    "none": "none",
    "low": "low",
    "medium": "medium",
    "moderate": "medium",
    "high": "high",
    "critical": "high",
}
ACTION_ALIASES = {
    "verify": "VERIFY",
    "supported": "VERIFY",
    "modify": "MODIFY",
    "revise": "MODIFY",
    "edit": "MODIFY",
    "delete": "DELETE",
    "remove": "DELETE",
    "add_citation": "ADD_CITATION",
    "add citation": "ADD_CITATION",
    "needs_human_review": "NEEDS_HUMAN_REVIEW",
    "needs human review": "NEEDS_HUMAN_REVIEW",
    "human_review": "NEEDS_HUMAN_REVIEW",
}
JSON_BLOCK_RE = re.compile(r"```(?:json)?\s*(\{.*\})\s*```", re.DOTALL | re.IGNORECASE)


def _normalize_token(value: str) -> str:
    return value.strip().lower().replace("-", "_")


def _extract_json_payload(content: Any) -> dict[str, Any]:
    text = content if isinstance(content, str) else str(content)
    stripped = text.strip()
    if stripped.startswith("{") and stripped.endswith("}"):
        return json.loads(stripped)
    block_match = JSON_BLOCK_RE.search(text)
    if block_match:
        return json.loads(block_match.group(1))
    start = text.find("{")
    end = text.rfind("}")
    if start >= 0 and end > start:
        return json.loads(text[start : end + 1])
    raise ValueError(f"Could not locate JSON object in model output: {text}")


def _normalize_issue_type(
    raw_issue_type: Any,
    *,
    verdict: str,
    rule_flags: list[str],
) -> str:
    if raw_issue_type:
        normalized = _normalize_token(str(raw_issue_type))
        if normalized in {"overclaim_risk", "overclaim"}:
            return "overclaim"
        if normalized in {"citation_missing", "citation_mismatch"}:
            return "citation_mismatch"
        if normalized in {"needs_more_context", "insufficient_context"}:
            return "needs_more_context"
        if normalized in {"source_constraint_violation", "source_constraint"}:
            return "source_constraint_violation"
        if normalized == "contradiction":
            return "contradicted"
        return normalized
    normalized_flags = {_normalize_token(flag) for flag in rule_flags}
    if "no_evidence" in normalized_flags:
        return "no_evidence"
    if {"citation_missing", "citation_mismatch"} & normalized_flags:
        return "citation_mismatch"
    if "overclaim_risk" in normalized_flags:
        return "overclaim"
    if "low_quality_evidence" in normalized_flags:
        return "low_quality_evidence"
    if "source_constraint_violation" in normalized_flags:
        return "source_constraint_violation"
    if "needs_more_context" in normalized_flags:
        return "needs_more_context"
    if verdict == "supported":
        return "none"
    if verdict == "contradicted":
        return "contradicted"
    return "unsupported"


def _normalize_severity(
    raw_severity: Any,
    *,
    verdict: str,
    issue_type: str,
) -> str:
    if raw_severity:
        return SEVERITY_ALIASES.get(_normalize_token(str(raw_severity)), "medium")
    if verdict == "supported":
        return "none"
    if issue_type in {
        "no_evidence",
        "citation_mismatch",
        "contradicted",
        "needs_more_context",
        "source_constraint_violation",
    }:
        return "high"
    if issue_type in {"overclaim", "low_quality_evidence"} or verdict == "weakly_supported":
        return "medium"
    return "high"


def _normalize_suggested_action(
    raw_action: Any,
    *,
    verdict: str,
    issue_type: str,
) -> str:
    if raw_action:
        normalized = ACTION_ALIASES.get(_normalize_token(str(raw_action)))
        if normalized:
            return normalized
    if verdict == "supported":
        return "VERIFY"
    if verdict == "weakly_supported":
        return "MODIFY"
    if verdict in {"needs_more_context", "source_constraint_violation"}:
        return "NEEDS_HUMAN_REVIEW"
    if issue_type == "citation_mismatch":
        return "ADD_CITATION"
    return "NEEDS_HUMAN_REVIEW"


def _normalize_confidence(
    raw_confidence: Any,
    *,
    verdict: str,
    issue_type: str,
) -> float:
    if raw_confidence is not None:
        try:
            return max(0.0, min(1.0, float(raw_confidence)))
        except (TypeError, ValueError):
            pass
    if verdict == "supported":
        return 0.8
    if verdict == "weakly_supported":
        return 0.7
    if issue_type in {"no_evidence", "contradicted"}:
        return 0.9
    return 0.8


def _normalize_reason(raw_reason: Any, *, verdict: str, issue_type: str) -> str:
    if raw_reason:
        return str(raw_reason).strip()
    if issue_type == "no_evidence":
        return "No bound evidence was found for this claim."
    if issue_type == "overclaim":
        return "The claim overstates what the bound evidence supports."
    if issue_type == "citation_mismatch":
        return "The current citation support is incomplete or mismatched for this claim."
    if issue_type == "needs_more_context":
        return "The bound evidence lacks enough context to verify this claim."
    if issue_type == "source_constraint_violation":
        return "The current support violates the source constraints for this claim."
    if verdict == "supported":
        return "The bound evidence supports this claim."
    return "The bound evidence does not sufficiently support this claim."


def normalize_red_verdict_payload(
    payload: dict[str, Any],
    *,
    claim_id: str,
) -> RedVerdict:
    """Normalize near-miss model JSON into a valid RedVerdict when safe."""

    normalized_payload = {
        "claim_id": payload.get("claim_id") or payload.get("claimId") or payload.get("claimID") or claim_id,
        "verdict": payload.get("verdict"),
        "issue_type": payload.get("issue_type") or payload.get("issueType"),
        "severity": payload.get("severity"),
        "reason": payload.get("reason") or payload.get("reasoning"),
        "suggested_action": payload.get("suggested_action") or payload.get("suggestedAction"),
        "confidence": payload.get("confidence"),
        "rule_flags": payload.get("rule_flags") or payload.get("ruleFlags") or [],
    }

    raw_verdict = normalized_payload.get("verdict")
    if not raw_verdict:
        raise ValueError("verdict missing from RedVerdict payload")
    verdict = VERDICT_ALIASES.get(_normalize_token(str(raw_verdict)))
    if verdict is None:
        raise ValueError(f"Unsupported verdict value: {raw_verdict}")

    rule_flags = [str(flag) for flag in normalized_payload.get("rule_flags", [])]
    issue_type = _normalize_issue_type(
        normalized_payload.get("issue_type"),
        verdict=verdict,
        rule_flags=rule_flags,
    )
    severity = _normalize_severity(
        normalized_payload.get("severity"),
        verdict=verdict,
        issue_type=issue_type,
    )
    suggested_action = _normalize_suggested_action(
        normalized_payload.get("suggested_action"),
        verdict=verdict,
        issue_type=issue_type,
    )
    reason = _normalize_reason(
        normalized_payload.get("reason"),
        verdict=verdict,
        issue_type=issue_type,
    )
    confidence = _normalize_confidence(
        normalized_payload.get("confidence"),
        verdict=verdict,
        issue_type=issue_type,
    )

    return RedVerdict.model_validate(
        {
            "claim_id": normalized_payload["claim_id"],
            "verdict": verdict,
            "issue_type": issue_type,
            "severity": severity,
            "reason": reason,
            "suggested_action": suggested_action,
            "confidence": confidence,
        }
    )


def _build_red_verdict_prompt(
    *,
    claim: AtomicClaim,
    rule_result: RuleScanResult,
    evidence_text: str,
) -> str:
    return "\n".join(
        [
            "You are the Red verifier for an evidence-backed research report.",
            "Judge whether the claim is supported by the bound evidence only.",
            "Use the provided evidence conservatively and avoid adding outside knowledge.",
            "Return exactly one JSON object and nothing else.",
            "The JSON object must contain these required fields:",
            "claim_id, verdict, issue_type, severity, reason, suggested_action, confidence",
            "Allowed verdict values: supported, weakly_supported, unsupported, contradicted, needs_more_context, source_constraint_violation.",
            "Allowed severity values: none, low, medium, high.",
            "Allowed suggested_action values: VERIFY, MODIFY, DELETE, ADD_CITATION, NEEDS_HUMAN_REVIEW.",
            'Example JSON: {"claim_id":"C1","verdict":"unsupported","issue_type":"overclaim","severity":"medium","reason":"The bound evidence does not support the strength of the claim.","suggested_action":"MODIFY","confidence":0.82}',
            "",
            f"Claim ID: {claim.claim_id}",
            f"Claim: {claim.claim_text}",
            f"Section: {claim.section or ''}",
            f"Rule Flags: {', '.join(rule_result.flags) or '(none)'}",
            "",
            "Bound Evidence:",
            evidence_text,
        ]
    )


def _default_supported_verdict(claim_id: str) -> RedVerdict:
    return RedVerdict(
        claim_id=claim_id,
        verdict="supported",
        issue_type="none",
        severity="none",
        reason="Low-risk claim skipped by selective verifier.",
        suggested_action="VERIFY",
        confidence=0.9,
    )


def _heuristic_no_evidence_verdict(claim_id: str) -> RedVerdict:
    return RedVerdict(
        claim_id=claim_id,
        verdict="unsupported",
        issue_type="no_evidence",
        severity="high",
        reason="No bound evidence was found for this claim.",
        suggested_action="NEEDS_HUMAN_REVIEW",
        confidence=0.95,
    )


def _trim_evidence_text(text: str, *, max_chars: int) -> str:
    normalized = " ".join((text or "").split())
    if len(normalized) <= max_chars:
        return normalized
    clipped = normalized[: max_chars - 3].rstrip()
    return clipped + "..."


async def review_claims_with_red_agent(
    *,
    claims: list[AtomicClaim],
    bindings: list[ClaimEvidenceBinding],
    rule_results: list[RuleScanResult],
    config: RunnableConfig,
) -> list[RedVerdict]:
    """Review risky claims with an LLM and default low-risk claims to supported."""

    configurable = Configuration.from_runnable_config(config)
    use_manual_json_parse = bool(
        get_structured_output_kwargs(configurable.final_report_model).get("method") == "json_mode"
    )
    bindings_by_id = {binding.claim_id: binding for binding in bindings}
    rules_by_id = {rule.claim_id: rule for rule in rule_results}

    risky_claim_ids = [
        rule.claim_id
        for rule in sorted(rule_results, key=lambda item: item.risk_score, reverse=True)
        if (not configurable.red_blue_verify_only_risky_claims or rule.need_llm_review)
    ][: configurable.red_blue_max_claims_to_verify]

    verdicts: list[RedVerdict] = []
    structured_model = None
    raw_model = None

    for claim in claims:
        rule_result = rules_by_id[claim.claim_id]
        binding = bindings_by_id[claim.claim_id]
        if claim.claim_id not in risky_claim_ids:
            verdicts.append(_default_supported_verdict(claim.claim_id))
            continue
        if not binding.bound_evidence:
            verdicts.append(_heuristic_no_evidence_verdict(claim.claim_id))
            continue

        evidence_text = "\n\n".join(
            [
                "\n".join(
                    [
                        f"Evidence ID: {evidence.evidence_id}",
                        f"Quality: {evidence.evidence_quality}",
                        f"URL: {evidence.source_url or ''}",
                        _trim_evidence_text(
                            evidence.chunk_text,
                            max_chars=configurable.red_blue_max_evidence_chars_per_chunk,
                        ),
                    ]
                )
                for evidence in binding.bound_evidence[
                    : configurable.red_blue_max_bound_evidence_per_claim
                ]
            ]
        )
        prompt = _build_red_verdict_prompt(
            claim=claim,
            rule_result=rule_result,
            evidence_text=evidence_text,
        )
        request_messages = prepare_structured_output_messages(
            configurable.final_report_model,
            [HumanMessage(content=prompt)],
        )
        if use_manual_json_parse:
            if raw_model is None:
                raw_model = build_chat_model(
                    configurable.final_report_model,
                    configurable.final_report_model_max_tokens,
                    get_api_key_for_model(configurable.final_report_model, config),
                    tags=["langsmith:nostream"],
                ).with_retry(
                    stop_after_attempt=configurable.max_structured_output_retries
                )
            raw_response = await raw_model.ainvoke(request_messages)
            response_content = (
                raw_response.content if isinstance(raw_response, AIMessage) else raw_response
            )
            verdict = normalize_red_verdict_payload(
                _extract_json_payload(response_content),
                claim_id=claim.claim_id,
            )
        else:
            if structured_model is None:
                structured_model = (
                    build_chat_model(
                        configurable.final_report_model,
                        configurable.final_report_model_max_tokens,
                        get_api_key_for_model(configurable.final_report_model, config),
                        tags=["langsmith:nostream"],
                    )
                    .with_structured_output(
                        RedVerdict,
                        **get_structured_output_kwargs(configurable.final_report_model),
                    )
                    .with_retry(stop_after_attempt=configurable.max_structured_output_retries)
                )
            verdict = await structured_model.ainvoke(request_messages)
        verdicts.append(verdict)

    return verdicts
