from open_deep_research.writer import (
    ClaimEvidenceOutline,
    ClaimEvidenceOutlineItem,
    build_claim_evidence_outline,
    render_claim_bound_writer_context,
)


def test_claim_bound_outline_uses_chunk_markers_from_coverage_map():
    outline = build_claim_evidence_outline(
        coverage_map={
            "sections": [
                {
                    "section_title": "Evidence-backed section",
                    "coverage_ids": ["COV_EVIDENCE"],
                    "coverage_status": "covered",
                    "evidence_ids": ["E1"],
                    "top_evidence": [
                        {
                            "chunk_id": "DOC_X_C0000_abc",
                            "excerpt": "Full-text chunks should support factual claims.",
                        }
                    ],
                },
                {
                    "section_title": "Weak section",
                    "coverage_ids": ["COV_GAP"],
                    "coverage_status": "missing",
                    "evidence_ids": [],
                    "top_evidence": [],
                    "limitations": ["No full-text source was selected."],
                },
            ]
        }
    )

    payload = outline.to_dict()
    assert payload["outline_id"] == "claim_outline"
    assert payload["run_id"] is None
    assert payload["items"][0]["action"] == "keep"
    assert payload["items"][0]["citation_markers"] == ["[[cite:DOC_X_C0000_abc]]"]
    assert payload["items"][0]["risk_level"] == "medium"
    assert payload["items"][0]["required_evidence_count"] == 1
    assert payload["items"][0]["coverage_ids"] == ["COV_EVIDENCE"]
    assert payload["items"][0]["section_hint"] == "Evidence-backed section"
    assert payload["items"][1]["action"] == "mark_uncertain"
    assert payload["summary"]["keep_claim_count"] == 1
    assert payload["summary"]["claims_without_evidence"] == 1
    assert payload["summary"]["avg_chunks_per_keep_claim"] == 1.0
    assert payload["summary"]["coverage_ids_covered"] == ["COV_EVIDENCE"]
    assert payload["summary"]["coverage_ids_missing"] == ["COV_GAP"]

    context = render_claim_bound_writer_context(outline)

    assert "[CLAIM_BOUND_WRITER_CONTEXT_BEGIN]" in context
    assert "# Writer Contract" in context
    assert "# Coverage Requirements" in context
    assert "# KEEPABLE CLAIMS" in context
    assert "# REPAIR CLAIMS" in context
    assert "# DROP CLAIMS" in context
    assert "- Only use KEEPABLE CLAIMS as factual claims." in context
    assert "- Every factual claim must include exact [[cite:CHUNK_ID]]." in context
    assert "- COV_EVIDENCE" in context
    assert "- COV_GAP" in context
    assert "[[cite:DOC_X_C0000_abc]]" in context
    assert "chunk_id: DOC_X_C0000_abc" in context
    assert "page/section: Evidence-backed section" in context


def test_claim_bound_outline_falls_back_to_fulltext_evidence_rows():
    outline = build_claim_evidence_outline(
        coverage_map=None,
        run_id="run-writer",
        evidence_rows=[
            {
                "id": 7,
                "summary": "A source states that chunk-bound citations improve traceability.",
                "metadata": {"chunk_id": "DOC_Y_C0001_def"},
            }
        ],
    )

    assert outline.outline_id == "claim_outline:run-writer"
    assert outline.run_id == "run-writer"
    assert outline.items[0].evidence_ids == ["E7"]
    assert outline.items[0].citation_markers == ["[[cite:DOC_Y_C0001_def]]"]


def test_claim_bound_outline_prefers_supported_claims_from_coverage_pack():
    outline = build_claim_evidence_outline(
        coverage_map={
            "sections": [
                {
                    "section_title": "Claim-bound Evidence",
                    "coverage_ids": ["COV_CLAIM"],
                    "coverage_status": "covered",
                    "top_evidence": [
                        {
                            "evidence_id": "E1",
                            "chunk_id": "DOC_CLAIM_C0000",
                            "support_status": "supported",
                            "supported_claims": [
                                "The benchmark reports recall@10.",
                                "The paper discusses limitations.",
                            ],
                        },
                        {
                            "evidence_id": "E2",
                            "chunk_id": "DOC_BAD_C0000",
                            "support_status": "unsupported",
                            "supported_claims": [
                                "This unsupported claim must not become writer-visible."
                            ],
                        },
                    ],
                }
            ]
        }
    )

    payload = outline.to_dict()
    context = render_claim_bound_writer_context(outline)

    assert [item["action"] for item in payload["items"]] == [
        "keep",
        "keep",
        "repair",
    ]
    assert payload["items"][0]["claim_text"] == "The benchmark reports recall@10."
    assert payload["items"][0]["citation_markers"] == ["[[cite:DOC_CLAIM_C0000]]"]
    assert payload["items"][2]["chunk_ids"] == []
    assert "The benchmark reports recall@10." in context
    assert "The paper discusses limitations." in context
    assert "This unsupported claim must not become writer-visible." not in context
    assert "CO1_2_1: action=repair" in context


def test_claim_bound_writer_context_hides_drop_and_repair_claim_text():
    outline = ClaimEvidenceOutline(
        items=[
            ClaimEvidenceOutlineItem(
                claim_id="KEEP_1",
                claim_text="Supported claim may enter the writer context.",
                action="keep",
                chunk_ids=["DOC_KEEP_C0000"],
                rationale="Supported by chunk evidence.",
            ),
            ClaimEvidenceOutlineItem(
                claim_id="DROP_1",
                claim_text="Forbidden unsupported claim text must not be shown.",
                action="drop",
                rationale="Unsupported after verifier.",
            ),
            ClaimEvidenceOutlineItem(
                claim_id="REPAIR_1",
                claim_text="Repair-only claim text must not be shown yet.",
                action="repair",
                rationale="Needs claim-level gap repair first.",
            ),
        ]
    )

    context = render_claim_bound_writer_context(outline)
    summary = outline.writer_contract_summary()

    assert "Supported claim may enter the writer context." in context
    assert "[[cite:DOC_KEEP_C0000]]" in context
    assert "Forbidden unsupported claim text must not be shown." not in context
    assert "Repair-only claim text must not be shown yet." not in context
    assert "# REPAIR CLAIMS" in context
    assert "# DROP CLAIMS" in context
    assert "DROP_1: action=drop" in context
    assert "REPAIR_1: action=repair" in context
    assert summary["writer_visible_claim_ids"] == ["KEEP_1"]
    assert summary["excluded_items"] == 2
