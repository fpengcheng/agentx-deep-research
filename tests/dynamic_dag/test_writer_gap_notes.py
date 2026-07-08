from open_deep_research.writer.coverage_aware_writer import (
    build_coverage_aware_writer_inputs,
    render_coverage_aware_findings,
)


def test_writer_inputs_include_evidence_gap_notes():
    coverage_trace = {
        "high_priority_gaps": ["COV_001"],
        "items": [{"coverage_id": "COV_001", "status": "missing"}],
    }
    notes = [
        {
            "coverage_id": "COV_001",
            "reason": "budget exhausted",
            "final_status": "missing",
            "writer_instruction": "Mention the limitation.",
        }
    ]

    coverage_map, writer_trace = build_coverage_aware_writer_inputs(
        coverage_trace=coverage_trace,
        synthesis_findings=[],
        gap_repair_summary=None,
        coverage_evidence_packs=[],
        evidence_gap_notes=notes,
    )
    rendered = render_coverage_aware_findings(
        synthesis_findings=[],
        coverage_trace=coverage_trace,
        gap_repair_summary=None,
        coverage_evidence_packs=[],
        evidence_gap_notes=notes,
    )

    assert coverage_map["evidence_gap_notes"] == notes
    assert writer_trace["evidence_gap_note_count"] == 1
    assert "Evidence Gap Notes" in rendered
    assert "Mention the limitation." in rendered

