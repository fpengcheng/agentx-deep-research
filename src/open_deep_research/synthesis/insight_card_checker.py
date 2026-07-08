"""Deterministic validation for Insight Cards."""

from __future__ import annotations

from typing import Any

REQUIRED_FIELDS = [
    "mechanism",
    "problem_solved",
    "baseline_or_prior_approach",
    "key_difference",
    "tradeoff_or_limitation",
    "judgment",
]


def check_insight_cards(
    insight_cards: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Check cards and conservatively mark incomplete cards as gaps."""

    checked_cards: list[dict[str, Any]] = []
    card_results: list[dict[str, Any]] = []
    for card in insight_cards:
        checked = dict(card)
        missing_fields = [
            field
            for field in REQUIRED_FIELDS
            if not str(checked.get(field, "")).strip()
        ]
        evidence_ids = [str(eid) for eid in checked.get("evidence_ids", []) if str(eid)]
        support_status = str(checked.get("support_status", "gap"))
        if support_status == "supported" and not evidence_ids:
            missing_fields.append("evidence_ids")
            support_status = "gap"
        if missing_fields:
            support_status = "gap"
        checked["support_status"] = support_status
        checked["missing_fields"] = sorted(set(missing_fields))
        checked_cards.append(checked)
        card_results.append(
            {
                "insight_id": checked.get("insight_id"),
                "support_status": support_status,
                "missing_fields": checked["missing_fields"],
                "ok": not checked["missing_fields"],
            }
        )

    trace = {
        "schema_version": "insight_card_check_trace_v1",
        "total_cards": len(checked_cards),
        "gap_cards": sum(
            1 for card in checked_cards if card.get("support_status") == "gap"
        ),
        "weak_cards": sum(
            1 for card in checked_cards if card.get("support_status") == "weak"
        ),
        "supported_cards": sum(
            1 for card in checked_cards if card.get("support_status") == "supported"
        ),
        "cards": card_results,
        "refine_rounds": 0,
    }
    return checked_cards, trace
