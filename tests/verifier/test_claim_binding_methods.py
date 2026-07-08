from datetime import UTC, datetime
from pathlib import Path

import pytest

from open_deep_research.configuration import Configuration
from open_deep_research.evidence import DocumentRecord, EvidenceChunkRecord, EvidenceStore
from open_deep_research.verifier.evidence_binder import bind_claims_to_evidence
from open_deep_research.verifier.schemas import AtomicClaim


def _config() -> Configuration:
    return Configuration.from_runnable_config(
        {
            "configurable": {
                "embedding_provider": "mock",
                "embedding_fallback_provider": "mock",
                "enable_chunk_level_evidence": True,
                "enable_hybrid_retrieval": True,
            }
        }
    )


def _document(document_id: str = "DOC_BIND") -> DocumentRecord:
    return DocumentRecord(
        document_id=document_id,
        canonical_url=f"https://example.com/{document_id}",
        original_url=f"https://example.com/{document_id}",
        title=document_id,
        domain="example.com",
        source_family="official_doc",
        fetched_at=datetime.now(UTC).isoformat(),
        content_type="text/plain",
        content_hash=f"hash-{document_id}",
        parser_version="test",
    )


def _chunk(chunk_id: str, document_id: str, text: str) -> EvidenceChunkRecord:
    return EvidenceChunkRecord(
        chunk_id=chunk_id,
        document_id=document_id,
        text=text,
        section_title="Binding",
        token_count=len(text.split()),
        chunk_hash=f"hash-{chunk_id}",
        created_at=datetime.now(UTC).isoformat(),
    )


def _add_legacy_evidence(
    store: EvidenceStore,
    *,
    claim_id: str = "CLAIM_LEGACY",
    selected_for_writer: bool = True,
    metadata: dict | None = None,
) -> int:
    return store.add_evidence(
        task_id=f"T_{claim_id}",
        query="claim evidence binding",
        source_url=f"https://example.com/{claim_id}",
        title=f"Evidence for {claim_id}",
        chunk_text=f"{claim_id} is supported by legacy evidence memory.",
        summary=f"{claim_id} legacy support.",
        search_provider="unit",
        retrieval_status="success",
        evidence_quality="high",
        evidence_quality_reason="unit fixture",
        is_external_source=True,
        selected_stage="writer",
        selected_for_writer=selected_for_writer,
        relevance_score=0.9,
        mmr_score=0.8,
        embedding_path=None,
        score=0.9,
        metadata=metadata,
    )


async def _install_deterministic_embeddings(monkeypatch) -> None:
    async def fake_embed_with_fallback(*, texts, primary_provider, fallback_provider):
        del primary_provider, fallback_provider
        vectors = []
        for text in texts:
            lowered = text.lower()
            if "active" in lowered:
                vectors.append([1.0, 0.0, 0.0])
            elif "legacy" in lowered:
                vectors.append([0.0, 1.0, 0.0])
            else:
                vectors.append([0.0, 0.0, 1.0])
        return vectors, {"embedding_mode": "unit"}

    monkeypatch.setattr(
        "open_deep_research.verifier.evidence_binder.create_embedding_provider",
        lambda _config: object(),
    )
    monkeypatch.setattr(
        "open_deep_research.verifier.evidence_binder.create_fallback_embedding_provider",
        lambda _config: object(),
    )
    monkeypatch.setattr(
        "open_deep_research.verifier.evidence_binder.embed_with_fallback",
        fake_embed_with_fallback,
    )


@pytest.mark.asyncio
async def test_claim_binding_method_priority_marker_then_chunk_retriever(tmp_path: Path):
    store = EvidenceStore(str(tmp_path / "evidence.db"))
    document = _document()
    chunk = _chunk(
        "DOC_BIND_C0001",
        document.document_id,
        "Chunk retriever binds claims to full-text evidence.",
    )
    store.write_document(document)
    store.write_chunks([chunk])
    evidence_id = _add_legacy_evidence(store, claim_id="CLAIM_MARKER")
    claims = [
        AtomicClaim(
            claim_id="CLAIM_MARKER",
            claim_text="Marker claim is supported by legacy evidence memory.",
            citation_markers=[f"E{evidence_id}"],
        ),
        AtomicClaim(
            claim_id="CLAIM_CHUNK",
            claim_text="Chunk retriever binds claims to full-text evidence.",
        ),
    ]

    bindings = await bind_claims_to_evidence(
        claims=claims,
        evidence_db_path=str(tmp_path / "evidence.db"),
        configurable=_config(),
    )

    assert [binding.binding_method for binding in bindings] == [
        "citation_marker",
        "candidate_dense_rerank",
    ]
    assert bindings[0].bound_evidence[0].evidence_id == f"E{evidence_id}"
    assert bindings[1].bound_evidence[0].evidence_id == chunk.chunk_id


@pytest.mark.asyncio
async def test_claim_binding_methods_distinguish_legacy_and_active_search(
    tmp_path: Path,
    monkeypatch,
):
    await _install_deterministic_embeddings(monkeypatch)
    store = EvidenceStore(str(tmp_path / "evidence.db"))
    legacy_id = _add_legacy_evidence(store, claim_id="CLAIM_LEGACY")
    active_id = _add_legacy_evidence(
        store,
        claim_id="CLAIM_ACTIVE",
        selected_for_writer=False,
        metadata={
            "claim_id": "CLAIM_ACTIVE",
            "source_stage": "claim_level_gap_repair",
        },
    )
    active_rows = store.list_claim_active_search_evidence(
        claim_id="CLAIM_ACTIVE",
        source_stage="claim_level_gap_repair",
    )
    claims = [
        AtomicClaim(
            claim_id="CLAIM_LEGACY",
            claim_text="CLAIM_LEGACY is supported by legacy evidence memory.",
        ),
        AtomicClaim(
            claim_id="CLAIM_ACTIVE",
            claim_text="CLAIM_ACTIVE is supported by active search evidence.",
        ),
    ]

    bindings = await bind_claims_to_evidence(
        claims=claims,
        evidence_db_path=str(tmp_path / "evidence.db"),
        configurable=_config(),
        claim_scoped_candidate_rows={"CLAIM_ACTIVE": active_rows},
    )

    assert [binding.binding_method for binding in bindings] == [
        "legacy_evidence",
        "active_search",
    ]
    assert bindings[0].bound_evidence[0].evidence_id == f"E{legacy_id}"
    assert bindings[1].bound_evidence[0].evidence_id == f"E{active_id}"
