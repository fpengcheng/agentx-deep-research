from open_deep_research.verifier.revision_action import apply_revision_actions
from open_deep_research.verifier.schemas import RevisionAction


def test_add_citation_formats_chunk_ids_as_internal_markers():
    report = "A claim needs a citation."

    revised = apply_revision_actions(
        report,
        [
            RevisionAction(
                claim_id="C1",
                action="ADD_CITATION",
                old_text=report,
                evidence_ids=["DOC_X_C0000_abc", "E7"],
                reason="Add supporting evidence.",
                start_char=0,
                end_char=len(report),
            )
        ],
    )

    assert "[[cite:DOC_X_C0000_abc]]" in revised
    assert "[E7]" in revised
    assert revised == "A claim needs a citation [[cite:DOC_X_C0000_abc]][E7]."


def test_add_citation_keeps_marker_close_to_chinese_sentence_punctuation():
    report = "这个结论需要引用。"

    revised = apply_revision_actions(
        report,
        [
            RevisionAction(
                claim_id="C1",
                action="ADD_CITATION",
                old_text=report,
                evidence_ids=["DOC_CN_C0001"],
                reason="Add supporting evidence.",
                start_char=0,
                end_char=len(report),
            )
        ],
    )

    assert revised == "这个结论需要引用 [[cite:DOC_CN_C0001]]。"
