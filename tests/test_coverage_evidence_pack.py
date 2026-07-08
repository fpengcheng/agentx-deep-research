
from open_deep_research.coverage import build_coverage_evidence_packs
from open_deep_research.deep_researcher import (
    _build_coverage_claim_alignment_trace,
    _refresh_coverage_evidence_pack_claim_support,
)
from open_deep_research.engine.research_engine import AgentXResearchEngine
from open_deep_research.evidence import (
    ClaimRecord,
    ClaimSupportRecord,
    DocumentRecord,
    EvidenceChunkRecord,
    EvidenceStore,
)
from open_deep_research.writer import render_coverage_aware_findings


def test_coverage_evidence_pack_filters_low_quality_and_unselected_evidence():
    coverage_trace = {
        "items": [
            {
                "coverage_id": "COV_001",
                "description": "Compare representative methods and metrics.",
                "status": "covered",
                "evidence_ids": ["E1", "E2", "E3"],
            }
        ]
    }
    packs = build_coverage_evidence_packs(
        coverage_trace=coverage_trace,
        evidence_rows=[
            {
                "id": 1,
                "title": "Benchmark paper",
                "source_url": "https://example.com/a",
                "source_family": "journal",
                "evidence_quality": "high",
                "selected_for_writer": True,
                "chunk_text": "A 2024 paper reports benchmark metrics and limitations.",
                "metadata": {
                    "chunk_id": "DOC_A_C0000_abc",
                    "parent_chunk_id": "DOC_A_P0000_parent",
                    "parent_context": "Parent section context with surrounding benchmark details.",
                    "citation_safe": True,
                    "source_quality_tier": "high",
                    "support_status": "supported",
                    "supported_claims": [
                        "A 2024 paper reports benchmark metrics.",
                        "The study identifies limitations.",
                    ],
                    "citation_anchor": {
                        "chunk_id": "DOC_A_C0000_abc",
                        "parent_chunk_id": "DOC_A_P0000_parent",
                        "section": "Evaluation",
                    },
                },
            },
            {
                "id": 2,
                "title": "Low quality blog",
                "source_url": "https://example.com/b",
                "source_family": "web",
                "evidence_quality": "low",
                "selected_for_writer": True,
                "chunk_text": "Unsupported claim.",
            },
            {
                "id": 3,
                "title": "Unselected journal source",
                "source_url": "https://example.com/c",
                "source_family": "journal",
                "evidence_quality": "high",
                "selected_for_writer": False,
                "chunk_text": "Should not enter writer pack.",
            },
        ],
    )

    payload = packs[0].to_dict()
    assert payload["coverage_id"] == "COV_001"
    assert len(payload["top_evidence"]) == 1
    assert payload["top_evidence"][0]["evidence_id"] == "E1"
    assert payload["top_evidence"][0]["evidence_quality"] == "high"
    assert payload["top_evidence"][0]["chunk_id"] == "DOC_A_C0000_abc"
    assert payload["top_evidence"][0]["parent_chunk_id"] == "DOC_A_P0000_parent"
    assert "Parent section context" in payload["top_evidence"][0]["parent_context"]
    assert payload["top_evidence"][0]["citation_safe"] is True
    assert payload["top_evidence"][0]["source_quality_tier"] == "high"
    assert payload["top_evidence"][0]["support_status"] == "supported"
    assert payload["top_evidence"][0]["supported_claims"] == [
        "A 2024 paper reports benchmark metrics.",
        "The study identifies limitations.",
    ]
    assert payload["top_evidence"][0]["citation_anchor"]["section"] == "Evaluation"
    assert payload["source_diversity"] == {"journal": 1}
    assert payload["evidence_coverage"] == {
        "evidence_count": 1,
        "strong_evidence_count": 1,
        "traceable_evidence_count": 1,
        "citation_safe_count": 1,
        "unique_source_count": 1,
        "support_status_counts": {"supported": 1},
        "supported_claims": [
            "A 2024 paper reports benchmark metrics.",
            "The study identifies limitations.",
        ],
        "has_claim_support": True,
    }
    assert "benchmark metrics" in payload["high_value_excerpts"][0]

    rendered = render_coverage_aware_findings(
        synthesis_findings=[
            {
                "finding_id": "F1",
                "statement": "Metrics are reported.",
                "coverage_ids": ["COV_001"],
                "evidence_ids": ["E1"],
            }
        ],
        coverage_trace=coverage_trace,
        gap_repair_summary=None,
        coverage_evidence_packs=packs,
    )
    assert "[[cite:DOC_A_C0000_abc]]" in rendered
    assert "Evidence coverage: evidence=1, strong=1, traceable=1" in rendered
    assert "Support status: supported" in rendered
    assert "Supported claims: A 2024 paper reports benchmark metrics.; The study identifies limitations." in rendered
    assert "Parent chunk: DOC_A_P0000_parent" in rendered
    assert "Parent section context" in rendered


def test_coverage_evidence_pack_surfaces_structured_table_visual_evidence():
    coverage_trace = {
        "items": [
            {
                "coverage_id": "COV_STRUCTURED",
                "description": "Compare table and visual metrics.",
                "status": "covered",
                "evidence_ids": ["E10"],
            }
        ]
    }
    packs = build_coverage_evidence_packs(
        coverage_trace=coverage_trace,
        evidence_rows=[
            {
                "id": 10,
                "title": "Structured report",
                "source_url": "https://example.com/structured",
                "source_family": "official_doc",
                "evidence_quality": "high",
                "selected_for_writer": True,
                "chunk_text": "The report includes a table and chart with revenue metrics.",
                "metadata": {
                    "chunk_id": "DOC_STRUCTURED_C0001",
                    "citation_safe": True,
                    "table_count": 1,
                    "table_columns": [["Year", "Revenue"]],
                    "table_rows": [[["2024", "42"]]],
                    "has_visual": True,
                    "visual_kinds": ["bar_chart"],
                    "visual_data_points": ["2024 revenue=42"],
                    "caption_texts": ["Revenue by year"],
                },
            }
        ],
    )

    payload = packs[0].to_dict()
    top = payload["top_evidence"][0]
    assert top["structured_evidence"]["table"]["columns"] == ["Year", "Revenue"]
    assert top["structured_evidence"]["visual"]["data_points"] == ["2024 revenue=42"]
    assert "Structured Evidence:" in top["structured_evidence_text"]

    rendered = render_coverage_aware_findings(
        synthesis_findings=[
            {
                "finding_id": "F_STRUCTURED",
                "statement": "Structured metrics are available.",
                "coverage_ids": ["COV_STRUCTURED"],
                "evidence_ids": ["E10"],
            }
        ],
        coverage_trace=coverage_trace,
        gap_repair_summary=None,
        coverage_evidence_packs=packs,
    )
    assert "Structured evidence:" in rendered
    assert "Columns: Year; Revenue" in rendered
    assert "Data points: 2024 revenue=42" in rendered


def test_engine_hydrates_stale_aggregated_evidence_rows_before_pack_build(tmp_path):
    evidence_db = tmp_path / "evidence.db"
    store = EvidenceStore(str(evidence_db))
    evidence_id = store.add_evidence(
        task_id="T1",
        query="A2A MCP comparison",
        source_url="https://example.com/a2a",
        title="A2A protocol evidence",
        chunk_text="A2A uses agent cards and task handoff for interoperable agents.",
        summary="A2A evidence summary",
        search_provider="tavily",
        retrieval_status="success",
        evidence_quality="high",
        evidence_quality_reason="Selected by chunk compression.",
        is_external_source=True,
        selected_stage="writer",
        selected_for_writer=True,
        relevance_score=0.9,
        mmr_score=0.8,
        embedding_path=None,
        score=0.9,
        metadata={
            "chunk_id": "DOC_A2A_C0000",
            "coverage_ids": ["COV_001"],
            "citation_safe": True,
            "support_status": "supported",
            "supported_claims": ["A2A uses agent cards."],
        },
    )
    aggregated_results = {
        "evidence_rows": [
            {
                "evidence_id": f"E{evidence_id}",
                "evidence_quality": "low",
                "selected_for_writer": False,
            }
        ]
    }
    engine = AgentXResearchEngine(
        state={},
        config={
            "configurable": {
                "dag_trace_dir": str(tmp_path),
                "evidence_store_path": str(evidence_db),
            }
        },
        task_runner=None,
    )

    engine._hydrate_aggregated_evidence_rows(aggregated_results)
    packs = build_coverage_evidence_packs(
        coverage_trace={
            "items": [
                {
                    "coverage_id": "COV_001",
                    "description": "Explain A2A protocol evidence.",
                    "status": "covered",
                    "evidence_ids": [f"E{evidence_id}"],
                }
            ]
        },
        evidence_rows=aggregated_results["evidence_rows"],
    )

    top_evidence = packs[0].to_dict()["top_evidence"]
    assert top_evidence
    assert top_evidence[0]["evidence_id"] == f"E{evidence_id}"
    assert top_evidence[0]["chunk_id"] == "DOC_A2A_C0000"


def test_coverage_pack_refreshes_claim_support_after_verifier(tmp_path):
    run_id = "run-coverage-claim-support"
    store = EvidenceStore(str(tmp_path / "evidence.db"))
    store.write_claims(
        [
            ClaimRecord(
                claim_id="C1",
                run_id=run_id,
                claim_text="A2A uses agent cards for discovery.",
                claim_type="factual",
                risk_level="medium",
                requires_citation=True,
                created_at="2026-01-01T00:00:00Z",
            )
        ]
    )
    store.write_claim_supports(
        [
            ClaimSupportRecord(
                claim_id="C1",
                chunk_id="DOC_A2A_C0000",
                run_id=run_id,
                support_label="supported",
                support_score=0.91,
                rationale="Chunk states the agent-card mechanism.",
                verifier_model="test",
                verified_at="2026-01-01T00:00:01Z",
                binding_method="citation_marker",
            )
        ]
    )
    pack = [
        {
            "coverage_id": "COV_001",
            "coverage_description": "Explain A2A discovery.",
            "coverage_status": "covered",
            "top_evidence": [
                {
                    "evidence_id": "E1",
                    "title": "A2A",
                    "source_url": "https://example.com/a2a",
                    "evidence_quality": "high",
                    "chunk_id": "DOC_A2A_C0000",
                    "citation_safe": True,
                    "support_status": "unverified",
                    "supported_claims": [],
                },
                {
                    "evidence_id": "E2",
                    "title": "Unbound A2A",
                    "source_url": "https://example.com/a2a-2",
                    "evidence_quality": "high",
                    "chunk_id": "DOC_A2A_C0001",
                    "citation_safe": True,
                    "support_status": "unverified",
                    "supported_claims": [],
                }
            ],
            "evidence_coverage": {"has_claim_support": False},
        }
    ]

    refreshed = _refresh_coverage_evidence_pack_claim_support(
        coverage_evidence_pack=pack,
        store=store,
        run_id=run_id,
    )

    evidence = refreshed[0]["top_evidence"][0]
    assert len(refreshed[0]["top_evidence"]) == 1
    assert refreshed[0]["claim_alignment_status"] == "claim_supported"
    assert evidence["support_status"] == "supported"
    assert evidence["supported_claims"] == ["A2A uses agent cards for discovery."]
    assert evidence["claim_support"][0]["binding_method"] == "citation_marker"
    assert refreshed[0]["evidence_coverage"]["has_claim_support"] is True
    assert refreshed[0]["evidence_coverage"]["supported_claims"] == [
        "A2A uses agent cards for discovery."
    ]

    trace = _build_coverage_claim_alignment_trace(refreshed)
    assert trace["coverage_count"] == 1
    assert trace["claim_supported_coverage_count"] == 1
    assert trace["coverage_claim_gap_count"] == 0
    assert trace["items"][0]["alignment_status"] == "claim_supported"


def test_coverage_pack_backfills_explicit_coverage_claim_support_chunk(tmp_path):
    run_id = "run-coverage-claim-support-backfill"
    store = EvidenceStore(str(tmp_path / "evidence.db"))
    store.write_document(
        DocumentRecord(
            document_id="DOC_A2A",
            canonical_url="https://example.com/a2a",
            original_url="https://example.com/a2a",
            title="A2A protocol evidence",
            domain="example.com",
            source_family="official_doc",
            fetched_at="2026-01-01T00:00:00Z",
            content_hash="hash-a2a",
            parser_version="test",
            credibility_score=0.9,
            citation_safe=True,
            source_quality_tier="high",
        )
    )
    store.write_chunks(
        [
            EvidenceChunkRecord(
                chunk_id="DOC_A2A_C0002",
                document_id="DOC_A2A",
                text="A2A uses agent cards for discovery and describes task handoff.",
                section_title="Discovery",
                page_num=3,
                token_count=12,
                chunk_hash="chunk-hash-a2a",
                created_at="2026-01-01T00:00:00Z",
                metadata={"citation_safe": True},
            )
        ]
    )
    store.write_claims(
        [
            ClaimRecord(
                claim_id="C1",
                run_id=run_id,
                claim_text="A2A uses agent cards for discovery.",
                claim_type="factual",
                risk_level="medium",
                requires_citation=True,
                created_at="2026-01-01T00:00:00Z",
            )
        ]
    )
    store.write_claim_supports(
        [
            ClaimSupportRecord(
                claim_id="C1",
                chunk_id="DOC_A2A_C0002",
                run_id=run_id,
                support_label="supported",
                support_score=0.93,
                rationale="Chunk states the discovery mechanism.",
                verifier_model="test",
                verified_at="2026-01-01T00:00:01Z",
                binding_method="active_search",
                metadata={
                    "coverage_ids": ["COV_001"],
                    "coverage_match_source": "verifier",
                    "coverage_match_confidence": "high",
                },
            )
        ]
    )
    pack = [
        {
            "coverage_id": "COV_001",
            "coverage_description": "Explain A2A discovery.",
            "coverage_status": "covered",
            "top_evidence": [
                {
                    "evidence_id": "E1",
                    "title": "Unbound A2A",
                    "source_url": "https://example.com/a2a-1",
                    "evidence_quality": "high",
                    "chunk_id": "DOC_A2A_C0001",
                    "citation_safe": True,
                    "support_status": "unverified",
                    "supported_claims": [],
                }
            ],
            "source_diversity": {"web": 1},
            "evidence_coverage": {"has_claim_support": False},
            "writer_instruction": "Use evidence when supported.",
        }
    ]

    refreshed = _refresh_coverage_evidence_pack_claim_support(
        coverage_evidence_pack=pack,
        store=store,
        run_id=run_id,
    )

    top_evidence = refreshed[0]["top_evidence"]
    assert len(top_evidence) == 1
    assert top_evidence[0]["chunk_id"] == "DOC_A2A_C0002"
    assert top_evidence[0]["source_family"] == "official_doc"
    assert top_evidence[0]["citation_anchor"]["page"] == 3
    assert top_evidence[0]["supported_claims"] == [
        "A2A uses agent cards for discovery."
    ]
    assert top_evidence[0]["citation_resolution"] == "verifier_claim_support"
    assert refreshed[0]["excluded_unverified_evidence"][0]["chunk_id"] == (
        "DOC_A2A_C0001"
    )
    assert refreshed[0]["evidence_coverage"]["has_claim_support"] is True


def test_coverage_claim_alignment_trace_flags_covered_dimension_without_claim():
    trace = _build_coverage_claim_alignment_trace(
        [
            {
                "coverage_id": "COV_MISSING",
                "coverage_description": "Architecture details.",
                "coverage_status": "covered",
                "top_evidence": [
                    {
                        "evidence_id": "E1",
                        "chunk_id": "DOC_ARCH_C0000",
                        "support_status": "unverified",
                        "supported_claims": [],
                    }
                ],
            }
        ]
    )

    assert trace["coverage_claim_gap_count"] == 1
    assert trace["coverage_claim_gaps"][0]["coverage_id"] == "COV_MISSING"
    assert trace["coverage_claim_gaps"][0]["alignment_status"] == "missing_final_claim"
