"""Coverage-level synthesis for Agent-X v2."""

from open_deep_research.synthesis.insight_card_checker import check_insight_cards
from open_deep_research.synthesis.insight_cards import (
    InsightCard,
    build_insight_cards,
)
from open_deep_research.synthesis.insight_plan import (
    InsightPlan,
    build_insight_plan,
    detect_task_archetype,
)
from open_deep_research.synthesis.schemas import (
    SynthesisFinding,
    SynthesisResult,
)
from open_deep_research.synthesis.synthesis_engine import build_synthesis_result
from open_deep_research.synthesis.synthesis_trace_writer import (
    write_synthesis_findings,
    write_synthesis_trace,
)

__all__ = [
    "SynthesisFinding",
    "SynthesisResult",
    "InsightCard",
    "InsightPlan",
    "build_insight_cards",
    "build_insight_plan",
    "build_synthesis_result",
    "check_insight_cards",
    "detect_task_archetype",
    "write_synthesis_findings",
    "write_synthesis_trace",
]
