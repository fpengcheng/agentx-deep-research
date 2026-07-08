"""Build coverage-aware writer inputs from synthesis findings."""

from __future__ import annotations

from typing import Any

from open_deep_research.coverage import (
    CoverageEvidencePack,
    build_coverage_evidence_packs,
)


def build_coverage_aware_writer_inputs(
    *,
    coverage_trace: dict[str, Any],
    synthesis_findings: list[dict[str, Any]],
    gap_repair_summary: dict[str, Any] | None,
    evidence_rows: list[dict[str, Any]] | None = None,
    coverage_evidence_packs: list[CoverageEvidencePack] | list[dict[str, Any]] | None = None,
    evidence_gap_notes: list[dict[str, Any]] | None = None,
    insight_plan: dict[str, Any] | None = None,
    insight_cards: list[dict[str, Any]] | None = None,
    writer_argument_input: dict[str, Any] | None = None,
    retrieval_context: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Build final report coverage map and writer trace."""

    packs = _ensure_pack_dicts(
        coverage_evidence_packs
        or build_coverage_evidence_packs(
            coverage_trace=coverage_trace,
            evidence_rows=evidence_rows or [],
        )
    )
    packs_by_coverage = {
        str(pack.get("coverage_id")): pack for pack in packs if pack.get("coverage_id")
    }
    sections: list[dict[str, Any]] = []
    for finding in synthesis_findings:
        section_title = finding.get("recommended_report_section") or "Findings"
        coverage_ids = finding.get("coverage_ids", [])
        sections.append(
            {
                "section_title": section_title,
                "coverage_ids": coverage_ids,
                "evidence_ids": finding.get("evidence_ids", []),
                "coverage_status": _status_for_coverage(
                    coverage_trace,
                    (coverage_ids or [""])[0],
                ),
                "limitations": finding.get("limitations", []),
                "top_evidence": [
                    evidence
                    for coverage_id in coverage_ids
                    for evidence in packs_by_coverage.get(coverage_id, {}).get(
                        "top_evidence",
                        [],
                    )
                ],
                "coverage_evidence_packs": [
                    packs_by_coverage[coverage_id]
                    for coverage_id in coverage_ids
                    if coverage_id in packs_by_coverage
                ],
            }
        )

    coverage_map = {
        "sections": sections,
        "high_priority_gaps": coverage_trace.get("high_priority_gaps", []),
        "gap_repair_new_evidence_count": (gap_repair_summary or {}).get(
            "new_evidence_count",
            0,
        ),
        "coverage_evidence_packs": packs,
        "evidence_gap_notes": evidence_gap_notes or [],
        "insight_plan": insight_plan,
        "insight_cards": insight_cards or [],
        "writer_argument_input": writer_argument_input,
        "retrieval_context": retrieval_context,
    }
    writer_trace = {
        "coverage_aware": True,
        "total_sections": len(sections),
        "total_synthesis_findings": len(synthesis_findings),
        "high_priority_gap_count": len(coverage_trace.get("high_priority_gaps", [])),
        "coverage_evidence_pack_count": len(packs),
        "top_evidence_snippet_count": sum(
            len(section.get("top_evidence", [])) for section in sections
        ),
        "missing_or_weak_sections": [
            section
            for section in sections
            if section.get("coverage_status") in {"missing", "weak", "contradicted"}
        ],
        "evidence_gap_note_count": len(evidence_gap_notes or []),
        "insight_layer_enabled": bool(insight_plan or insight_cards or writer_argument_input),
        "task_archetype": (writer_argument_input or {}).get("task_archetype"),
        "insight_card_count": len(insight_cards or []),
        "insight_gap_card_count": sum(
            1
            for card in (insight_cards or [])
            if card.get("support_status") in {"gap", "weak"}
        ),
        "retrieval_context_present": bool(retrieval_context),
        "retrieval_context_chunk_count": int(
            (retrieval_context or {}).get("chunk_count") or 0
        ),
    }
    return coverage_map, writer_trace


def render_coverage_aware_findings(
    *,
    synthesis_findings: list[dict[str, Any]],
    coverage_trace: dict[str, Any],
    gap_repair_summary: dict[str, Any] | None,
    evidence_rows: list[dict[str, Any]] | None = None,
    coverage_evidence_packs: list[CoverageEvidencePack] | list[dict[str, Any]] | None = None,
    evidence_gap_notes: list[dict[str, Any]] | None = None,
    insight_plan: dict[str, Any] | None = None,
    insight_cards: list[dict[str, Any]] | None = None,
    writer_argument_input: dict[str, Any] | None = None,
    retrieval_context: dict[str, Any] | None = None,
) -> str:
    """Render coverage-aware writer instructions into the final findings context."""

    packs = _ensure_pack_dicts(
        coverage_evidence_packs
        or build_coverage_evidence_packs(
            coverage_trace=coverage_trace,
            evidence_rows=evidence_rows or [],
        )
    )
    packs_by_coverage = {
        str(pack.get("coverage_id")): pack for pack in packs if pack.get("coverage_id")
    }
    lines = [
        "[COVERAGE_AWARE_WRITER_INPUT_BEGIN]",
        "",
        "Rules:",
        "- Write a benchmark-grade deep research report, not a brief executive summary.",
        "- Covered items must become substantial report sections with concrete facts, comparisons, mechanisms, examples, and citations from the DAG context.",
        "- Covered items must be addressed with their evidence IDs.",
        "- When a Top Evidence Snippet includes a Chunk citation marker, cite supported factual claims with that exact marker, e.g. [[cite:CHUNK_ID]].",
        "- Prefer Top Evidence Snippets whose Support status is supported or unverified-high-quality; treat weak, unsupported, contradicted, or source-constraint-violation snippets as limitations or evidence gaps.",
        "- Use Supported claims as the local factual boundary. Do not stretch a snippet beyond the claims it explicitly supports.",
        "- Do not invent chunk citation markers. Use only markers shown in the DAG context or Top Evidence Snippets.",
        "- Do not let evidence-gap caution shrink covered sections; use limitations only where evidence is weak, missing, or contradicted.",
        "- For comparison questions, include a comparison matrix plus narrative analysis of architecture, mechanisms, security, use cases, integration points, and trade-offs when those topics are present in the coverage items.",
        "- Use Insight Cards as the primary structure for analytical sections when they are present.",
        "- For each major analytical claim, write: mechanism -> problem solved -> baseline comparison -> key difference -> trade-off / limitation -> judgment.",
        "- For protocol comparison tasks, include Executive Thesis, Mechanism-level Comparison, Innovation Assessment, Problem-Solution Map, Trade-offs and Failure Modes, and Strategic Implications when supported by evidence.",
        "- Do not write an encyclopedia-style feature list; convert features into analysis chains and bounded judgments.",
        "- For survey/report questions, include named actors, papers/projects, datasets, metrics, challenges, feasibility, and industrialization/readiness analysis when those topics are present in the coverage items.",
        "- Weak items must use conservative language and include limitations.",
        "- Missing items must include an Evidence Gap Note rather than being silently omitted.",
        "- Contradicted items must explain the conflict instead of forcing certainty.",
        "- Preserve useful task-level details from the DAG final context; avoid over-compressing into generic paragraphs.",
        "- Use the Coverage Evidence Pack and Top Evidence Snippets below to restore concrete paper/project/dataset/metric details that may have been compressed out of synthesis summaries.",
        "- Never invent evidence to satisfy report breadth. If the snippets do not support a requested detail, write an explicit evidence gap instead.",
        "- If evidence is insufficient, write 当前证据不足以支持确定结论 and do not invent papers, databases, metrics, industrialization timelines, or benchmark claims.",
        "",
        f"High-priority coverage gaps: {', '.join(coverage_trace.get('high_priority_gaps', [])) or '(none)'}",
        f"Gap repair new evidence count: {(gap_repair_summary or {}).get('new_evidence_count', 0)}",
        f"Evidence gap note count: {len(evidence_gap_notes or [])}",
        "",
        "Coverage-level findings:",
    ]
    if writer_argument_input or insight_plan or insight_cards:
        lines.extend(
            _render_insight_argument_input(
                insight_plan=insight_plan,
                insight_cards=insight_cards or [],
                writer_argument_input=writer_argument_input,
            )
        )
    prompt_context = ""
    if isinstance(retrieval_context, dict):
        prompt_context = str(retrieval_context.get("prompt_context") or "").strip()
    if prompt_context:
        lines.extend(
            [
                "",
                "[RETRIEVAL_CONTEXT_BEGIN]",
                prompt_context,
                "[RETRIEVAL_CONTEXT_END]",
                "",
            ]
        )
    if evidence_gap_notes:
        lines.append("Evidence Gap Notes:")
        for note in evidence_gap_notes:
            lines.extend(
                [
                    f"- Coverage ID: {note.get('coverage_id')}",
                    f"  Reason: {note.get('reason')}",
                    f"  Final status: {note.get('final_status')}",
                    f"  Writer instruction: {note.get('writer_instruction')}",
                ]
            )
        lines.append("")
    for finding in synthesis_findings:
        lines.extend(
            [
                f"- {finding.get('finding_id')}: {finding.get('statement')}",
                f"  Coverage IDs: {', '.join(finding.get('coverage_ids', [])) or '(none)'}",
                f"  Evidence IDs: {', '.join(finding.get('evidence_ids', [])) or '(none)'}",
                f"  Confidence: {finding.get('confidence', 'medium')}",
                f"  Limitations: {'; '.join(finding.get('limitations', [])) or '(none)'}",
                f"  Contradictions: {'; '.join(finding.get('contradictions', [])) or '(none)'}",
            ]
        )
        for coverage_id in finding.get("coverage_ids", []):
            pack = packs_by_coverage.get(coverage_id)
            if not pack:
                continue
            lines.extend(
                [
                    f"  Coverage Evidence Pack for {coverage_id}:",
                    f"    Status: {pack.get('coverage_status', 'unknown')}",
                    f"    Depth score: {pack.get('coverage_depth_score')}",
                    f"    Evidence coverage: {_format_evidence_coverage(pack.get('evidence_coverage'))}",
                    f"    Writer instruction: {pack.get('writer_instruction', '')}",
                    f"    Missing details: {'; '.join(pack.get('missing_details', [])) or '(none)'}",
                ]
            )
            high_value = pack.get("high_value_excerpts", [])
            if high_value:
                lines.append("    High-value excerpts:")
                for excerpt in high_value:
                    lines.append(f"      - {excerpt}")
            snippets = pack.get("top_evidence", [])
            if not snippets:
                continue
            lines.append(f"    Top Evidence Snippets for {coverage_id}:")
            for evidence in snippets:
                lines.extend(
                    [
                        f"    - {evidence['evidence_id']} | {evidence['title']}",
                        f"      URL: {evidence['source_url']}",
                        f"      Source family: {evidence['source_family']}; Quality: {evidence['evidence_quality']}",
                        f"      Support status: {evidence.get('support_status', 'unreviewed')}",
                        f"      Supported claims: {'; '.join(evidence.get('supported_claims') or []) or '(not claim-bound)'}",
                        f"      Chunk citation marker: [[cite:{evidence['chunk_id']}]]" if evidence.get("chunk_id") else "      Chunk citation marker: (none)",
                        f"      Parent chunk: {evidence['parent_chunk_id']}" if evidence.get("parent_chunk_id") else "      Parent chunk: (none)",
                        f"      Excerpt: {evidence['excerpt']}",
                    ]
                )
                if evidence.get("structured_evidence_text"):
                    lines.extend(
                        [
                            "      Structured evidence:",
                            *[
                                f"        {line}"
                                for line in str(evidence["structured_evidence_text"]).splitlines()
                                if line.strip()
                            ],
                        ]
                    )
                if evidence.get("parent_context"):
                    lines.append(f"      Parent context: {evidence['parent_context']}")
    lines.extend(["", "[COVERAGE_AWARE_WRITER_INPUT_END]"])
    return "\n".join(lines)


def _render_insight_argument_input(
    *,
    insight_plan: dict[str, Any] | None,
    insight_cards: list[dict[str, Any]],
    writer_argument_input: dict[str, Any] | None,
) -> list[str]:
    argument_input = writer_argument_input or {}
    plan = insight_plan or argument_input.get("insight_plan") or {}
    cards = insight_cards or argument_input.get("insight_cards") or []
    lines = [
        "",
        "[INSIGHT_ARGUMENT_INPUT_BEGIN]",
        "",
        f"Task archetype: {argument_input.get('task_archetype') or plan.get('task_archetype') or 'unknown'}",
        "Required analytical sections:",
    ]
    section_contract = argument_input.get("required_section_contract") or plan.get("section_targets") or []
    if section_contract:
        lines.extend(f"- {section}" for section in section_contract)
    else:
        lines.append("- (none)")
    writer_focus = plan.get("writer_focus") or []
    if writer_focus:
        lines.append("Writer focus:")
        lines.extend(f"- {focus}" for focus in writer_focus)
    warnings = argument_input.get("writer_warnings") or plan.get("missing_analysis_risks") or []
    if warnings:
        lines.append("Insight risks to avoid:")
        lines.extend(f"- {warning}" for warning in warnings)
    if cards:
        lines.append("Insight Cards:")
        for card in cards:
            lines.extend(
                [
                    f"- {card.get('insight_id')}: {card.get('dimension')}",
                    f"  Section hint: {card.get('section_hint') or '(none)'}",
                    "  Coverage IDs: "
                    + (
                        ", ".join(str(cid) for cid in card.get("coverage_ids", []))
                        or "(none)"
                    ),
                    "  Evidence IDs: "
                    + (
                        ", ".join(str(eid) for eid in card.get("evidence_ids", []))
                        or "(none)"
                    ),
                    f"  Support status: {card.get('support_status', 'gap')}",
                    f"  Mechanism: {card.get('mechanism', '')}",
                    f"  Problem solved: {card.get('problem_solved', '')}",
                    f"  Baseline / prior approach: {card.get('baseline_or_prior_approach', '')}",
                    f"  Key difference: {card.get('key_difference', '')}",
                    f"  Trade-off / limitation: {card.get('tradeoff_or_limitation', '')}",
                    f"  Judgment: {card.get('judgment', '')}",
                ]
            )
    lines.extend(["", "[INSIGHT_ARGUMENT_INPUT_END]", ""])
    return lines


def _status_for_coverage(coverage_trace: dict[str, Any], coverage_id: str) -> str:
    for item in coverage_trace.get("items", []):
        if item.get("coverage_id") == coverage_id:
            return str(item.get("status", "unknown"))
    return "unknown"


def _ensure_pack_dicts(
    packs: list[CoverageEvidencePack] | list[dict[str, Any]],
) -> list[dict[str, Any]]:
    return [
        pack.to_dict() if isinstance(pack, CoverageEvidencePack) else pack
        for pack in packs
    ]


def _format_evidence_coverage(evidence_coverage: Any) -> str:
    if not isinstance(evidence_coverage, dict):
        return "(none)"
    support_counts = evidence_coverage.get("support_status_counts") or {}
    support_summary = ", ".join(
        f"{status}={count}" for status, count in sorted(support_counts.items())
    ) or "no_support_status"
    return (
        f"evidence={evidence_coverage.get('evidence_count', 0)}, "
        f"strong={evidence_coverage.get('strong_evidence_count', 0)}, "
        f"traceable={evidence_coverage.get('traceable_evidence_count', 0)}, "
        f"citation_safe={evidence_coverage.get('citation_safe_count', 0)}, "
        f"unique_sources={evidence_coverage.get('unique_source_count', 0)}, "
        f"support=({support_summary})"
    )
