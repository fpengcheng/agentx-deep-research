from datetime import UTC, datetime

from open_deep_research.configuration import Configuration
from open_deep_research.evidence import (
    ChunkEmbeddingRecord,
    ChunkScoreRecord,
    ClaimRecord,
    ClaimSupportRecord,
    DocumentRecord,
    EvidenceChunkRecord,
    EvidenceStore,
    RetrievalEventRecord,
)


def now() -> str:
    return datetime.now(UTC).isoformat()


def test_rag_profile_expands_flags_without_changing_default_profile():
    default_config = Configuration.from_runnable_config({"configurable": {}})

    assert default_config.rag_profile == "baseline"
    assert default_config.enable_dag_research_planning is False
    assert default_config.enable_fulltext_ingestion is False
    assert default_config.enable_chunk_level_evidence is False

    fulltext_config = Configuration.from_runnable_config(
        {"configurable": {"rag_profile": "dag_fulltext"}}
    )

    assert fulltext_config.enable_dag_research_planning is True
    assert fulltext_config.enable_fulltext_ingestion is True
    assert fulltext_config.enable_chunk_level_evidence is True
    assert fulltext_config.enable_hybrid_retrieval is True


def test_explicit_rag_flag_overrides_profile():
    configuration = Configuration.from_runnable_config(
        {
            "configurable": {
                "rag_profile": "dag_fulltext_claim_bound_verified",
                "enable_claim_level_gap_repair": False,
            }
        }
    )

    assert configuration.enable_fulltext_ingestion is True
    assert configuration.enable_claim_evidence_outline is True
    assert configuration.enable_claim_level_verifier is True
    assert configuration.enable_claim_level_gap_repair is False


def test_verified_rag_profile_enables_red_blue_claim_repair_loop():
    configuration = Configuration.from_runnable_config(
        {"configurable": {"rag_profile": "dag_fulltext_claim_bound_verified"}}
    )

    assert configuration.red_blue_enabled is True
    assert configuration.red_blue_mode == "full"
    assert configuration.red_blue_enable_active_search is True
    assert configuration.red_blue_enable_iterative_retrieval is True
    assert configuration.red_blue_active_search_write_back is True


def test_explicit_red_blue_override_wins_over_verified_profile():
    configuration = Configuration.from_runnable_config(
        {
            "configurable": {
                "rag_profile": "dag_fulltext_claim_bound_verified",
                "red_blue_enabled": False,
                "red_blue_mode": "off",
            }
        }
    )

    assert configuration.enable_claim_level_verifier is True
    assert configuration.enable_claim_level_gap_repair is True
    assert configuration.red_blue_enabled is False
    assert configuration.red_blue_mode == "off"


def test_document_chunk_embedding_and_claim_support_roundtrip(tmp_path):
    store = EvidenceStore(str(tmp_path / "evidence.db"))
    timestamp = now()
    document = DocumentRecord(
        document_id="DOC_1",
        canonical_url="https://example.com/report",
        original_url="https://example.com/report?utm=1",
        title="Example Report",
        domain="example.com",
        source_family="official_doc",
        fetched_at=timestamp,
        content_type="text/html",
        content_hash="hash-doc-1",
        parser_version="test-parser-v1",
        citation_safe=True,
        source_quality_tier="high",
        language="en",
        classification_confidence=0.92,
        classification_reason="unit-test",
        metadata_warnings=["unit_warning"],
        metadata={"low_content": False},
    )
    chunk = EvidenceChunkRecord(
        chunk_id="CHUNK_1",
        document_id="DOC_1",
        text="This report states that evidence-centric retrieval improves traceability.",
        section_title="Findings",
        page_num=None,
        char_start=0,
        char_end=72,
        token_count=10,
        chunk_hash="hash-chunk-1",
        created_at=timestamp,
        metadata={"paragraph_index": 1},
    )
    embedding = ChunkEmbeddingRecord(
        chunk_id="CHUNK_1",
        embedding_provider="mock",
        embedding_model="mock-64",
        embedding_dimension=3,
        vector=[0.1, 0.2, 0.3],
        created_at=timestamp,
    )
    retrieval_event = RetrievalEventRecord(
        event_id="EVT_1",
        run_id="run-a",
        task_id="T1",
        query="evidence-centric retrieval",
        provider="local_mock",
        source_family_requested=["official_doc"],
        source_family_allowed=["official_doc"],
        timestamp=timestamp,
        num_candidates=1,
        num_fetched=1,
        num_documents_written=1,
        num_chunks_written=1,
    )
    score = ChunkScoreRecord(
        score_id="SCORE_1",
        run_id="run-a",
        chunk_id="CHUNK_1",
        event_id="EVT_1",
        task_id="T1",
        relevance_score=0.8,
        final_score=0.9,
        final_rank=1,
    )
    claim = ClaimRecord(
        claim_id="CLAIM_1",
        run_id="run-a",
        claim_text="Evidence-centric retrieval improves traceability.",
        created_at=timestamp,
    )
    support = ClaimSupportRecord(
        claim_id="CLAIM_1",
        chunk_id="CHUNK_1",
        run_id="run-a",
        support_label="supported",
        support_score=0.95,
        rationale="The chunk directly states the claim.",
        verifier_model="test",
        verified_at=timestamp,
    )

    store.write_document(document)
    store.write_chunks([chunk])
    store.write_chunk_embeddings([embedding])
    store.write_retrieval_event(retrieval_event)
    store.write_chunk_scores([score])
    store.mark_chunks_selected_for_writer(
        run_id="run-a",
        task_id="T1",
        chunk_ids=["CHUNK_1"],
        stage="writer",
    )
    store.write_claims([claim])
    store.write_claim_supports([support])

    assert store.get_document("DOC_1") == document
    assert store.get_document_by_url("https://example.com/report") == document
    assert store.get_document_by_hash("hash-doc-1") == document
    assert store.get_chunk("CHUNK_1") == chunk
    assert store.get_chunks(["CHUNK_1"]) == [chunk]
    assert store.get_chunks_by_document("DOC_1") == [chunk]
    assert store.get_chunk_embeddings(["CHUNK_1"], "mock", "mock-64") == {
        "CHUNK_1": [0.1, 0.2, 0.3]
    }
    assert store.get_top_chunks_for_task("run-a", "T1") == [chunk]
    assert store.get_top_chunks_for_task("run-b", "T1") == []
    assert store.get_claim_supports("run-a", "CLAIM_1") == [support]
    assert store.get_claim_supports("run-b", "CLAIM_1") == []

    trace = store.export_rag_trace("run-a")
    assert trace["counts"]["documents"] == 1
    assert trace["counts"]["chunks"] == 1
    assert trace["counts"]["retrieval_events"] == 1
    assert trace["counts"]["writer_selected_chunks"] == 1
    assert trace["counts"]["claims"] == 1
    assert trace["counts"]["claim_supports"] == 1
    assert trace["retrieval_events"][0]["source_family_requested"] == ["official_doc"]
    assert trace["retrieval_events"][0]["metadata"]["query_constraint_trace"] == {
        "query": "evidence-centric retrieval",
        "constraints": {},
        "selected_providers": ["local_mock"],
        "blocked_providers": [],
        "source_policy": None,
        "source_family_requested": ["official_doc"],
        "source_family_allowed": ["official_doc"],
        "rationale": "No explicit query constraints recorded for this retrieval event.",
    }


def test_parent_child_chunk_helpers_roundtrip(tmp_path):
    store = EvidenceStore(str(tmp_path / "evidence.db"))
    timestamp = now()
    document = DocumentRecord(
        document_id="DOC_PARENT",
        canonical_url="https://example.com/parent",
        title="Parent Context",
        domain="example.com",
        source_family="official_doc",
        fetched_at=timestamp,
        content_type="text/plain",
        content_hash="hash-parent",
        parser_version="test",
    )
    parent = EvidenceChunkRecord(
        chunk_id="DOC_PARENT_P0000",
        document_id=document.document_id,
        text="Parent section context.",
        token_count=3,
        chunk_hash="hash-parent-chunk",
        created_at=timestamp,
        metadata={"chunk_level": "parent", "child_chunk_ids": ["DOC_PARENT_C0000", "DOC_PARENT_C0001"]},
    )
    child = EvidenceChunkRecord(
        chunk_id="DOC_PARENT_C0000",
        document_id=document.document_id,
        text="Child evidence.",
        token_count=2,
        chunk_hash="hash-child",
        created_at=timestamp,
        metadata={"chunk_level": "child", "parent_chunk_id": parent.chunk_id},
    )
    sibling = EvidenceChunkRecord(
        chunk_id="DOC_PARENT_C0001",
        document_id=document.document_id,
        text="Sibling evidence.",
        token_count=2,
        chunk_hash="hash-sibling",
        created_at=timestamp,
        metadata={"chunk_level": "child", "parent_chunk_id": parent.chunk_id},
    )

    store.write_document(document)
    store.write_chunks([parent, child, sibling])

    assert store.get_parent_chunk(child) == parent
    assert store.get_sibling_chunks(child) == [sibling]
