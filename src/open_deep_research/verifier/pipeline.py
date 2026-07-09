"""Red-Blue verifier pipeline."""

from __future__ import annotations

import asyncio
import json
import time
import uuid
from pathlib import Path
from typing import Any

from open_deep_research.configuration import Configuration
from open_deep_research.evidence import ClaimRecord, ClaimSupportRecord
from open_deep_research.evidence.evidence_store import EvidenceStore
from open_deep_research.verifier.active_search import (
    claim_repair_source_stage,
    run_active_search_for_claims,
)
from open_deep_research.verifier.audit_writer import build_red_blue_audit
from open_deep_research.verifier.blue_agent import generate_revision_actions
from open_deep_research.verifier.claim_extractor import extract_claims_for_verifier
from open_deep_research.verifier.evidence_binder import bind_claims_to_evidence
from open_deep_research.verifier.iterative_retrieval import run_iterative_retrieval
from open_deep_research.verifier.red_agent import review_claims_with_red_agent
from open_deep_research.verifier.revision_action import apply_revision_actions
from open_deep_research.verifier.rule_scanner import scan_claim_risks
from open_deep_research.verifier.schemas import (
    ActiveSearchResult,
    IterativeRetrievalResult,
    RedBlueResult,
)


def _write_json(path: Path, payload: Any) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _write_json_if_missing(path: Path, payload: Any) -> None:
    if not path.exists():
        _write_json(path, payload)


def _artifact_dir(mode: str) -> tuple[str, Path]:
    run_id = f"run_{time.strftime('%Y%m%d_%H%M%S')}_{mode}_{uuid.uuid4().hex[:8]}"
    path = Path("data/audits/red_blue") / run_id
    path.mkdir(parents=True, exist_ok=True)
    return run_id, path


def _main_run_id(config: Any, fallback: str) -> str:
    config_dict = config.get("configurable", {}) if isinstance(config, dict) else {}
    return str(config_dict.get("thread_id") or config_dict.get("run_id") or fallback)


def _support_label(verdict: str) -> str:
    normalized = (verdict or "").strip().lower()
    if normalized == "supported":
        return "supported"
    if normalized in {"weakly_supported", "partially_supported"}:
        return "partially_supported"
    if normalized == "contradicted":
        return "refuted"
    return "unsupported"


def _persist_claim_support_trace(
    *,
    evidence_db_path: str,
    run_id: str,
    claims,
    bindings,
    verdicts,
    coverage_metadata_by_claim_id: dict[str, dict[str, Any]] | None = None,
    initial_verdicts=None,
    verified_at: str,
) -> None:
    store = EvidenceStore(evidence_db_path)
    verdict_by_claim_id = {verdict.claim_id: verdict for verdict in verdicts}
    initial_verdict_by_claim_id = {
        verdict.claim_id: verdict for verdict in (initial_verdicts or verdicts)
    }
    binding_by_claim_id = {binding.claim_id: binding for binding in bindings}
    coverage_metadata_by_claim_id = coverage_metadata_by_claim_id or {}
    store.write_claims(
        [
            ClaimRecord(
                claim_id=claim.claim_id,
                run_id=run_id,
                section_id=claim.section,
                claim_text=claim.claim_text,
                claim_type=claim.claim_type or "factual",
                risk_level=claim.risk_level,
                requires_citation=claim.requires_citation,
                created_at=verified_at,
                metadata={
                    "citation_markers": list(claim.citation_markers),
                    "source_sentence": claim.source_sentence,
                    "claim_type": claim.claim_type,
                    "risk_level": claim.risk_level,
                    "requires_citation": claim.requires_citation,
                    "extraction_status": "extracted",
                    "binding_status": (
                        binding_by_claim_id.get(claim.claim_id).status
                        if binding_by_claim_id.get(claim.claim_id)
                        else "pending"
                    ),
                    "review_status": (
                        "reviewed" if verdict_by_claim_id.get(claim.claim_id) else "pending"
                    ),
                    "verdict": (
                        verdict_by_claim_id.get(claim.claim_id).verdict
                        if verdict_by_claim_id.get(claim.claim_id)
                        else "pending"
                    ),
                    **coverage_metadata_by_claim_id.get(
                        claim.claim_id,
                        {
                            "coverage_ids": [],
                            "coverage_match_source": "none",
                            "coverage_match_confidence": "none",
                        },
                    ),
                },
            )
            for claim in claims
        ]
    )
    supports: list[ClaimSupportRecord] = []
    for binding in bindings:
        verdict = verdict_by_claim_id.get(binding.claim_id)
        initial_verdict = initial_verdict_by_claim_id.get(binding.claim_id)
        support_label = _support_label(verdict.verdict if verdict else "unsupported")
        pre_repair_label = _support_label(
            initial_verdict.verdict if initial_verdict else "unsupported"
        )
        support_score = float(verdict.confidence) if verdict else 0.0
        for evidence in binding.bound_evidence:
            if evidence.evidence_id.startswith("E"):
                continue
            citation_alignment_status = _citation_alignment_status(
                evidence_id=evidence.evidence_id,
                binding_method=binding.binding_method,
                missing_citations=binding.missing_citations,
            )
            source_compliance_status, source_compliance_reasons = (
                _source_compliance_status(evidence)
            )
            supports.append(
                ClaimSupportRecord(
                    claim_id=binding.claim_id,
                    chunk_id=evidence.evidence_id,
                    run_id=run_id,
                    support_label=support_label,
                    support_score=support_score,
                    rationale=(verdict.reason if verdict else binding.binding_method),
                    verifier_model="red_blue_verifier",
                    verified_at=verified_at,
                    binding_method=binding.binding_method,
                    evidence_context_window=_context_window(evidence.chunk_text),
                    repair_round=1 if pre_repair_label != support_label else 0,
                    pre_repair_label=pre_repair_label,
                    post_repair_label=support_label,
                    metadata={
                        "evidence_id": evidence.evidence_id,
                        "document_id": evidence.document_id,
                        "selected_stage": evidence.selected_stage,
                        "source_url": evidence.source_url,
                        "title": evidence.title,
                        "source_family": evidence.source_family,
                        "source_domain": evidence.source_domain,
                        "source_quality_tier": evidence.source_quality_tier,
                        "source_quality_score": evidence.source_quality_score,
                        "citation_safe": evidence.citation_safe,
                        "language": evidence.language,
                        "page": evidence.page,
                        "section": evidence.section,
                        "parent_chunk_id": evidence.parent_chunk_id,
                        "citation_anchor": evidence.citation_anchor,
                        "citation_alignment_status": citation_alignment_status,
                        "source_compliance_status": source_compliance_status,
                        "source_compliance_reasons": source_compliance_reasons,
                        "missing_citations": list(binding.missing_citations),
                        "coverage_ids": list(
                            (
                                coverage_metadata_by_claim_id.get(binding.claim_id, {})
                            ).get("coverage_ids", [])
                        ),
                        "coverage_match_source": (
                            coverage_metadata_by_claim_id.get(binding.claim_id, {})
                        ).get("coverage_match_source", "none"),
                        "coverage_match_confidence": (
                            coverage_metadata_by_claim_id.get(binding.claim_id, {})
                        ).get("coverage_match_confidence", "none"),
                    },
                )
            )
    store.write_claim_supports(supports)


def _normalize_coverage_section_title(section_title: str | None) -> str:
    normalized = " ".join(str(section_title or "").strip().split()).lower()
    return normalized


def _section_coverage_ids_from_report_map(
    final_report_coverage_map: dict[str, Any] | None,
) -> dict[str, list[str]]:
    if not final_report_coverage_map:
        return {}
    coverage_ids_by_section: dict[str, list[str]] = {}
    for section in final_report_coverage_map.get("sections", []):
        if not isinstance(section, dict):
            continue
        key = _normalize_coverage_section_title(section.get("section_title"))
        if not key:
            continue
        coverage_ids = [
            str(coverage_id)
            for coverage_id in (section.get("coverage_ids") or [])
            if str(coverage_id).strip()
        ]
        if coverage_ids:
            coverage_ids_by_section[key] = coverage_ids
    return coverage_ids_by_section


def _extract_chunk_coverage_ids(chunk_metadata: dict[str, Any] | None) -> list[str]:
    coverage_ids: list[str] = []
    for coverage_id in (chunk_metadata or {}).get("coverage_ids") or []:
        normalized = str(coverage_id).strip()
        if normalized and normalized not in coverage_ids:
            coverage_ids.append(normalized)
    return coverage_ids


def _compute_claim_coverage_metadata(
    *,
    claims,
    evidence_db_path: Path,
    final_report_coverage_map: dict[str, Any] | None,
) -> dict[str, dict[str, Any]]:
    store = EvidenceStore(str(evidence_db_path))
    coverage_ids_by_section = _section_coverage_ids_from_report_map(
        final_report_coverage_map
    )
    coverage_metadata_by_claim_id: dict[str, dict[str, Any]] = {}
    for claim in claims:
        claim_coverage_meta = {
            "coverage_ids": [],
            "coverage_match_source": "none",
            "coverage_match_confidence": "none",
        }
        marker_coverage_ids: list[str] = []
        for marker in getattr(claim, "citation_markers", []) or []:
            marker_value = str(marker).strip()
            if not marker_value or not (
                marker_value.startswith("DOC_") or marker_value.startswith("CHUNK_")
            ):
                continue
            chunk = store.get_chunk(marker_value)
            if chunk is None and "_P" in marker_value:
                continue
            chunk_coverage_ids = _extract_chunk_coverage_ids(
                getattr(chunk, "metadata", None) if chunk else None
            )
            for coverage_id in chunk_coverage_ids:
                if coverage_id not in marker_coverage_ids:
                    marker_coverage_ids.append(coverage_id)
        if marker_coverage_ids:
            claim_coverage_meta = {
                "coverage_ids": marker_coverage_ids,
                "coverage_match_source": "citation_marker",
                "coverage_match_confidence": "high",
            }
            coverage_metadata_by_claim_id[claim.claim_id] = claim_coverage_meta
            continue
        normalized_section = _normalize_coverage_section_title(
            getattr(claim, "section", None)
        )
        if normalized_section:
            exact = coverage_ids_by_section.get(normalized_section)
            if exact:
                claim_coverage_meta = {
                    "coverage_ids": list(exact),
                    "coverage_match_source": "section_map",
                    "coverage_match_confidence": "medium",
                }
        coverage_metadata_by_claim_id[claim.claim_id] = claim_coverage_meta
    return coverage_metadata_by_claim_id


def _citation_alignment_status(
    *,
    evidence_id: str,
    binding_method: str,
    missing_citations: list[str],
) -> str:
    if missing_citations:
        return "missing_or_unresolved_citation"
    if binding_method == "citation_marker":
        return "aligned_to_marker"
    if binding_method == "chunk_retriever":
        return "retriever_bound_without_marker"
    if binding_method == "active_search":
        return "active_search_bound_without_marker"
    return "legacy_or_unreviewed"


def _source_compliance_status(evidence) -> tuple[str, list[str]]:
    reasons: list[str] = []
    if evidence.evidence_quality == "source_constraint_violation":
        reasons.append("source_constraint_violation")
    if evidence.citation_safe is False:
        reasons.append("citation_unsafe")
    if (
        evidence.source_quality_score is not None
        and evidence.source_quality_score < 0.5
    ):
        reasons.append("source_quality_too_low")
    if not evidence.source_url:
        reasons.append("missing_source_url")
    if reasons:
        return "violation", reasons
    if evidence.citation_safe is True and evidence.source_quality_score is not None:
        return "compliant", []
    return "unknown", []


def _context_window(text: str, *, max_chars: int = 1200) -> str:
    normalized = " ".join((text or "").split())
    if len(normalized) <= max_chars:
        return normalized
    return normalized[: max_chars - 3].rstrip() + "..."


def _active_search_budget_payload(
    *,
    configurable: Configuration,
    stop_reason: str,
) -> dict[str, Any]:
    return {
        "max_claims_to_repair": configurable.max_claims_to_repair,
        "red_blue_max_active_search_claims": configurable.red_blue_max_active_search_claims,
        "max_searches_per_claim": configurable.max_searches_per_claim,
        "max_total_active_search": configurable.max_total_active_search,
        "red_blue_active_search_top_k": configurable.red_blue_active_search_top_k,
        "stop_reason": stop_reason,
    }


def _empty_active_search_trace(
    *,
    configurable: Configuration,
    requested_mode: str,
    stop_reason: str | None = None,
) -> ActiveSearchResult:
    if stop_reason is None:
        if requested_mode == "full":
            stop_reason = "covered_by_iterative_retrieval"
        elif requested_mode == "lite":
            stop_reason = "mode_lite_not_run"
        else:
            stop_reason = "not_run"
    enabled = bool(
        configurable.red_blue_enable_active_search
        or requested_mode in {"standard", "full"}
    )
    return ActiveSearchResult(
        enabled=enabled,
        total_candidate_claims=0,
        searched_claims=0,
        records=[],
        budget=_active_search_budget_payload(
            configurable=configurable,
            stop_reason=stop_reason,
        ),
    )


def _empty_iterative_retrieval_trace(
    *,
    configurable: Configuration,
    requested_mode: str,
    stop_reason: str | None = None,
) -> IterativeRetrievalResult:
    if stop_reason is None:
        if requested_mode == "standard":
            stop_reason = "mode_standard_not_full"
        elif requested_mode == "lite":
            stop_reason = "mode_lite_not_run"
        else:
            stop_reason = "not_run"
    enabled = bool(
        configurable.red_blue_enable_iterative_retrieval or requested_mode == "full"
    )
    return IterativeRetrievalResult(
        enabled=enabled,
        total_rounds=0,
        total_searched_claims=0,
        stop_reason=stop_reason,
        rounds=[],
    )


def _write_verifier_retrieval_traces(
    *,
    artifact_dir: Path,
    configurable: Configuration,
    requested_mode: str,
    active_search_result: ActiveSearchResult | None,
    iterative_retrieval_result: IterativeRetrievalResult | None,
    stop_reason: str | None = None,
) -> None:
    active_trace = active_search_result or _empty_active_search_trace(
        configurable=configurable,
        requested_mode=requested_mode,
        stop_reason=stop_reason,
    )
    iterative_trace = iterative_retrieval_result or _empty_iterative_retrieval_trace(
        configurable=configurable,
        requested_mode=requested_mode,
        stop_reason=stop_reason,
    )
    _write_json(
        artifact_dir / "active_search_trace.json",
        active_trace.model_dump(mode="json"),
    )
    _write_json(
        artifact_dir / "iterative_retrieval_trace.json",
        iterative_trace.model_dump(mode="json"),
    )


def _write_empty_verifier_artifacts_on_failure(artifact_dir: Path) -> None:
    for name in [
        "claims.json",
        "claim_evidence_bindings.json",
        "rule_flags.json",
        "red_verdicts.json",
        "revision_actions.json",
    ]:
        _write_json_if_missing(artifact_dir / name, [])


async def _await_verifier_stage(
    awaitable,
    *,
    started: float,
    timeout_seconds: float,
    stage: str,
):
    """Await a verifier stage within the remaining pipeline timeout."""

    if timeout_seconds <= 0:
        return await awaitable
    remaining = timeout_seconds - (time.monotonic() - started)
    if remaining <= 0:
        close = getattr(awaitable, "close", None)
        if callable(close):
            close()
        raise TimeoutError(f"red-blue verifier timed out before {stage}")
    try:
        return await asyncio.wait_for(awaitable, timeout=remaining)
    except TimeoutError as exc:
        raise TimeoutError(f"red-blue verifier timed out during {stage}") from exc


async def run_red_blue_verifier(
    report: str,
    evidence_db_path: str,
    final_report_input_findings: str | None,
    config: Any,
    coverage_trace: dict[str, Any] | None = None,
    final_report_coverage_map: dict[str, Any] | None = None,
    claim_support_sets: dict[str, Any] | None = None,
) -> RedBlueResult:
    """Run the Red-Blue verifier with failure-safe audit generation."""

    del final_report_input_findings
    configurable = Configuration.from_runnable_config(config)
    requested_mode = (configurable.red_blue_mode or "standard").lower()
    if requested_mode == "off":
        raise ValueError("run_red_blue_verifier should not be called when mode is off")
    if requested_mode not in {"lite", "standard", "full"}:
        raise NotImplementedError(
            f"Red-Blue mode '{requested_mode}' is not supported."
        )

    run_id, artifact_dir = _artifact_dir(requested_mode)
    main_run_id = _main_run_id(config, run_id)
    before_report_path = artifact_dir / "before_report.md"
    after_report_path = artifact_dir / "after_report.md"
    config_snapshot_path = artifact_dir / "config_snapshot.json"
    before_report_path.write_text(report, encoding="utf-8")

    config_snapshot = {
        "red_blue_enabled": configurable.red_blue_enabled,
        "red_blue_mode": configurable.red_blue_mode,
        "red_blue_pipeline_version": configurable.red_blue_pipeline_version,
        "red_blue_audit_schema_version": configurable.red_blue_audit_schema_version,
        "red_blue_max_claims": configurable.red_blue_max_claims,
        "red_blue_max_claims_to_verify": configurable.red_blue_max_claims_to_verify,
        "red_blue_max_claims_to_revise": configurable.red_blue_max_claims_to_revise,
        "red_blue_verify_only_risky_claims": configurable.red_blue_verify_only_risky_claims,
        "red_blue_timeout_seconds": configurable.red_blue_timeout_seconds,
        "red_blue_enable_active_search": (
            configurable.red_blue_enable_active_search
            or requested_mode in {"standard", "full"}
        ),
        "red_blue_max_active_search_claims": configurable.red_blue_max_active_search_claims,
        "red_blue_active_search_top_k": configurable.red_blue_active_search_top_k,
        "red_blue_active_search_timeout": configurable.red_blue_active_search_timeout,
        "red_blue_active_search_write_back": configurable.red_blue_active_search_write_back,
        "red_blue_active_search_source_stage": configurable.red_blue_active_search_source_stage,
        "enable_claim_level_gap_repair": configurable.enable_claim_level_gap_repair,
        "claim_repair_source_stage": claim_repair_source_stage(configurable),
        "max_claims_to_repair": configurable.max_claims_to_repair,
        "max_searches_per_claim": configurable.max_searches_per_claim,
        "max_total_active_search": configurable.max_total_active_search,
        "max_iterative_retrieval_rounds": configurable.max_iterative_retrieval_rounds,
        "red_blue_enable_iterative_retrieval": (
            configurable.red_blue_enable_iterative_retrieval or requested_mode == "full"
        ),
        "red_blue_max_full_claims": configurable.red_blue_max_full_claims,
        "red_blue_max_retrieval_rounds": configurable.red_blue_max_retrieval_rounds,
        "red_blue_min_confidence_to_stop": configurable.red_blue_min_confidence_to_stop,
        "red_blue_max_total_llm_calls": configurable.red_blue_max_total_llm_calls,
        "evidence_db_path": evidence_db_path,
        "final_report_model": configurable.final_report_model,
    }
    _write_json(config_snapshot_path, config_snapshot)

    started = time.monotonic()
    claims = []
    initial_bindings = []
    initial_rule_results = []
    initial_verdicts = []
    initial_revision_actions = []
    final_bindings = []
    final_rule_results = []
    final_verdicts = []
    revision_actions = []
    active_search_result = None
    iterative_retrieval_result = None
    coverage_metadata_by_claim_id: dict[str, dict[str, Any]] = {}
    try:
        claims = await _await_verifier_stage(
            extract_claims_for_verifier(
                report,
                max_claims=configurable.red_blue_max_claims,
                config=config,
            ),
            started=started,
            timeout_seconds=float(configurable.red_blue_timeout_seconds),
            stage="claim_extraction",
        )
        _write_json(
            artifact_dir / "claims.json",
            [claim.model_dump(mode="json") for claim in claims],
        )
        coverage_metadata_by_claim_id = _compute_claim_coverage_metadata(
            claims=claims,
            evidence_db_path=Path(evidence_db_path),
            final_report_coverage_map=final_report_coverage_map,
        )
        if configurable.red_blue_persist_claims_before_binding and claims:
            EvidenceStore(evidence_db_path).write_claims(
                [
                    ClaimRecord(
                        claim_id=claim.claim_id,
                        run_id=main_run_id,
                        section_id=claim.section,
                        claim_text=claim.claim_text,
                        claim_type=claim.claim_type or "factual",
                        risk_level=claim.risk_level,
                        requires_citation=claim.requires_citation,
                        created_at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                        metadata={
                            "citation_markers": list(claim.citation_markers),
                            "source_sentence": claim.source_sentence,
                            "claim_type": claim.claim_type,
                            "risk_level": claim.risk_level,
                            "requires_citation": claim.requires_citation,
                            "extraction_status": "extracted",
                            "binding_status": "pending",
                            "review_status": "pending",
                            "verdict": "pending",
                            **coverage_metadata_by_claim_id.get(
                                claim.claim_id,
                                {
                                    "coverage_ids": [],
                                    "coverage_match_source": "none",
                                    "coverage_match_confidence": "none",
                                },
                            ),
                        },
                    )
                    for claim in claims
                ]
            )
        initial_bindings = await _await_verifier_stage(
            bind_claims_to_evidence(
                claims=claims,
                evidence_db_path=evidence_db_path,
                configurable=configurable,
            ),
            started=started,
            timeout_seconds=float(configurable.red_blue_timeout_seconds),
            stage="initial_evidence_binding",
        )
        initial_rule_results = scan_claim_risks(claims, initial_bindings)
        initial_verdicts = await _await_verifier_stage(
            review_claims_with_red_agent(
                claims=claims,
                bindings=initial_bindings,
                rule_results=initial_rule_results,
                config=config,
            ),
            started=started,
            timeout_seconds=float(configurable.red_blue_timeout_seconds),
            stage="initial_red_review",
        )
        initial_revision_actions = generate_revision_actions(
            claims=claims,
            bindings=initial_bindings,
            verdicts=initial_verdicts,
            max_claims_to_revise=configurable.red_blue_max_claims_to_revise,
        )
        final_bindings = initial_bindings
        final_rule_results = initial_rule_results
        final_verdicts = initial_verdicts
        if requested_mode == "standard":
            active_search_result = await _await_verifier_stage(
                run_active_search_for_claims(
                    claims=claims,
                    bindings=initial_bindings,
                    rule_flags=initial_rule_results,
                    red_verdicts=initial_verdicts,
                    evidence_db_path=evidence_db_path,
                    config=config,
                    active_search_run_id=run_id,
                ),
                started=started,
                timeout_seconds=float(configurable.red_blue_timeout_seconds),
                stage="active_search",
            )
            _write_json(
                artifact_dir / "active_search_trace.json",
                active_search_result.model_dump(mode="json"),
            )
            successful_claim_ids = [
                record.claim_id
                for record in active_search_result.records
                if record.retrieval_status == "success"
                and record.new_evidence_ids
                and not record.error
            ]
            if successful_claim_ids:
                try:
                    store = EvidenceStore(evidence_db_path)
                    rebind_claims = [
                        claim for claim in claims if claim.claim_id in successful_claim_ids
                    ]
                    claim_scoped_rows = {
                        claim_id: store.list_claim_active_search_evidence(
                            claim_id=claim_id,
                            source_stage=claim_repair_source_stage(configurable),
                        )
                        for claim_id in successful_claim_ids
                    }
                    rebound_bindings = await _await_verifier_stage(
                        bind_claims_to_evidence(
                            claims=rebind_claims,
                            evidence_db_path=evidence_db_path,
                            configurable=configurable,
                            claim_scoped_candidate_rows=claim_scoped_rows,
                        ),
                        started=started,
                        timeout_seconds=float(configurable.red_blue_timeout_seconds),
                        stage="active_search_rebinding",
                    )
                    rebound_rules = scan_claim_risks(rebind_claims, rebound_bindings)
                    rebound_verdicts = await _await_verifier_stage(
                        review_claims_with_red_agent(
                            claims=rebind_claims,
                            bindings=rebound_bindings,
                            rule_results=rebound_rules,
                            config=config,
                        ),
                        started=started,
                        timeout_seconds=float(configurable.red_blue_timeout_seconds),
                        stage="active_search_red_review",
                    )
                    final_bindings_by_id = {
                        binding.claim_id: binding for binding in initial_bindings
                    }
                    final_bindings_by_id.update(
                        {binding.claim_id: binding for binding in rebound_bindings}
                    )
                    final_rule_results_by_id = {
                        rule.claim_id: rule for rule in initial_rule_results
                    }
                    final_rule_results_by_id.update(
                        {rule.claim_id: rule for rule in rebound_rules}
                    )
                    final_verdicts_by_id = {
                        verdict.claim_id: verdict for verdict in initial_verdicts
                    }
                    final_verdicts_by_id.update(
                        {verdict.claim_id: verdict for verdict in rebound_verdicts}
                    )
                    final_bindings = [
                        final_bindings_by_id[claim.claim_id] for claim in claims
                    ]
                    final_rule_results = [
                        final_rule_results_by_id[claim.claim_id] for claim in claims
                    ]
                    final_verdicts = [
                        final_verdicts_by_id[claim.claim_id] for claim in claims
                    ]
                except Exception as exc:
                    for record in active_search_result.records:
                        if (
                            record.claim_id in successful_claim_ids
                            and not record.error
                        ):
                            record.error = f"reverify_failed: {exc}"
        elif requested_mode == "full":
            iterative_output = await _await_verifier_stage(
                run_iterative_retrieval(
                    claims=claims,
                    bindings=initial_bindings,
                    rule_results=initial_rule_results,
                    verdicts=initial_verdicts,
                    evidence_db_path=evidence_db_path,
                    config=config,
                    active_search_run_id=run_id,
                ),
                started=started,
                timeout_seconds=float(configurable.red_blue_timeout_seconds),
                stage="iterative_retrieval",
            )
            final_bindings = iterative_output.bindings
            final_rule_results = iterative_output.rule_results
            final_verdicts = iterative_output.verdicts
            iterative_retrieval_result = iterative_output.iterative_result
            _write_json(
                artifact_dir / "iterative_retrieval_trace.json",
                iterative_retrieval_result.model_dump(mode="json"),
            )

        revision_actions = generate_revision_actions(
            claims=claims,
            bindings=final_bindings,
            verdicts=final_verdicts,
            max_claims_to_revise=configurable.red_blue_max_claims_to_revise,
        )
        after_report = apply_revision_actions(report, revision_actions)
        after_report_path.write_text(after_report, encoding="utf-8")
        _persist_claim_support_trace(
            evidence_db_path=evidence_db_path,
            run_id=main_run_id,
            claims=claims,
            bindings=final_bindings,
            verdicts=final_verdicts,
            coverage_metadata_by_claim_id=coverage_metadata_by_claim_id,
            initial_verdicts=initial_verdicts,
            verified_at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        )

        _write_json(
            artifact_dir / "claim_evidence_bindings.json",
            [binding.model_dump(mode="json") for binding in final_bindings],
        )
        _write_json(
            artifact_dir / "rule_flags.json",
            [rule.model_dump(mode="json") for rule in final_rule_results],
        )
        _write_json(
            artifact_dir / "red_verdicts.json",
            [verdict.model_dump(mode="json") for verdict in final_verdicts],
        )
        _write_json(
            artifact_dir / "revision_actions.json",
            [action.model_dump(mode="json") for action in revision_actions],
        )
        _write_verifier_retrieval_traces(
            artifact_dir=artifact_dir,
            configurable=configurable,
            requested_mode=requested_mode,
            active_search_result=active_search_result,
            iterative_retrieval_result=iterative_retrieval_result,
        )

        audit = build_red_blue_audit(
            schema_version=configurable.red_blue_audit_schema_version,
            pipeline_version=configurable.red_blue_pipeline_version,
            run_id=run_id,
            red_blue_mode=requested_mode,
            config_snapshot=config_snapshot,
            claims=claims,
            bindings=final_bindings,
            rule_results=final_rule_results,
            verdicts=final_verdicts,
            revision_actions=revision_actions,
            before_report_path=str(before_report_path),
            after_report_path=str(after_report_path),
            status="success",
            latency_seconds=time.monotonic() - started,
            active_search_result=active_search_result,
            iterative_retrieval_result=iterative_retrieval_result,
            initial_verdicts=initial_verdicts,
            initial_revision_actions=initial_revision_actions,
            coverage_trace=coverage_trace,
            final_report_coverage_map=final_report_coverage_map,
            claim_support_sets=claim_support_sets,
        )
        _write_json(artifact_dir / "red_blue_audit.json", audit)
        return RedBlueResult(
            before_report=report,
            after_report=after_report,
            audit=audit,
            artifact_dir=str(artifact_dir),
        )
    except Exception as exc:
        after_report_path.write_text(report, encoding="utf-8")
        partial_bindings = final_bindings or initial_bindings
        partial_rule_results = final_rule_results or initial_rule_results
        partial_verdicts = final_verdicts or initial_verdicts
        partial_revision_actions = revision_actions or initial_revision_actions
        _write_empty_verifier_artifacts_on_failure(artifact_dir)
        if claims:
            _write_json(
                artifact_dir / "claims.json",
                [claim.model_dump(mode="json") for claim in claims],
            )
        if partial_bindings:
            _write_json(
                artifact_dir / "claim_evidence_bindings.json",
                [binding.model_dump(mode="json") for binding in partial_bindings],
            )
        if partial_rule_results:
            _write_json(
                artifact_dir / "rule_flags.json",
                [rule.model_dump(mode="json") for rule in partial_rule_results],
            )
        if partial_verdicts:
            _write_json(
                artifact_dir / "red_verdicts.json",
                [verdict.model_dump(mode="json") for verdict in partial_verdicts],
            )
        if partial_revision_actions:
            _write_json(
                artifact_dir / "revision_actions.json",
                [action.model_dump(mode="json") for action in partial_revision_actions],
            )
        if claims and partial_bindings and partial_verdicts:
            try:
                _persist_claim_support_trace(
                    evidence_db_path=evidence_db_path,
                    run_id=main_run_id,
                    claims=claims,
                    bindings=partial_bindings,
                    verdicts=partial_verdicts,
                    coverage_metadata_by_claim_id=coverage_metadata_by_claim_id,
                    initial_verdicts=initial_verdicts or partial_verdicts,
                    verified_at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                )
            except Exception:
                pass
        _write_verifier_retrieval_traces(
            artifact_dir=artifact_dir,
            configurable=configurable,
            requested_mode=requested_mode,
            active_search_result=active_search_result,
            iterative_retrieval_result=iterative_retrieval_result,
            stop_reason="pipeline_failed_before_trace",
        )
        audit = build_red_blue_audit(
            schema_version=configurable.red_blue_audit_schema_version,
            pipeline_version=configurable.red_blue_pipeline_version,
            run_id=run_id,
            red_blue_mode=requested_mode,
            config_snapshot=config_snapshot,
            claims=claims,
            bindings=partial_bindings,
            rule_results=partial_rule_results,
            verdicts=partial_verdicts,
            revision_actions=partial_revision_actions,
            before_report_path=str(before_report_path),
            after_report_path=str(after_report_path),
            status="failed",
            latency_seconds=time.monotonic() - started,
            active_search_result=active_search_result,
            iterative_retrieval_result=iterative_retrieval_result,
            initial_verdicts=initial_verdicts,
            initial_revision_actions=initial_revision_actions,
            coverage_trace=coverage_trace,
            final_report_coverage_map=final_report_coverage_map,
            claim_support_sets=claim_support_sets,
            error=str(exc),
        )
        _write_json(artifact_dir / "red_blue_audit.json", audit)
        return RedBlueResult(
            before_report=report,
            after_report=report,
            audit=audit,
            artifact_dir=str(artifact_dir),
        )
