"""Lightweight Insight planning for analysis-heavy reports."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

PROTOCOL_DIMENSIONS = [
    "mechanism_level_comparison",
    "innovation_justification",
    "problem_solution_mapping",
    "tradeoff_analysis",
    "boundary_clarity",
    "strategic_implication",
]

PROTOCOL_SECTION_CONTRACT = [
    "Executive Thesis",
    "Mechanism-level Comparison",
    "Innovation Assessment",
    "Problem-Solution Map",
    "Trade-offs and Failure Modes",
    "Strategic Implications",
]


@dataclass
class InsightPlan:
    """Writer-facing plan for analysis depth, not additional retrieval."""

    run_id: str
    task_archetype: str
    required_dimensions: list[str]
    section_targets: list[str]
    missing_analysis_risks: list[str]
    writer_focus: list[str]
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def build_insight_plan(
    *,
    run_id: str,
    research_brief: str,
    coverage_trace: dict[str, Any],
    synthesis_findings: list[dict[str, Any]],
) -> InsightPlan:
    """Build a deterministic insight plan from the prompt and coverage context."""

    task_archetype = detect_task_archetype(research_brief, coverage_trace)
    if task_archetype == "protocol_comparison":
        return InsightPlan(
            run_id=run_id,
            task_archetype=task_archetype,
            required_dimensions=list(PROTOCOL_DIMENSIONS),
            section_targets=list(PROTOCOL_SECTION_CONTRACT),
            missing_analysis_risks=[
                "encyclopedia-style feature listing",
                "innovation claims without prior-art comparison",
                "problem statements not mapped to protocol mechanisms",
                "missing trade-offs, limitations, or boundary conditions",
            ],
            writer_focus=[
                "mechanism -> problem -> baseline -> key difference -> trade-off -> judgment",
                "explain why A2A and MCP are complementary layers rather than simple substitutes",
                "separate supported protocol facts from strategic interpretation",
            ],
            metadata={
                "coverage_item_count": len(coverage_trace.get("items", [])),
                "synthesis_finding_count": len(synthesis_findings),
            },
        )

    return InsightPlan(
        run_id=run_id,
        task_archetype=task_archetype,
        required_dimensions=[
            "mechanism_or_causal_analysis",
            "evidence_synthesis",
            "limitations",
            "practical_implications",
        ],
        section_targets=[
            "Executive Thesis",
            "Mechanisms and Evidence",
            "Limitations and Trade-offs",
            "Implications",
        ],
        missing_analysis_risks=[
            "listing facts without synthesis",
            "weak limitations or implications",
        ],
        writer_focus=[
            "turn covered evidence into explicit analytical claims",
            "include limitations when support is weak or incomplete",
        ],
        metadata={
            "coverage_item_count": len(coverage_trace.get("items", [])),
            "synthesis_finding_count": len(synthesis_findings),
        },
    )


def detect_task_archetype(
    research_brief: str,
    coverage_trace: dict[str, Any],
) -> str:
    """Detect broad task type with conservative keyword rules."""

    text_parts = [research_brief]
    text_parts.extend(
        str(item.get("description", ""))
        for item in coverage_trace.get("items", [])
    )
    text = " ".join(text_parts).lower()
    protocol_terms = {"protocol", "a2a", "mcp", "agent-to-agent", "model context"}
    comparison_terms = {
        "difference",
        "differences",
        "connection",
        "connections",
        "compare",
        "comparison",
        "versus",
        " vs ",
    }
    if any(term in text for term in protocol_terms) and any(
        term in text for term in comparison_terms
    ):
        return "protocol_comparison"
    return "general_research"
