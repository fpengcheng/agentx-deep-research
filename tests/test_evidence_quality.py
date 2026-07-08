from pathlib import Path

from open_deep_research.evidence import EvidenceStore, build_writer_evidence_blocks
from open_deep_research.evidence.quality import aggregate_task_evidence_quality


def create_low_quality_external_evidence(evidence_store: EvidenceStore) -> int:
    return evidence_store.add_evidence(
        task_id="T1",
        query="test",
        source_url="https://example.com/source",
        title="Example Source",
        chunk_text="This is a usable external evidence chunk.",
        summary="Evidence summary",
        search_provider_chain=["tavily"],
        retrieval_status="success",
        evidence_quality="low",
        evidence_quality_reason="External source exists but has not been selected by compression.",
        is_external_source=True,
        selected_stage="raw",
        selected_for_writer=False,
        relevance_score=None,
        mmr_score=None,
        embedding_path=None,
        score=0.8,
    )


def test_failed_retrieval_evidence_quality_none(tmp_path: Path):
    evidence_store = EvidenceStore(str(tmp_path / "evidence.db"))
    evidence_id = evidence_store.add_evidence(
        task_id="T1",
        query="test",
        source_url="",
        title="",
        chunk_text="",
        summary="",
        search_provider_chain=["local_mock"],
        retrieval_status="failed",
        evidence_quality="none",
        evidence_quality_reason="No usable external evidence.",
        is_external_source=False,
        selected_stage="raw",
        selected_for_writer=False,
        relevance_score=None,
        mmr_score=None,
        embedding_path=None,
        score=0.0,
    )

    evidence = evidence_store.get_by_ids([evidence_id])[0]
    assert evidence["evidence_quality"] == "none"
    assert evidence["evidence_quality_reason"] == "No usable external evidence."


def test_l1_selected_updates_quality_to_medium(tmp_path: Path):
    evidence_store = EvidenceStore(str(tmp_path / "evidence.db"))
    evidence_id = create_low_quality_external_evidence(evidence_store)

    evidence_store.update_evidence_quality(
        evidence_id=evidence_id,
        evidence_quality="medium",
        evidence_quality_reason="Selected by L1 similarity.",
        selected_stage="L1",
        relevance_score=0.76,
    )

    evidence = evidence_store.get_by_ids([evidence_id])[0]
    assert evidence["evidence_quality"] == "medium"
    assert evidence["selected_stage"] == "L1"
    assert evidence["relevance_score"] == 0.76


def test_mmr_selected_updates_quality_to_high(tmp_path: Path):
    evidence_store = EvidenceStore(str(tmp_path / "evidence.db"))
    evidence_id = create_low_quality_external_evidence(evidence_store)

    evidence_store.update_evidence_quality(
        evidence_id=evidence_id,
        evidence_quality="high",
        evidence_quality_reason="Selected by MMR.",
        selected_stage="L2_MMR",
        mmr_score=0.64,
    )

    evidence = evidence_store.get_by_ids([evidence_id])[0]
    assert evidence["evidence_quality"] == "high"
    assert evidence["selected_stage"] == "L2_MMR"
    assert evidence["mmr_score"] == 0.64


def test_writer_selected_marks_evidence_used(tmp_path: Path):
    evidence_store = EvidenceStore(str(tmp_path / "evidence.db"))
    evidence_id = create_low_quality_external_evidence(evidence_store)

    evidence_store.update_evidence_quality(
        evidence_id=evidence_id,
        evidence_quality="high",
        evidence_quality_reason="Included in writer context.",
        selected_stage="writer",
        selected_for_writer=True,
    )
    evidence_store.mark_used(evidence_id)

    evidence = evidence_store.get_by_ids([evidence_id])[0]
    assert evidence["evidence_quality"] == "high"
    assert evidence["selected_stage"] == "writer"
    assert evidence["selected_for_writer"] == 1
    assert evidence["used_count"] == 1


def test_aggregate_task_evidence_quality():
    assert aggregate_task_evidence_quality(
        [{"evidence_quality": "high"}, {"evidence_quality": "high"}]
    ) == "high"
    assert aggregate_task_evidence_quality(
        [{"evidence_quality": "medium"}, {"evidence_quality": "low"}]
    ) == "medium"
    assert aggregate_task_evidence_quality([{"evidence_quality": "low"}]) == "low"
    assert aggregate_task_evidence_quality([]) == "none"


def test_writer_input_contains_evidence_quality():
    evidence_blocks = build_writer_evidence_blocks(
        [
            {
                "id": 1,
                "evidence_quality": "high",
                "evidence_quality_reason": "Included in final writer evidence context.",
                "selected_stage": "writer",
                "selected_for_writer": True,
                "title": "Test Source",
                "source_url": "https://example.com",
                "summary": "summary",
                "chunk_text": "chunk",
                "relevance_score": 0.82,
                "mmr_score": 0.67,
            }
        ]
    )

    assert "[E1]" in evidence_blocks
    assert "Quality: high" in evidence_blocks
    assert "Selected stage: writer" in evidence_blocks
