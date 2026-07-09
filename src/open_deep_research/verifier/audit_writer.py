"""Write Red-Blue audit payloads."""

from __future__ import annotations

from collections import Counter
from typing import Any

from open_deep_research.verifier.coverage_audit import (
    build_coverage_verdicts,
    build_section_unsupported_density,
)
from open_deep_research.verifier.schemas import (
    ActiveSearchResult,
    AtomicClaim,
    ClaimEvidenceBinding,
    IterativeRetrievalResult,
    RedVerdict,
    RevisionAction,
    RuleScanResult,
)


def _claim_support_set_summary(claim_support_sets: dict[str, Any] | None) -> dict[str, Any]:
    if not isinstance(claim_support_sets, dict):
        return {}
    summary = claim_support_sets.get("summary")
    return summary if isinstance(summary, dict) else {}


def _index_claim_support_sets(
    claim_support_sets: dict[str, Any] | None,
) -> tuple[dict[str, list[dict[str, Any]]], dict[str, list[dict[str, Any]]]]:
    by_claim_id: dict[str, list[dict[str, Any]]] = {}
    by_chunk_id: dict[str, list[dict[str, Any]]] = {}
    if not isinstance(claim_support_sets, dict):
        return by_claim_id, by_chunk_id
    raw_sets = claim_support_sets.get("support_sets")
    if not isinstance(raw_sets, list):
        return by_claim_id, by_chunk_id
    for raw_set in raw_sets:
        if not isinstance(raw_set, dict):
            continue
        claim_id = str(raw_set.get("claim_id") or "")
        if claim_id:
            by_claim_id.setdefault(claim_id, []).append(raw_set)
        for chunk_id in raw_set.get("primary_chunk_ids") or []:
            if chunk_id:
                by_chunk_id.setdefault(str(chunk_id), []).append(raw_set)
        for marker in raw_set.get("citation_markers") or []:
            if not isinstance(marker, dict):
                continue
            chunk_id = marker.get("primary_chunk_id")
            if chunk_id:
                by_chunk_id.setdefault(str(chunk_id), []).append(raw_set)
    return by_claim_id, by_chunk_id


def _support_sets_for_claim(
    *,
    claim: AtomicClaim,
    support_sets_by_claim_id: dict[str, list[dict[str, Any]]],
    support_sets_by_chunk_id: dict[str, list[dict[str, Any]]],
) -> list[dict[str, Any]]:
    matched: list[dict[str, Any]] = []
    matched.extend(support_sets_by_claim_id.get(claim.claim_id, []))
    for marker in claim.citation_markers or []:
        marker_text = str(marker)
        chunk_id = (
            marker_text.removeprefix("[[cite:")
            .removeprefix("[")
            .removesuffix("]]")
            .removesuffix("]")
        )
        matched.extend(support_sets_by_chunk_id.get(chunk_id, []))
    seen: set[str] = set()
    deduped: list[dict[str, Any]] = []
    for item in matched:
        key = str(item.get("support_set_id") or item.get("claim_id") or id(item))
        if key in seen:
            continue
        seen.add(key)
        deduped.append(item)
    return deduped


def build_red_blue_audit(
    *,
    schema_version: str,
    pipeline_version: str,
    run_id: str,
    red_blue_mode: str,
    config_snapshot: dict[str, Any],
    claims: list[AtomicClaim],
    bindings: list[ClaimEvidenceBinding],
    rule_results: list[RuleScanResult],
    verdicts: list[RedVerdict],
    revision_actions: list[RevisionAction],
    before_report_path: str,
    after_report_path: str,
    status: str,
    latency_seconds: float,
    active_search_result: ActiveSearchResult | None = None,
    iterative_retrieval_result: IterativeRetrievalResult | None = None,
    initial_verdicts: list[RedVerdict] | None = None,
    initial_revision_actions: list[RevisionAction] | None = None,
    coverage_trace: dict[str, Any] | None = None,
    final_report_coverage_map: dict[str, Any] | None = None,
    claim_support_sets: dict[str, Any] | None = None,
    error: str | None = None,
) -> dict[str, Any]:
    """Build the final audit JSON payload."""

    action_counts = Counter(action.action for action in revision_actions)
    verdict_counts = Counter(verdict.verdict for verdict in verdicts)
    claims_with_citation = len([claim for claim in claims if claim.citation_markers])
    total_claims = len(claims)
    binding_metrics = _build_binding_metrics(claims=claims, bindings=bindings)
    claim_audits: list[dict[str, Any]] = []
    bindings_by_id = {binding.claim_id: binding for binding in bindings}
    rules_by_id = {rule.claim_id: rule for rule in rule_results}
    verdicts_by_id = {verdict.claim_id: verdict for verdict in verdicts}
    actions_by_id = {action.claim_id: action for action in revision_actions}
    initial_verdicts_by_id = {
        verdict.claim_id: verdict for verdict in (initial_verdicts or verdicts)
    }
    initial_actions_by_id = {
        action.claim_id: action
        for action in (initial_revision_actions or revision_actions)
    }
    active_search_records_by_id = {
        record.claim_id: record
        for record in (active_search_result.records if active_search_result else [])
    }
    claim_gap_repair_records = [
        record
        for record in (active_search_result.records if active_search_result else [])
        if record.source_stage == "claim_level_gap_repair"
    ]
    iterative_claim_gap_repair_records = []
    iterative_events_by_claim_id: dict[str, list[dict[str, Any]]] = {}
    if iterative_retrieval_result:
        for round_record in iterative_retrieval_result.rounds:
            for claim_record in round_record.claim_records:
                if claim_record.source_stage == "claim_level_gap_repair":
                    iterative_claim_gap_repair_records.append(claim_record)
                iterative_events_by_claim_id.setdefault(claim_record.claim_id, []).append(
                    {
                        "round_index": round_record.round_index,
                        "query": claim_record.query,
                        "search_provider": claim_record.search_provider,
                        "retrieval_status": claim_record.retrieval_status,
                        "new_evidence_ids": claim_record.new_evidence_ids,
                        "repair_reason": claim_record.repair_reason,
                        "source_stage": claim_record.source_stage,
                        "verdict_before_search": claim_record.verdict_before_search,
                        "verdict_after_search": claim_record.verdict_after_search,
                        "action_before_search": claim_record.action_before_search,
                        "action_after_search": claim_record.action_after_search,
                        "error": claim_record.error,
                        "stop_reason": round_record.stop_reason,
                    }
                )
    support_sets_by_claim_id, support_sets_by_chunk_id = _index_claim_support_sets(
        claim_support_sets
    )

    for claim in claims:
        active_search_record = active_search_records_by_id.get(claim.claim_id)
        initial_verdict = initial_verdicts_by_id.get(claim.claim_id)
        final_verdict = verdicts_by_id.get(claim.claim_id)
        initial_action = initial_actions_by_id.get(claim.claim_id)
        final_action = actions_by_id.get(claim.claim_id)
        matched_support_sets = _support_sets_for_claim(
            claim=claim,
            support_sets_by_claim_id=support_sets_by_claim_id,
            support_sets_by_chunk_id=support_sets_by_chunk_id,
        )
        claim_audits.append(
            {
                "claim": claim.model_dump(mode="json"),
                "claim_support_sets": matched_support_sets,
                "binding": bindings_by_id.get(claim.claim_id).model_dump(mode="json")
                if claim.claim_id in bindings_by_id
                else None,
                "rule_scan": rules_by_id.get(claim.claim_id).model_dump(mode="json")
                if claim.claim_id in rules_by_id
                else None,
                "red_verdict": final_verdict.model_dump(mode="json")
                if final_verdict
                else None,
                "revision_action": final_action.model_dump(mode="json")
                if final_action
                else None,
                "active_search_used": active_search_record is not None,
                "active_search_query": active_search_record.query
                if active_search_record
                else None,
                "active_search_repair_reason": active_search_record.repair_reason
                if active_search_record
                else None,
                "active_search_source_stage": active_search_record.source_stage
                if active_search_record
                else None,
                "new_evidence_ids": active_search_record.new_evidence_ids
                if active_search_record
                else [],
                "verdict_before_search": initial_verdict.model_dump(mode="json")
                if initial_verdict
                else None,
                "verdict_after_search": final_verdict.model_dump(mode="json")
                if final_verdict
                else None,
                "action_before_search": initial_action.model_dump(mode="json")
                if initial_action
                else None,
                "action_after_search": final_action.model_dump(mode="json")
                if final_action
                else None,
                "iterative_retrieval_events": iterative_events_by_claim_id.get(
                    claim.claim_id, []
                ),
            }
        )

    active_search_success_count = 0
    active_search_error_count = 0
    if active_search_result:
        active_search_success_count = len(
            [
                record
                for record in active_search_result.records
                if record.retrieval_status == "success"
                and not record.error
            ]
        )
        active_search_error_count = len(
            [record for record in active_search_result.records if record.error]
        )
    claim_gap_repair_success_count = len(
        [
            record
            for record in claim_gap_repair_records
            if record.retrieval_status == "success"
            and record.new_evidence_ids
            and not record.error
        ]
    )
    iterative_claim_gap_repair_success_count = len(
        [
            record
            for record in iterative_claim_gap_repair_records
            if record.retrieval_status == "success"
            and record.new_evidence_ids
            and not record.error
        ]
    )
    claim_gap_repair_attempt_count = (
        len(claim_gap_repair_records) + len(iterative_claim_gap_repair_records)
    )
    claim_gap_repair_success_count += iterative_claim_gap_repair_success_count
    active_search_budget = (
        active_search_result.budget
        if active_search_result and active_search_result.budget
        else {}
    )
    repair_metrics = _build_repair_metrics(
        claims=claims,
        initial_verdicts=list(initial_verdicts_by_id.values()),
        final_verdicts=verdicts,
        final_actions=revision_actions,
        claim_gap_repair_records=claim_gap_repair_records,
        iterative_claim_gap_repair_records=iterative_claim_gap_repair_records,
    )
    gap_repair_success_rate = _safe_ratio(
        claim_gap_repair_success_count,
        claim_gap_repair_attempt_count,
    )

    section_unsupported_density = build_section_unsupported_density(
        claims=claims,
        verdicts=verdicts,
    )
    coverage_verdicts = build_coverage_verdicts(
        coverage_trace=coverage_trace,
        final_report_coverage_map=final_report_coverage_map,
        claims=claims,
        verdicts=verdicts,
    )
    support_set_summary = _claim_support_set_summary(claim_support_sets)
    audit = {
        "schema_version": schema_version,
        "pipeline_version": pipeline_version,
        "run_id": run_id,
        "red_blue_mode": red_blue_mode,
        "status": status,
        "config_snapshot": config_snapshot,
        "claim_binding_summary": _build_claim_binding_summary(bindings),
        "summary": {
            "total_claims": total_claims,
            "claim_count": total_claims,
            "claims_with_citation": claims_with_citation,
            "citation_coverage": round(claims_with_citation / total_claims, 3)
            if total_claims
            else 0.0,
            **binding_metrics,
            "supported_claims": verdict_counts.get("supported", 0),
            "weakly_supported_claims": verdict_counts.get("weakly_supported", 0),
            "unsupported_claims": verdict_counts.get("unsupported", 0),
            "contradicted_claims": verdict_counts.get("contradicted", 0),
            "unsupported_claim_rate": round(
                verdict_counts.get("unsupported", 0) / total_claims, 3
            )
            if total_claims
            else 0.0,
            "section_unsupported_density": section_unsupported_density,
            "coverage_aware": bool(final_report_coverage_map),
            "claim_support_set_aware": bool(support_set_summary.get("support_set_count")),
            "claim_support_set_count": support_set_summary.get("support_set_count", 0),
            "claim_support_set_primary_evidence_count": support_set_summary.get(
                "primary_evidence_count",
                0,
            ),
            "claim_support_set_supporting_evidence_count": support_set_summary.get(
                "supporting_evidence_count",
                0,
            ),
            "coverage_items_reviewed": len(coverage_verdicts),
            "revision_action_counts": dict(action_counts),
            "latency_seconds": round(latency_seconds, 3),
            "estimated_cost": 0.0,
            "active_search_enabled": bool(active_search_result and active_search_result.enabled),
            "active_search_candidate_claims": (
                active_search_result.total_candidate_claims if active_search_result else 0
            ),
            "active_search_count": (
                active_search_result.searched_claims if active_search_result else 0
            ),
            "active_search_success_count": active_search_success_count,
            "active_search_error_count": active_search_error_count,
            "claim_level_gap_repair_enabled": bool(claim_gap_repair_attempt_count),
            "claim_level_gap_repair_attempt_count": claim_gap_repair_attempt_count,
            "claim_level_gap_repair_success_count": claim_gap_repair_success_count,
            "claim_level_gap_repair_success_rate": gap_repair_success_rate,
            "gap_repair_attempt_count": claim_gap_repair_attempt_count,
            "gap_repair_success_count": claim_gap_repair_success_count,
            "gap_repair_success_rate": gap_repair_success_rate,
            "active_search_budget": active_search_budget,
            "max_claims_to_repair": config_snapshot.get("max_claims_to_repair"),
            "max_searches_per_claim": config_snapshot.get("max_searches_per_claim"),
            "max_total_active_search": config_snapshot.get("max_total_active_search"),
            "max_iterative_retrieval_rounds": config_snapshot.get(
                "max_iterative_retrieval_rounds"
            ),
            **repair_metrics,
            "iterative_retrieval_enabled": bool(
                iterative_retrieval_result and iterative_retrieval_result.enabled
            ),
            "iterative_retrieval_rounds": (
                iterative_retrieval_result.total_rounds
                if iterative_retrieval_result
                else 0
            ),
            "iterative_retrieval_stop_reason": (
                iterative_retrieval_result.stop_reason
                if iterative_retrieval_result
                else None
            ),
        },
        "before_report_path": before_report_path,
        "after_report_path": after_report_path,
        "coverage_trace": coverage_trace,
        "final_report_coverage_map": final_report_coverage_map,
        "claim_support_sets": claim_support_sets,
        "coverage_verdicts": coverage_verdicts,
        "section_unsupported_density": section_unsupported_density,
        "claim_audits": claim_audits,
    }
    if error is not None:
        audit["error"] = error
    return audit


def _build_binding_metrics(
    *,
    claims: list[AtomicClaim],
    bindings: list[ClaimEvidenceBinding],
) -> dict[str, Any]:
    bindings_by_id = {binding.claim_id: binding for binding in bindings}
    method_counts: Counter[str] = Counter()
    bound_by_marker = 0
    bound_by_retriever = 0
    bound_by_legacy = 0
    bound_by_active_search = 0
    without_binding = 0
    for claim in claims:
        binding = bindings_by_id.get(claim.claim_id)
        if binding is None or not binding.bound_evidence:
            without_binding += 1
            method_counts["none"] += 1
            continue
        method = _normalize_binding_method(str(binding.binding_method or "none"))
        method_counts[method] += 1
        if method == "citation_marker":
            bound_by_marker += 1
        elif method == "chunk_retriever":
            bound_by_retriever += 1
        elif method == "active_search":
            bound_by_active_search += 1
        elif method == "legacy_evidence":
            bound_by_legacy += 1

    return {
        "claims_requiring_citation": len(claims),
        "claims_bound_by_marker": bound_by_marker,
        "claims_bound_by_retriever": bound_by_retriever,
        "claims_bound_by_legacy": bound_by_legacy,
        "claims_bound_by_active_search": bound_by_active_search,
        "claims_without_binding": without_binding,
        "binding_method_counts": dict(method_counts),
    }


def _build_claim_binding_summary(
    bindings: list[ClaimEvidenceBinding],
) -> dict[str, Any]:
    status_counts = Counter(binding.status for binding in bindings)
    method_counts = Counter(binding.binding_method for binding in bindings)
    return {
        "total_claims": len(bindings),
        "bound": status_counts.get("bound", 0),
        "no_support": status_counts.get("no_support", 0),
        "retrieval_error": status_counts.get("retrieval_error", 0),
        "marker_invalid": status_counts.get("marker_invalid", 0),
        "hybrid": method_counts.get("chunk_retriever", 0),
        "fts_fallback": method_counts.get("fts_fallback", 0),
        "active_search": method_counts.get("active_search", 0),
        "legacy_evidence": method_counts.get("legacy_evidence", 0),
        "citation_marker": method_counts.get("citation_marker", 0),
    }


def _normalize_binding_method(method: str) -> str:
    if method in {"embedding", "legacy"}:
        return "legacy_evidence"
    return method


def _build_repair_metrics(
    *,
    claims: list[AtomicClaim],
    initial_verdicts: list[RedVerdict],
    final_verdicts: list[RedVerdict],
    final_actions: list[RevisionAction],
    claim_gap_repair_records: list[Any],
    iterative_claim_gap_repair_records: list[Any],
) -> dict[str, int]:
    initial_by_id = {verdict.claim_id: verdict for verdict in initial_verdicts}
    final_by_id = {verdict.claim_id: verdict for verdict in final_verdicts}
    actions_by_id = {action.claim_id: action for action in final_actions}
    all_gap_records = [*claim_gap_repair_records, *iterative_claim_gap_repair_records]
    successful_gap_claim_ids = {
        record.claim_id
        for record in all_gap_records
        if record.retrieval_status == "success"
        and record.new_evidence_ids
        and not record.error
    }
    repaired_with_new_evidence = 0
    for claim in claims:
        initial = initial_by_id.get(claim.claim_id)
        final = final_by_id.get(claim.claim_id)
        if initial is None or final is None:
            continue
        if claim.claim_id not in successful_gap_claim_ids:
            continue
        if initial.verdict in {"unsupported", "weakly_supported"} and final.verdict in {
            "supported",
            "weakly_supported",
        }:
            repaired_with_new_evidence += 1

    return {
        "unsupported_before_repair": _count_verdict(initial_verdicts, "unsupported"),
        "unsupported_after_repair": _count_verdict(final_verdicts, "unsupported"),
        "weakly_supported_before_repair": _count_verdict(
            initial_verdicts,
            "weakly_supported",
        ),
        "weakly_supported_after_repair": _count_verdict(
            final_verdicts,
            "weakly_supported",
        ),
        "claims_deleted": len(
            [action for action in actions_by_id.values() if action.action == "DELETE"]
        ),
        "claims_downgraded": len(
            [action for action in actions_by_id.values() if action.action == "MODIFY"]
        ),
        "claims_repaired_with_new_evidence": repaired_with_new_evidence,
    }


def _count_verdict(verdicts: list[RedVerdict], verdict_name: str) -> int:
    return len([verdict for verdict in verdicts if verdict.verdict == verdict_name])


def _safe_ratio(numerator: int, denominator: int) -> float:
    if denominator <= 0:
        return 0.0
    return round(numerator / denominator, 3)
