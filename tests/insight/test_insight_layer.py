from open_deep_research.synthesis.insight_card_checker import check_insight_cards
from open_deep_research.synthesis.insight_cards import build_insight_cards
from open_deep_research.synthesis.insight_plan import build_insight_plan
from open_deep_research.writer.insight_preflight import assess_insight_preflight
from open_deep_research.writer.writer_argument_input_builder import (
    build_writer_argument_input,
)


def _coverage_trace():
    return {
        "plan_id": "coverage_drb069",
        "high_priority_gaps": [],
        "items": [
            {
                "coverage_id": "COV_A2A_MCP_LAYER",
                "description": "Compare A2A and MCP protocol layers.",
                "status": "covered",
                "evidence_ids": ["E1", "E2"],
            },
            {
                "coverage_id": "COV_AGENT_CARD",
                "description": "Explain Agent Card discovery innovation.",
                "status": "covered",
                "evidence_ids": ["E3"],
            },
            {
                "coverage_id": "COV_TRADEOFFS",
                "description": "Explain security and trust trade-offs.",
                "status": "covered",
                "evidence_ids": ["E4"],
            },
        ],
    }


def _findings():
    return [
        {
            "finding_id": "FIND_001",
            "coverage_ids": ["COV_A2A_MCP_LAYER"],
            "statement": "A2A and MCP occupy different protocol layers.",
            "evidence_ids": ["E1", "E2"],
            "recommended_report_section": "Architecture and Layering",
        },
        {
            "finding_id": "FIND_002",
            "coverage_ids": ["COV_AGENT_CARD"],
            "statement": "Agent Card supports capability discovery.",
            "evidence_ids": ["E3"],
            "recommended_report_section": "Agent Card Discovery",
        },
        {
            "finding_id": "FIND_003",
            "coverage_ids": ["COV_TRADEOFFS"],
            "statement": "Trust and security remain important A2A trade-offs.",
            "evidence_ids": ["E4"],
            "recommended_report_section": "Security Risks",
        },
    ]


def test_protocol_comparison_insight_plan_dimensions():
    plan = build_insight_plan(
        run_id="drb069",
        research_brief=(
            "Explain the differences and connections between A2A protocol "
            "and MCP protocol."
        ),
        coverage_trace=_coverage_trace(),
        synthesis_findings=_findings(),
    )

    assert plan.task_archetype == "protocol_comparison"
    assert "mechanism_level_comparison" in plan.required_dimensions
    assert "innovation_justification" in plan.required_dimensions
    assert "problem_solution_mapping" in plan.required_dimensions
    assert "tradeoff_analysis" in plan.required_dimensions


def test_insight_cards_and_checker_require_analysis_fields():
    plan = build_insight_plan(
        run_id="drb069",
        research_brief="Compare A2A protocol and MCP protocol.",
        coverage_trace=_coverage_trace(),
        synthesis_findings=_findings(),
    ).to_dict()
    cards = [
        card.to_dict()
        for card in build_insight_cards(
            insight_plan=plan,
            coverage_trace=_coverage_trace(),
            synthesis_findings=_findings(),
            coverage_evidence_packs=[],
            max_cards=8,
        )
    ]
    checked_cards, trace = check_insight_cards(cards)

    assert len(checked_cards) >= 5
    assert trace["supported_cards"] >= 1
    for card in checked_cards:
        assert card["mechanism"]
        assert card["problem_solved"]
        assert card["baseline_or_prior_approach"]
        assert card["tradeoff_or_limitation"]
        assert card["judgment"]
        assert card["evidence_ids"] or card["support_status"] == "gap"


def test_insight_card_checker_marks_missing_baseline_as_gap():
    cards = [
        {
            "insight_id": "INSIGHT_001",
            "mechanism": "Mechanism",
            "problem_solved": "Problem",
            "baseline_or_prior_approach": "",
            "key_difference": "Difference",
            "tradeoff_or_limitation": "Tradeoff",
            "judgment": "Judgment",
            "evidence_ids": ["E1"],
            "support_status": "supported",
        }
    ]

    checked_cards, trace = check_insight_cards(cards)

    assert checked_cards[0]["support_status"] == "gap"
    assert "baseline_or_prior_approach" in checked_cards[0]["missing_fields"]
    assert trace["gap_cards"] == 1


def test_writer_argument_input_and_preflight_detect_missing_sections():
    plan = build_insight_plan(
        run_id="drb069",
        research_brief="Compare A2A protocol and MCP protocol.",
        coverage_trace=_coverage_trace(),
        synthesis_findings=_findings(),
    ).to_dict()
    cards, _ = check_insight_cards(
        [
            card.to_dict()
            for card in build_insight_cards(
                insight_plan=plan,
                coverage_trace=_coverage_trace(),
                synthesis_findings=_findings(),
                coverage_evidence_packs=[],
                max_cards=8,
            )
        ]
    )
    writer_input = build_writer_argument_input(
        insight_plan=plan,
        insight_cards=cards,
    )

    preflight = assess_insight_preflight(
        run_id="drb069",
        draft_report="## A2A\nA2A has features.\n## MCP\nMCP has tools.",
        writer_argument_input=writer_input,
    )

    assert writer_input["task_archetype"] == "protocol_comparison"
    assert writer_input["insight_cards"]
    assert preflight.estimated_insight_quality == "weak"
    assert "tradeoff_analysis" in preflight.missing_dimensions
    assert preflight.should_revise is True
