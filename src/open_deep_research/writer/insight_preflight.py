"""Deterministic Insight preflight checks for final report drafts."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Literal

InsightQuality = Literal["weak", "adequate", "strong"]


@dataclass
class InsightPreflightResult:
    """Rubric-style check result for analysis depth before Red-Blue."""

    run_id: str
    estimated_insight_quality: InsightQuality
    missing_dimensions: list[str]
    concrete_revision_instructions: list[str]
    should_revise: bool
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def assess_insight_preflight(
    *,
    run_id: str,
    draft_report: str,
    writer_argument_input: dict[str, Any] | None,
) -> InsightPreflightResult:
    """Assess whether a draft contains the expected analytical structures."""

    argument_input = writer_argument_input or {}
    task_archetype = str(argument_input.get("task_archetype") or "general_research")
    report_lower = draft_report.lower()
    expected = _expected_dimensions(task_archetype)
    missing = [
        dimension
        for dimension, patterns in expected.items()
        if not any(pattern in report_lower for pattern in patterns)
    ]
    insight_cards = argument_input.get("insight_cards") or []
    gap_cards = [
        card for card in insight_cards if card.get("support_status") in {"gap", "weak"}
    ]
    if _looks_like_feature_listing(report_lower):
        missing.append("encyclopedia_style_listing_risk")
    missing = sorted(set(missing))
    if len(missing) >= 3:
        quality: InsightQuality = "weak"
    elif missing:
        quality = "adequate"
    else:
        quality = "strong"
    return InsightPreflightResult(
        run_id=run_id,
        estimated_insight_quality=quality,
        missing_dimensions=missing,
        concrete_revision_instructions=[
            _instruction_for_dimension(dimension)
            for dimension in missing
        ],
        should_revise=quality == "weak",
        metadata={
            "schema_version": "race_insight_preflight_v1",
            "task_archetype": task_archetype,
            "insight_card_count": len(insight_cards),
            "gap_or_weak_card_count": len(gap_cards),
            "draft_chars": len(draft_report),
            "deterministic": True,
        },
    )


def write_insight_preflight(
    result: InsightPreflightResult | dict[str, Any],
    output_path: str | Path,
) -> Path:
    """Write preflight result as JSON."""

    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = result.to_dict() if isinstance(result, InsightPreflightResult) else result
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return path


def _expected_dimensions(task_archetype: str) -> dict[str, list[str]]:
    if task_archetype == "protocol_comparison":
        return {
            "mechanism_level_comparison": [
                "mechanism-level comparison",
                "mechanism level comparison",
                "mechanism-level",
                "mechanism level",
            ],
            "innovation_assessment": [
                "innovation assessment",
                "why it is novel",
                "why this is novel",
                "innovative",
            ],
            "problem_solution_mapping": [
                "problem-solution",
                "problem solution",
                "problem solved",
                "solution map",
            ],
            "tradeoff_analysis": [
                "trade-off",
                "tradeoff",
                "limitation",
                "failure mode",
            ],
            "strategic_implication": [
                "strategic implication",
                "broader impact",
                "future",
                "ecosystem",
            ],
        }
    return {
        "thesis_or_direct_answer": ["thesis", "conclusion", "direct answer"],
        "limitations": ["limitation", "uncertainty", "evidence gap"],
        "implications": ["implication", "readiness", "future"],
    }


def _instruction_for_dimension(dimension: str) -> str:
    instructions = {
        "mechanism_level_comparison": (
            "Add a mechanism-level comparison that explains how the systems work, "
            "not just what features they list."
        ),
        "innovation_assessment": (
            "Add an innovation assessment that explains why each claimed innovation "
            "is novel relative to prior patterns or MCP."
        ),
        "problem_solution_mapping": (
            "Add a problem-solution map linking each A2A mechanism to the concrete "
            "problem it addresses and the remaining limitation."
        ),
        "tradeoff_analysis": (
            "Add explicit trade-offs, limits, risks, and failure modes."
        ),
        "strategic_implication": (
            "Add non-obvious strategic implications and future ecosystem consequences."
        ),
        "encyclopedia_style_listing_risk": (
            "Reduce feature listing and rewrite major sections around mechanism, "
            "baseline, problem solved, trade-off, and judgment."
        ),
    }
    return instructions.get(dimension, f"Address missing insight dimension: {dimension}.")


def _looks_like_feature_listing(report_lower: str) -> bool:
    feature_words = report_lower.count("feature") + report_lower.count("component")
    analysis_words = (
        report_lower.count("trade-off")
        + report_lower.count("tradeoff")
        + report_lower.count("why")
        + report_lower.count("because")
        + report_lower.count("limitation")
    )
    return feature_words >= 8 and analysis_words < 5
