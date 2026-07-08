"""Build the argument contract passed to the final report writer."""

from __future__ import annotations

from typing import Any


def build_writer_argument_input(
    *,
    insight_plan: dict[str, Any] | None,
    insight_cards: list[dict[str, Any]] | None,
    evidence_gap_notes: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Build a compact insight-first writer input artifact."""

    plan = insight_plan or {}
    cards = insight_cards or []
    task_archetype = str(plan.get("task_archetype") or "general_research")
    required_section_contract = list(plan.get("section_targets") or [])
    writer_warnings = list(plan.get("missing_analysis_risks") or [])
    gap_cards = [
        card
        for card in cards
        if card.get("support_status") in {"gap", "weak"}
    ]
    return {
        "schema_version": "writer_argument_input_v1",
        "task_archetype": task_archetype,
        "insight_plan": plan,
        "insight_cards": cards,
        "evidence_gaps": list(evidence_gap_notes or []),
        "insight_gap_cards": gap_cards,
        "required_section_contract": required_section_contract,
        "writer_warnings": writer_warnings,
    }
