"""Experimental full-mode iterative retrieval for the Red-Blue verifier."""

from __future__ import annotations

import time
from dataclasses import dataclass

from langchain_core.runnables import RunnableConfig

from open_deep_research.configuration import Configuration
from open_deep_research.evidence.evidence_store import EvidenceStore
from open_deep_research.verifier.active_search import (
    claim_repair_source_stage,
    run_active_search_for_claims,
)
from open_deep_research.verifier.blue_agent import generate_revision_actions
from open_deep_research.verifier.evidence_binder import bind_claims_to_evidence
from open_deep_research.verifier.red_agent import review_claims_with_red_agent
from open_deep_research.verifier.rule_scanner import scan_claim_risks
from open_deep_research.verifier.schemas import (
    ActiveSearchResult,
    AtomicClaim,
    ClaimEvidenceBinding,
    IterativeRetrievalClaimRecord,
    IterativeRetrievalResult,
    IterativeRetrievalRound,
    RedVerdict,
    RevisionAction,
    RuleScanResult,
)


@dataclass
class IterativeRetrievalPipelineResult:
    """Final verifier state after iterative retrieval."""

    bindings: list[ClaimEvidenceBinding]
    rule_results: list[RuleScanResult]
    verdicts: list[RedVerdict]
    revision_actions: list[RevisionAction]
    iterative_result: IterativeRetrievalResult


def _estimate_llm_calls(
    *,
    rule_results: list[RuleScanResult],
    bindings: list[ClaimEvidenceBinding],
    configurable: Configuration,
) -> int:
    risky_rules = [
        rule
        for rule in sorted(rule_results, key=lambda item: item.risk_score, reverse=True)
        if (
            not configurable.red_blue_verify_only_risky_claims
            or rule.need_llm_review
        )
    ][: configurable.red_blue_max_claims_to_verify]
    bindings_by_id = {binding.claim_id: binding for binding in bindings}
    return len(
        [
            rule
            for rule in risky_rules
            if bindings_by_id.get(rule.claim_id)
            and bindings_by_id[rule.claim_id].bound_evidence
        ]
    )


async def _reverify_successful_claims(
    *,
    claims: list[AtomicClaim],
    successful_claim_ids: list[str],
    bindings: list[ClaimEvidenceBinding],
    rule_results: list[RuleScanResult],
    verdicts: list[RedVerdict],
    evidence_db_path: str,
    config: RunnableConfig,
    configurable: Configuration,
) -> tuple[list[ClaimEvidenceBinding], list[RuleScanResult], list[RedVerdict]]:
    if not successful_claim_ids:
        return bindings, rule_results, verdicts

    store = EvidenceStore(evidence_db_path)
    rebind_claims = [claim for claim in claims if claim.claim_id in successful_claim_ids]
    claim_scoped_rows = {
        claim_id: store.list_claim_active_search_evidence(
            claim_id=claim_id,
            source_stage=claim_repair_source_stage(configurable),
        )
        for claim_id in successful_claim_ids
    }
    rebound_bindings = await bind_claims_to_evidence(
        claims=rebind_claims,
        evidence_db_path=evidence_db_path,
        configurable=configurable,
        claim_scoped_candidate_rows=claim_scoped_rows,
    )
    rebound_rules = scan_claim_risks(rebind_claims, rebound_bindings)
    rebound_verdicts = await review_claims_with_red_agent(
        claims=rebind_claims,
        bindings=rebound_bindings,
        rule_results=rebound_rules,
        config=config,
    )
    final_bindings_by_id = {binding.claim_id: binding for binding in bindings}
    final_bindings_by_id.update(
        {binding.claim_id: binding for binding in rebound_bindings}
    )
    final_rules_by_id = {rule.claim_id: rule for rule in rule_results}
    final_rules_by_id.update({rule.claim_id: rule for rule in rebound_rules})
    final_verdicts_by_id = {verdict.claim_id: verdict for verdict in verdicts}
    final_verdicts_by_id.update(
        {verdict.claim_id: verdict for verdict in rebound_verdicts}
    )
    return (
        [final_bindings_by_id[claim.claim_id] for claim in claims],
        [final_rules_by_id[claim.claim_id] for claim in claims],
        [final_verdicts_by_id[claim.claim_id] for claim in claims],
    )


def _build_round_records(
    *,
    active_search_result: ActiveSearchResult,
    verdicts_before: list[RedVerdict],
    verdicts_after: list[RedVerdict],
    actions_before: list[RevisionAction],
    actions_after: list[RevisionAction],
) -> list[IterativeRetrievalClaimRecord]:
    verdicts_before_by_id = {verdict.claim_id: verdict for verdict in verdicts_before}
    verdicts_after_by_id = {verdict.claim_id: verdict for verdict in verdicts_after}
    actions_before_by_id = {action.claim_id: action for action in actions_before}
    actions_after_by_id = {action.claim_id: action for action in actions_after}
    records: list[IterativeRetrievalClaimRecord] = []
    for record in active_search_result.records:
        before_verdict = verdicts_before_by_id.get(record.claim_id)
        after_verdict = verdicts_after_by_id.get(record.claim_id)
        before_action = actions_before_by_id.get(record.claim_id)
        after_action = actions_after_by_id.get(record.claim_id)
        records.append(
            IterativeRetrievalClaimRecord(
                claim_id=record.claim_id,
                query=record.query,
                search_provider=record.search_provider,
                retrieval_status=record.retrieval_status,
                new_evidence_ids=record.new_evidence_ids,
                repair_reason=record.repair_reason,
                source_stage=record.source_stage,
                candidate_sources=record.candidate_sources,
                verdict_before_search=before_verdict.verdict if before_verdict else None,
                verdict_after_search=after_verdict.verdict if after_verdict else None,
                action_before_search=before_action.action if before_action else None,
                action_after_search=after_action.action if after_action else None,
                error=record.error,
            )
        )
    return records


def _all_round_claims_confidently_supported(
    *,
    claim_ids: set[str],
    verdicts: list[RedVerdict],
    min_confidence: float,
) -> bool:
    verdicts_by_id = {verdict.claim_id: verdict for verdict in verdicts}
    if not claim_ids:
        return False
    for claim_id in claim_ids:
        verdict = verdicts_by_id.get(claim_id)
        if verdict is None:
            return False
        if verdict.verdict != "supported" or verdict.confidence < min_confidence:
            return False
    return True


async def run_iterative_retrieval(
    *,
    claims: list[AtomicClaim],
    bindings: list[ClaimEvidenceBinding],
    rule_results: list[RuleScanResult],
    verdicts: list[RedVerdict],
    evidence_db_path: str,
    config: RunnableConfig,
    active_search_run_id: str,
) -> IterativeRetrievalPipelineResult:
    """Run up to N full-mode retrieval rounds with guards and per-round traces."""

    configurable = Configuration.from_runnable_config(config)
    enabled = bool(
        configurable.red_blue_enable_iterative_retrieval
        or (configurable.red_blue_mode or "").lower() == "full"
    )
    current_bindings = bindings
    current_rule_results = rule_results
    current_verdicts = verdicts
    current_revision_actions = generate_revision_actions(
        claims=claims,
        bindings=current_bindings,
        verdicts=current_verdicts,
        max_claims_to_revise=configurable.red_blue_max_claims_to_revise,
    )
    if not enabled:
        return IterativeRetrievalPipelineResult(
            bindings=current_bindings,
            rule_results=current_rule_results,
            verdicts=current_verdicts,
            revision_actions=current_revision_actions,
            iterative_result=IterativeRetrievalResult(
                enabled=False,
                total_rounds=0,
                total_searched_claims=0,
                stop_reason="disabled",
                rounds=[],
            ),
        )

    started = time.monotonic()
    rounds: list[IterativeRetrievalRound] = []
    total_searched_claims = 0
    llm_calls_used = _estimate_llm_calls(
        rule_results=current_rule_results,
        bindings=current_bindings,
        configurable=configurable,
    )
    stop_reason = "max_rounds_reached"
    max_rounds = max(
        1,
        min(
            configurable.red_blue_max_retrieval_rounds,
            configurable.max_iterative_retrieval_rounds,
        ),
    )
    max_full_claims = max(
        1,
        min(
            configurable.red_blue_max_full_claims,
            configurable.max_claims_to_repair,
        ),
    )
    max_total_active_search = max(0, configurable.max_total_active_search)

    for round_index in range(1, max_rounds + 1):
        if time.monotonic() - started >= configurable.red_blue_timeout_seconds:
            stop_reason = "timeout_guard"
            break
        if llm_calls_used >= configurable.red_blue_max_total_llm_calls:
            stop_reason = "llm_call_budget_exhausted"
            break
        if total_searched_claims >= max_total_active_search:
            stop_reason = "active_search_budget_exhausted"
            break

        round_started = time.monotonic()
        verdicts_before = current_verdicts
        actions_before = current_revision_actions
        active_search_result = await run_active_search_for_claims(
            claims=claims,
            bindings=current_bindings,
            rule_flags=current_rule_results,
            red_verdicts=current_verdicts,
            evidence_db_path=evidence_db_path,
            config=config,
            active_search_run_id=active_search_run_id,
            max_active_search_claims_override=max_full_claims,
            searches_used=total_searched_claims,
        )
        total_searched_claims += active_search_result.searched_claims

        if not active_search_result.records:
            stop_reason = "no_candidates"
            rounds.append(
                IterativeRetrievalRound(
                    round_index=round_index,
                    query_count=0,
                    claim_records=[],
                    latency_seconds=round(time.monotonic() - round_started, 3),
                    stop_reason=stop_reason,
                )
            )
            break

        successful_claim_ids = [
            record.claim_id
            for record in active_search_result.records
            if record.retrieval_status == "success"
            and record.new_evidence_ids
            and not record.error
        ]

        try:
            current_bindings, current_rule_results, current_verdicts = (
                await _reverify_successful_claims(
                    claims=claims,
                    successful_claim_ids=successful_claim_ids,
                    bindings=current_bindings,
                    rule_results=current_rule_results,
                    verdicts=current_verdicts,
                    evidence_db_path=evidence_db_path,
                    config=config,
                    configurable=configurable,
                )
            )
        except Exception as exc:
            for record in active_search_result.records:
                if record.claim_id in successful_claim_ids and not record.error:
                    record.error = f"reverify_failed: {exc}"

        current_revision_actions = generate_revision_actions(
            claims=claims,
            bindings=current_bindings,
            verdicts=current_verdicts,
            max_claims_to_revise=configurable.red_blue_max_claims_to_revise,
        )
        round_records = _build_round_records(
            active_search_result=active_search_result,
            verdicts_before=verdicts_before,
            verdicts_after=current_verdicts,
            actions_before=actions_before,
            actions_after=current_revision_actions,
        )
        round_stop_reason = None
        if not successful_claim_ids:
            round_stop_reason = "no_progress"
            stop_reason = round_stop_reason
        elif _all_round_claims_confidently_supported(
            claim_ids=set(successful_claim_ids),
            verdicts=current_verdicts,
            min_confidence=configurable.red_blue_min_confidence_to_stop,
        ):
            round_stop_reason = "confidence_threshold_met"
            stop_reason = round_stop_reason
        rounds.append(
            IterativeRetrievalRound(
                round_index=round_index,
                query_count=active_search_result.searched_claims,
                claim_records=round_records,
                latency_seconds=round(time.monotonic() - round_started, 3),
                stop_reason=round_stop_reason,
            )
        )
        llm_calls_used += _estimate_llm_calls(
            rule_results=current_rule_results,
            bindings=current_bindings,
            configurable=configurable,
        )
        if round_stop_reason is not None:
            break
    else:
        if rounds:
            rounds[-1].stop_reason = "max_rounds_reached"

    if rounds and rounds[-1].stop_reason is None:
        rounds[-1].stop_reason = stop_reason

    return IterativeRetrievalPipelineResult(
        bindings=current_bindings,
        rule_results=current_rule_results,
        verdicts=current_verdicts,
        revision_actions=current_revision_actions,
        iterative_result=IterativeRetrievalResult(
            enabled=True,
            total_rounds=len(rounds),
            total_searched_claims=total_searched_claims,
            stop_reason=stop_reason,
            rounds=rounds,
        ),
    )
