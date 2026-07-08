"""Audit artifact read model tests."""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime

from open_deep_research_app.db.app_db import get_connection
from open_deep_research_app.db.migrations import run_migrations
from open_deep_research_app.ui_read_models.application.report_view_service import (
    ReportViewService,
)
from open_deep_research_app.ui_read_models.application.research_run_view_service import (
    ResearchRunViewService,
)
from open_deep_research_app.ui_read_models.application.verification_view_service import (
    VerificationViewService,
)


def _now() -> str:
    return datetime.now(UTC).isoformat()


def test_run_and_report_views_expose_audit_artifacts(tmp_path):
    db_path = tmp_path / "app.db"
    trace_dir = tmp_path / "trace"
    artifact_dir = tmp_path / "artifacts"
    evidence_db = tmp_path / "evidence.db"
    trace_dir.mkdir()
    artifact_dir.mkdir()
    run_id = "run-1"
    attempt_id = "attempt-1"
    report_id = "report-1"
    now = _now()

    (trace_dir / "canonical_effective_config.json").write_text(
        json.dumps(
            {
                "depth": "verified_full",
                "review_mode": "auto",
                "source_scope": "web_for_gaps",
                "red_blue_mode": "full",
                "rag_profile": "dag_fulltext_claim_bound_verified",
            }
        ),
        encoding="utf-8",
    )
    (trace_dir / "retrieval_trace.json").write_text(
        json.dumps({"calls": [{"task_id": "T1"}]}),
        encoding="utf-8",
    )
    (trace_dir / "retrieval_broker_trace.json").write_text(
        json.dumps({"routes": [{"task_id": "T1"}], "broker_traces": [{}]}),
        encoding="utf-8",
    )
    (trace_dir / "source_routing_trace.json").write_text(
        json.dumps(
            {
                "routes": [
                    {
                        "task_id": "T1",
                        "query": "A2A protocol",
                        "coverage_ids": ["COV_001"],
                        "source_mode": "web_for_gaps",
                        "workspace_allowed": True,
                        "external_allowed": True,
                        "external_invoked": True,
                        "external_strategy": (
                            "only_when_workspace_results_below_threshold"
                        ),
                        "workspace_result_count": 0,
                        "final_result_count": 2,
                        "preferred_source_families": ["web"],
                        "source_policy": {
                            "policy_name": "web_research",
                            "retrieval_mode": "web_for_gaps",
                            "allowed_source_families": ["web", "official_doc"],
                            "excluded_source_families": ["low_quality_web"],
                            "min_source_constraint_score": 0.45,
                        },
                        "latency_ms": 1234.0,
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    (trace_dir / "budget_trace.json").write_text(
        json.dumps(
            {
                "schema_version": "budget_trace_v1",
                "budget_policy": {
                    "max_dag_tasks": 8,
                    "max_dag_concurrency": 3,
                    "max_dynamic_revisions": 2,
                    "max_total_dynamic_tasks": 10,
                    "max_total_tasks": 18,
                    "red_blue_max_claims": 50,
                    "max_total_active_search": 12,
                    "max_iterative_retrieval_rounds": 2,
                },
            }
        ),
        encoding="utf-8",
    )
    (trace_dir / "writer_argument_input.json").write_text(
        json.dumps({"argument_slots": [{"slot_id": "A1"}]}),
        encoding="utf-8",
    )
    (trace_dir / "claim_evidence_outline.json").write_text(
        json.dumps(
            {
                "items": [
                    {
                        "claim_id": "CO1",
                        "claim_text": "A2A and MCP serve different interoperability layers.",
                        "action": "keep",
                        "evidence_ids": ["E1", "E2"],
                        "chunk_ids": [],
                        "coverage_ids": ["COV_001"],
                        "risk_level": "medium",
                        "confidence": "medium",
                    }
                ],
                "summary": {"item_count": 1},
            }
        ),
        encoding="utf-8",
    )
    (trace_dir / "active_search_trace.json").write_text(
        json.dumps(
            {
                "calls": [
                    {
                        "claim_id": "CO1",
                        "query": "A2A verified source",
                        "provider": "serper",
                        "results": [
                            {
                                "url": "https://example.com/active",
                                "title": "Active source",
                                "decision": "accepted",
                                "fetch_status": "chunked",
                            }
                        ],
                        "fetch_failures": [
                            {
                                "url": "https://example.com/blocked.pdf",
                                "title": "Blocked PDF",
                                "error": "HTTP 403",
                                "fetch_status": "403",
                            }
                        ],
                        "policy_blocked": [
                            {
                                "url": "https://low.example.com/a2a",
                                "title": "Low quality source",
                                "reason": "low_quality_web",
                            }
                        ],
                    }
                ],
                "records": [
                    {
                        "claim_id": "CO2",
                        "query": "A2A verifier active search",
                        "search_provider": "tavily",
                        "retrieval_status": "success",
                        "new_evidence_ids": ["E7"],
                        "source_stage": "claim_level_gap_repair",
                        "candidate_sources": [
                            {
                                "url": "https://example.com/record-active",
                                "title": "Record active source",
                                "provider": "tavily",
                                "decision": "accepted",
                                "fetch_status": "chunked",
                                "run_source_id": "E7",
                                "claim_id": "CO2",
                                "source_stage": "claim_level_gap_repair",
                            },
                            {
                                "url": "https://example.com/record-rejected",
                                "title": "Record rejected source",
                                "provider": "tavily",
                                "decision": "rejected",
                                "decision_reason": "not_selected_for_write_back",
                                "fetch_status": "not_fetched",
                                "claim_id": "CO2",
                            },
                        ],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    (artifact_dir / "artifact_manifest.json").write_text(
        json.dumps(
            {
                "schema_version": "artifact_manifest_v1",
                "artifacts": [{"name": "final_report.md"}],
                "trace_artifacts": [{"name": "retrieval_trace.json"}],
            }
        ),
        encoding="utf-8",
    )
    (trace_dir / "red_blue_audit.json").write_text(
        json.dumps(
            {
                "status": "success",
                "red_blue_mode": "full",
                "summary": {
                    "total_claims": 16,
                    "unsupported_claims": 1,
                    "unsupported_claim_rate": 0.0625,
                    "binding_method_counts": {
                        "citation_marker": 6,
                        "candidate_dense_rerank": 10,
                    },
                    "latency_seconds": 62.661,
                },
                "claim_binding_summary": {
                    "bound": 16,
                    "no_support": 0,
                    "retrieval_error": 0,
                    "marker_invalid": 0,
                    "citation_marker": 6,
                },
            }
        ),
        encoding="utf-8",
    )
    (trace_dir / "citation_render_trace.json").write_text(
        json.dumps(
            {
                "citation_marker_count": 4,
                "valid_citation_marker_count": 2,
                "invalid_citation_marker_count": 2,
                "citation_validity_rate": 0.5,
                "references": [
                    {
                        "citation_key": "EVID-1",
                        "marker": "[1]",
                        "chunk_ids": ["chunk-1"],
                        "document_ids": ["doc-1"],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    (trace_dir / "provider_error_trace.json").write_text(
        json.dumps([{"provider": "tavily", "error_type": "timeout"}]),
        encoding="utf-8",
    )
    (trace_dir / "fallback_trace.json").write_text(
        json.dumps([{"from_provider": "tavily", "to_provider": "exa"}]),
        encoding="utf-8",
    )
    with sqlite3.connect(evidence_db) as evidence_conn:
        evidence_conn.execute(
            """
            CREATE TABLE evidence (
                id INTEGER PRIMARY KEY,
                task_id TEXT,
                query TEXT,
                source_url TEXT,
                title TEXT,
                chunk_text TEXT,
                summary TEXT,
                search_provider TEXT,
                retrieval_status TEXT,
                evidence_quality TEXT,
                evidence_quality_reason TEXT,
                is_external_source INTEGER DEFAULT 1,
                selected_stage TEXT,
                selected_for_writer INTEGER DEFAULT 0,
                relevance_score REAL,
                mmr_score REAL,
                embedding_path TEXT,
                score REAL,
                used_count INTEGER DEFAULT 0,
                created_at TEXT,
                metadata TEXT
            )
            """
        )
        evidence_conn.executemany(
            """
            INSERT INTO evidence (
                task_id, query, source_url, title, chunk_text, search_provider,
                is_external_source, selected_for_writer, used_count, score,
                created_at, metadata
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    "T1",
                    "A2A protocol",
                    "https://example.com/a2a",
                    "A2A protocol source",
                    "A2A allows agents to coordinate.",
                    "serper",
                    1,
                    1,
                    1,
                    0.8,
                    now,
                    json.dumps({
                        "coverage_ids": ["COV_001"],
                        "origin": "external_search",
                        "source_family": "web",
                        "citation_safe": True,
                    }),
                ),
                (
                    "T2",
                    "A2A protocol",
                    "https://example.com/a2a",
                    "A2A protocol source",
                    "A2A can complement MCP.",
                    "serper",
                    1,
                    0,
                    0,
                    0.6,
                    now,
                    json.dumps({
                        "coverage_ids": ["COV_002"],
                        "origin": "external_search",
                        "source_family": "web",
                    }),
                ),
            ],
        )
        evidence_conn.execute(
            """
            CREATE TABLE documents (
                document_id TEXT PRIMARY KEY,
                canonical_url TEXT,
                original_url TEXT,
                title TEXT,
                domain TEXT,
                source_family TEXT,
                publisher TEXT,
                published_at TEXT,
                fetched_at TEXT NOT NULL,
                content_type TEXT,
                content_hash TEXT NOT NULL,
                parser_version TEXT NOT NULL,
                raw_path TEXT,
                clean_text_path TEXT,
                credibility_score REAL DEFAULT 0.0,
                freshness_score REAL DEFAULT 0.0,
                source_constraint_score REAL DEFAULT 0.0,
                citation_safe INTEGER DEFAULT 0,
                metadata_json TEXT
            )
            """
        )
        evidence_conn.execute(
            """
            CREATE TABLE evidence_chunks (
                chunk_id TEXT PRIMARY KEY,
                document_id TEXT NOT NULL,
                text TEXT NOT NULL,
                section_title TEXT,
                page_num INTEGER,
                char_start INTEGER,
                char_end INTEGER,
                token_count INTEGER NOT NULL,
                chunk_hash TEXT NOT NULL,
                created_at TEXT NOT NULL,
                metadata_json TEXT
            )
            """
        )
        evidence_conn.execute(
            """
            CREATE TABLE claims (
                claim_id TEXT PRIMARY KEY,
                run_id TEXT NOT NULL,
                claim_text TEXT NOT NULL,
                risk_level TEXT,
                required_evidence_count INTEGER DEFAULT 1,
                created_at TEXT NOT NULL,
                metadata_json TEXT
            )
            """
        )
        evidence_conn.execute(
            """
            CREATE TABLE claim_support (
                claim_id TEXT NOT NULL,
                chunk_id TEXT NOT NULL,
                run_id TEXT NOT NULL,
                support_label TEXT NOT NULL,
                support_score REAL DEFAULT 0.0,
                rationale TEXT,
                verifier_model TEXT,
                verified_at TEXT NOT NULL,
                binding_method TEXT,
                repair_round INTEGER,
                pre_repair_label TEXT,
                post_repair_label TEXT,
                metadata_json TEXT,
                PRIMARY KEY (claim_id, chunk_id)
            )
            """
        )
        evidence_conn.execute(
            """
            CREATE TABLE chunk_embeddings (
                chunk_id TEXT NOT NULL,
                embedding_provider TEXT NOT NULL,
                embedding_model TEXT NOT NULL,
                embedding_dimension INTEGER NOT NULL,
                vector_json TEXT NOT NULL,
                created_at TEXT NOT NULL,
                PRIMARY KEY (chunk_id, embedding_provider, embedding_model)
            )
            """
        )
        evidence_conn.execute(
            """
            CREATE TABLE retrieval_events (
                event_id TEXT PRIMARY KEY,
                run_id TEXT NOT NULL,
                task_id TEXT,
                query TEXT NOT NULL,
                provider TEXT NOT NULL,
                timestamp TEXT NOT NULL
            )
            """
        )
        evidence_conn.execute(
            """
            INSERT INTO documents (
                document_id, canonical_url, original_url, title, domain,
                source_family, fetched_at, content_hash, parser_version,
                citation_safe, source_constraint_score, metadata_json
            ) VALUES (
                'doc-1', 'https://example.com/a2a', 'https://example.com/a2a',
                'A2A protocol source', 'example.com', 'web', ?, 'hash',
                'test-parser', 1, 0.9, ?
            )
            """,
            (
                now,
                json.dumps({"origin": "external_web", "provider": "serper"}),
            ),
        )
        evidence_conn.execute(
            """
            INSERT INTO evidence_chunks (
                chunk_id, document_id, text, token_count, chunk_hash, created_at
            ) VALUES (
                'chunk-1', 'doc-1', 'A2A allows agents to coordinate.', 8,
                'chunk-hash', ?
            )
            """,
            (now,),
        )
        evidence_conn.execute(
            """
            INSERT INTO claims (
                claim_id, run_id, claim_text, risk_level,
                required_evidence_count, created_at, metadata_json
            ) VALUES (
                'CO1', ?, 'A2A and MCP serve different interoperability layers.',
                'medium', 1, ?, ?
            )
            """,
            (run_id, now, json.dumps({"coverage_ids": ["COV_001"]})),
        )
        evidence_conn.execute(
            """
            INSERT INTO claim_support (
                claim_id, chunk_id, run_id, support_label, support_score,
                rationale, verifier_model, verified_at, binding_method,
                metadata_json
            ) VALUES (
                'CO1', 'chunk-1', ?, 'supports', 0.92,
                'Chunk directly supports the claim.', 'test-verifier',
                ?, 'claim_support_test', '{}'
            )
            """,
            (run_id, now),
        )
        evidence_conn.execute(
            """
            INSERT INTO chunk_embeddings (
                chunk_id, embedding_provider, embedding_model,
                embedding_dimension, vector_json, created_at
            ) VALUES (
                'chunk-1', 'openai_compatible', 'text-embedding-v4',
                1024, '[0.1, 0.2]', ?
            )
            """,
            (now,),
        )
        evidence_conn.execute(
            """
            INSERT INTO retrieval_events (
                event_id, run_id, task_id, query, provider, timestamp
            ) VALUES (
                'event-claim-1', ?, 'claim:CO1', 'A2A MCP comparison',
                'chunk_retriever', ?
            )
            """,
            (run_id, now),
        )

    run_migrations(db_path)
    with get_connection(db_path) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS research_sessions (
                research_session_id TEXT PRIMARY KEY,
                workspace_id TEXT NOT NULL,
                question TEXT NOT NULL,
                research_run_id TEXT,
                report_version_id TEXT
            )
            """
        )
        conn.execute(
            "INSERT INTO workspaces (workspace_id, slug, title, status, created_at, updated_at) "
            "VALUES ('w1', 'w1', 'Workspace', 'active', ?, ?)",
            (now, now),
        )
        conn.execute(
            "INSERT INTO research_plans (research_plan_id, workspace_id, title, status, created_at, updated_at) "
            "VALUES ('rp-1', 'w1', 'Plan', 'active', ?, ?)",
            (now, now),
        )
        conn.execute(
            """
            INSERT INTO research_plan_versions (
                plan_version_id, research_plan_id, workspace_id, version_number,
                status, content_json, content_hash, generation_method,
                created_at, updated_at
            ) VALUES (
                'pv-1', 'rp-1', 'w1', 1, 'confirmed',
                '{"title":"P","research_question":"Q","objective":"O","scope":{},"key_questions":[],"constraints":{},"source_policy":{},"output_requirements":{},"assumptions":[],"clarifications":[]}',
                'pch', 'manual', ?, ?
            )
            """,
            (now, now),
        )
        conn.execute(
            "INSERT INTO coverage_plans (coverage_plan_id, workspace_id, research_plan_id, status, created_at, updated_at) "
            "VALUES ('cp-1', 'w1', 'rp-1', 'active', ?, ?)",
            (now, now),
        )
        conn.execute(
            """
            INSERT INTO coverage_plan_versions (
                coverage_version_id, coverage_plan_id, workspace_id,
                research_plan_id, plan_version_id, version_number, status,
                content_hash, generation_method, created_at, updated_at
            ) VALUES ('cv-1', 'cp-1', 'w1', 'rp-1', 'pv-1', 1, 'confirmed', 'cch', 'manual', ?, ?)
            """,
            (now, now),
        )
        conn.execute(
            """
            INSERT INTO research_input_snapshots (
                snapshot_id, schema_version, compiler_version, workspace_id,
                research_plan_id, plan_version_id, plan_content_hash,
                coverage_plan_id, coverage_version_id, coverage_content_hash,
                settings_version_id, source_scope_json, research_brief_override,
                coverage_plan_override_json, coverage_dependency_order_json,
                compile_diagnostics_json, checksum, created_at
            ) VALUES (
                'snap-1', '1.0', 'test', 'w1', 'rp-1', 'pv-1', 'pch',
                'cp-1', 'cv-1', 'cch', 'sv-1', '{}', 'brief',
                '{}', '[]', '[]', 'checksum', ?
            )
            """,
            (now,),
        )
        conn.execute(
            """
            INSERT INTO research_runs (
                research_run_id, workspace_id, snapshot_id, status,
                current_attempt_id, current_attempt_number, created_at, updated_at
            ) VALUES (?, 'w1', 'snap-1', 'completed', ?, 1, ?, ?)
            """,
            (run_id, attempt_id, now, now),
        )
        conn.execute(
            """
            INSERT INTO research_attempts (
                attempt_id, research_run_id, attempt_number, status,
                evidence_store_path, trace_dir, artifact_dir,
                created_at, started_at, finished_at
            ) VALUES (?, ?, 1, 'completed', ?, ?, ?, ?, ?, ?)
            """,
            (
                attempt_id,
                run_id,
                str(evidence_db),
                str(trace_dir),
                str(artifact_dir),
                now,
                now,
                now,
            ),
        )
        conn.execute(
            """
            INSERT INTO report_versions (
                report_version_id, workspace_id, root_run_id, version_number,
                status, source_set_checksum, created_at, updated_at, completed_at
            ) VALUES (?, 'w1', ?, 1, 'completed', 'checksum', ?, ?, ?)
            """,
            (report_id, run_id, now, now, now),
        )
        conn.execute(
            """
            INSERT INTO report_version_sources (
                report_version_source_id, report_version_id, research_run_id,
                attempt_id, source_role, selection_order, created_at
            ) VALUES ('rvs-1', ?, ?, ?, 'root', 0, ?)
            """,
            (report_id, run_id, attempt_id, now),
        )
        conn.execute(
            """
            INSERT INTO report_version_artifacts (
                artifact_id, report_version_id, artifact_type,
                schema_version, content_json, created_at
            ) VALUES (
                'rva-citations', ?, 'citation_map', '1.0',
                '{"citation_count":2,"parent_citation_count":2,"child_citation_count":0,"citations":[{"marker":"[1]"},{"marker":"[2]"}]}',
                ?
            )
            """,
            (report_id, now),
        )

    run_view = ResearchRunViewService(db_path).build_detail("w1", run_id)
    assert run_view.audit["canonical_effective_config"].status == "present"
    assert run_view.audit["canonical_effective_config"].raw_url == (
        f"/api/workspaces/w1/ui/research-runs/{run_id}"
        "/audit-artifacts/canonical_effective_config"
    )
    assert run_view.audit["canonical_effective_config"].summary["depth"] == (
        "verified_full"
    )
    assert run_view.audit["retrieval_trace"].summary["call_count"] == 1
    assert run_view.audit["retrieval_broker_trace"].summary[
        "broker_trace_count"
    ] == 1
    assert run_view.audit["budget_trace"].summary["max_total_tasks"] == 18
    assert run_view.audit["budget_trace"].summary["max_dag_tasks"] == 8
    assert run_view.audit["budget_trace"].summary["max_total_active_search"] == 12
    assert (
        run_view.audit["budget_trace"].summary["max_iterative_retrieval_rounds"]
        == 2
    )
    assert run_view.audit["writer_argument_input"].summary[
        "argument_slot_count"
    ] == 1
    assert run_view.audit["claim_evidence_outline"].summary["item_count"] == 1
    assert len(run_view.claim_evidence_items) == 1
    assert run_view.claim_evidence_items[0].claim_id == "CO1"
    assert run_view.claim_evidence_items[0].source_count == 1
    assert run_view.claim_evidence_items[0].supporting_source_count == 1
    assert run_view.claim_evidence_items[0].chunk_ids == ["chunk-1"]
    assert run_view.claim_evidence_items[0].sources[0].title == "A2A protocol source"
    assert run_view.claim_evidence_items[0].sources[0].chunk_ids == ["chunk-1"]
    assert run_view.claim_evidence_items[0].sources[0].support_label == "supports"
    assert run_view.claim_evidence_items[0].sources[0].binding_method == (
        "claim_support_test"
    )
    assert run_view.claim_evidence_items[0].sources[0].verified is True
    assert run_view.claim_evidence_items[0].metadata["primary_binding_method"] == (
        "claim_support_test"
    )
    assert run_view.verification_summary.status == "success"
    assert run_view.verification_summary.red_blue_mode == "full"
    assert run_view.verification_summary.total_claims == 16
    assert run_view.verification_summary.bound_claims == 16
    assert run_view.verification_summary.claim_support_count == 1
    assert run_view.verification_summary.claim_retrieval_event_count == 1
    assert run_view.verification_summary.binding_method_counts == {
        "citation_marker": 6,
        "candidate_dense_rerank": 10,
    }
    assert run_view.verification_summary.embedding_provider_counts == {
        "openai_compatible:text-embedding-v4": 1,
    }
    assert run_view.verification_summary.mock_embedding_count == 0
    assert run_view.verification_summary.max_chunk_chars == len(
        "A2A allows agents to coordinate."
    )
    assert run_view.audit["artifact_manifest"].summary["artifact_count"] == 1
    assert run_view.audit["citation_render_trace"].status == "present"
    assert (
        run_view.audit["citation_render_trace"].summary[
            "invalid_citation_marker_count"
        ]
        == 2
    )
    assert run_view.audit["provider_error_trace"].summary["item_count"] == 1
    assert run_view.audit["fallback_trace"].summary["item_count"] == 1
    assert run_view.evidence_summary.total == 2
    assert run_view.evidence_summary.external == 2
    assert run_view.evidence_summary.providers == {"serper": 2}
    assert run_view.source_summary.total == 1
    assert run_view.source_summary.external == 1
    assert run_view.source_summary.cited == 1
    assert run_view.source_items[0].title == "A2A protocol source"
    assert run_view.source_items[0].source_origin == "external_web"
    assert run_view.source_items[0].evidence_count == 2
    assert run_view.source_items[0].citation_count == 1
    assert run_view.source_items[0].task_ids == ["T1", "T2"]
    assert run_view.source_items[0].coverage_ids == ["COV_001", "COV_002"]
    assert run_view.source_items[0].verified is True
    assert run_view.source_items[0].verified_claim_ids == ["CO1"]
    assert run_view.source_items[0].verified_chunk_ids == ["chunk-1"]
    assert run_view.source_items[0].trust_score == 0.92
    assert run_view.citation_evidence_items[0].citation_key == "EVID-1"
    assert run_view.citation_evidence_items[0].chunk_ids == ["chunk-1"]
    assert run_view.citation_evidence_items[0].sources[0].title == "A2A protocol source"
    assert run_view.discovery_summary.total == 8
    assert run_view.discovery_summary.accepted == 4
    assert run_view.discovery_summary.fetch_failed == 2
    assert run_view.discovery_summary.external == 8
    assert any(
        item.discovery_stage == "active_search"
        and item.claim_id == "CO1"
        and item.decision == "policy_blocked"
        for item in run_view.discovery_items
    )
    assert any(
        item.url == "https://example.com/blocked.pdf"
        and item.decision == "fetch_failed"
        and item.fetch_status == "403"
        for item in run_view.discovery_items
    )
    assert any(
        item.discovery_stage == "active_search"
        and item.claim_id == "CO2"
        and item.url == "https://example.com/record-active"
        and item.decision == "accepted"
        and item.run_source_id == "E7"
        for item in run_view.discovery_items
    )
    assert any(
        item.discovery_stage == "active_search"
        and item.claim_id == "CO2"
        and item.url == "https://example.com/record-rejected"
        and item.decision == "rejected"
        and item.fetch_status == "not_fetched"
        for item in run_view.discovery_items
    )
    accepted_item = next(
        item
        for item in run_view.discovery_items
        if item.decision == "accepted" and item.discovery_stage == "dag_research"
    )
    failed_item = next(
        item
        for item in run_view.discovery_items
        if item.decision == "fetch_failed"
        and item.discovery_stage == "provider_diagnostic"
    )
    assert accepted_item.provider == "serper"
    assert accepted_item.source_origin == "external_web"
    assert accepted_item.source_family_hint == "web"
    assert accepted_item.coverage_ids == ["COV_001"]
    assert failed_item.provider == "tavily"
    assert failed_item.title == "Provider error: tavily"
    assert failed_item.fetch_status == "provider_error"
    assert len(run_view.source_route_items) == 1
    assert run_view.source_route_items[0].external_invoked is True
    assert run_view.source_route_items[0].workspace_result_count == 0
    assert run_view.source_route_items[0].final_result_count == 2
    assert run_view.source_route_items[0].external_strategy == (
        "only_when_workspace_results_below_threshold"
    )
    assert run_view.source_route_items[0].allowed_source_families == [
        "web",
        "official_doc",
    ]
    assert run_view.source_route_items[0].excluded_source_families == [
        "low_quality_web"
    ]
    with get_connection(db_path) as conn:
        persisted_sources = conn.execute(
            """
            SELECT run_source_id, title, citation_count, task_ids_json
            FROM research_run_sources
            WHERE research_run_id = ?
            """,
            (run_id,),
        ).fetchall()
        persisted_candidates = conn.execute(
            """
            SELECT candidate_source_id, decision, run_source_id, fetch_status,
                   discovery_stage, claim_id
            FROM research_candidate_sources
            WHERE research_run_id = ?
            ORDER BY candidate_source_id
            """,
            (run_id,),
        ).fetchall()
    assert len(persisted_sources) == 1
    assert persisted_sources[0]["title"] == "A2A protocol source"
    assert persisted_sources[0]["citation_count"] == 1
    assert json.loads(persisted_sources[0]["task_ids_json"]) == ["T1", "T2"]
    assert len(persisted_candidates) == 8
    assert {row["decision"] for row in persisted_candidates} == {
        "accepted",
        "fetch_failed",
        "policy_blocked",
        "rejected",
    }
    assert any(row["fetch_status"] == "provider_error" for row in persisted_candidates)
    assert {
        row["run_source_id"]
        for row in persisted_candidates
        if row["decision"] == "accepted" and row["discovery_stage"] == "dag_research"
    } == {run_view.source_items[0].run_source_id}

    report_view = ReportViewService(db_path).build_full_view("w1", report_id)
    assert report_view.header_summary.depth == "verified_full"
    assert report_view.audit["canonical_effective_config"].raw_url == (
        f"/api/workspaces/w1/ui/report-versions/{report_id}"
        "/audit-artifacts/canonical_effective_config"
    )
    assert report_view.header_summary.review_mode == "auto"
    assert report_view.header_summary.source_scope == "web_for_gaps"
    assert report_view.header_summary.red_blue_mode == "full"
    assert report_view.header_summary.max_dag_tasks == 8
    assert report_view.header_summary.citation_count == 2
    assert report_view.header_summary.warning_count == 3
    assert report_view.header_summary.warning_labels == [
        "2 invalid citation",
        "1 provider error",
        "1 fallback",
    ]
    assert "verified_full" in report_view.header_summary.label
    assert report_view.audit["red_blue_audit"].status == "present"
    assert report_view.audit["red_blue_audit"].summary["status"] == "success"
    assert report_view.audit["budget_trace"].summary["budget_count"] == 8
    assert report_view.audit["writer_argument_input"].status == "present"
    assert report_view.audit["active_search_trace"].status == "present"

    with get_connection(db_path) as conn:
        conn.execute(
            """
            INSERT INTO verification_runs (
                verification_run_id, workspace_id, report_version_id, status,
                verifier_mode, verifier_version, source_contract_version,
                input_checksum, created_at, updated_at, completed_at
            ) VALUES (
                'verify-1', 'w1', ?, 'completed', 'full', 'core-red-blue-v1',
                'source-contract-v1', 'checksum', ?, ?, ?
            )
            """,
            (report_id, now, now, now),
        )

    verification_view = VerificationViewService(db_path).build_detail(
        "w1",
        "verify-1",
    )
    assert verification_view.audit["canonical_effective_config"].status == "present"
    assert verification_view.audit["canonical_effective_config"].raw_url == (
        "/api/workspaces/w1/ui/verifications/verify-1"
        "/audit-artifacts/canonical_effective_config"
    )
    assert verification_view.audit["retrieval_trace"].summary["call_count"] == 1
    assert verification_view.audit["retrieval_broker_trace"].summary[
        "route_count"
    ] == 1
    assert verification_view.audit["claim_evidence_outline"].status == "present"
    assert verification_view.audit["red_blue_audit"].summary["status"] == "success"
