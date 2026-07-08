from __future__ import annotations

import json
import sqlite3
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import fitz
import pytest
from fastapi.testclient import TestClient

from open_deep_research.evidence.document_models import (
    ChunkScoreRecord,
    ClaimRecord,
    ClaimSupportRecord,
    DocumentRecord,
    EvidenceChunkRecord,
)
from open_deep_research.evidence.evidence_store import EvidenceStore
from open_deep_research_app.core import config as app_config
from open_deep_research_app.db.app_db import get_connection
from open_deep_research_app.main import create_app


def _create_client(tmp_path: Path) -> TestClient:
    app_config._settings = None
    app = create_app()
    return TestClient(app)


def _workspace_request() -> dict:
    return {"title": "Workspace A", "settings": {}}


def _make_pdf_bytes(text: str) -> bytes:
    document = fitz.open()
    page = document.new_page()
    page.insert_text((72, 72), text)
    pdf_bytes = document.tobytes()
    document.close()
    return pdf_bytes


class _LocalHttpServer:
    def __init__(self, directory: Path) -> None:
        self.directory = directory
        self.httpd: ThreadingHTTPServer | None = None
        self.thread: threading.Thread | None = None

    def __enter__(self) -> str:
        handler = partial(SimpleHTTPRequestHandler, directory=str(self.directory))
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self.thread = threading.Thread(
            target=self.httpd.serve_forever, daemon=True
        )
        self.thread.start()
        host, port = self.httpd.server_address
        return f"http://{host}:{port}"

    def __exit__(self, exc_type, exc, tb) -> None:
        assert self.httpd is not None
        self.httpd.shutdown()
        self.httpd.server_close()
        assert self.thread is not None
        self.thread.join(timeout=5)


def test_create_text_source_runs_real_ingestion(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("AGENTX_APP_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("AGENTX_APP_DB_PATH", str(tmp_path / "data" / "app.db"))
    monkeypatch.setenv(
        "AGENTX_WORKSPACE_ROOT", str(tmp_path / "data" / "workspaces")
    )

    with _create_client(tmp_path) as client:
        workspace_id = client.post("/api/workspaces", json=_workspace_request()).json()[
            "workspace_id"
        ]
        response = client.post(
            f"/api/workspaces/{workspace_id}/sources/text",
            json={
                "title": "Text Source",
                "text": "Agentic RAG focuses on planning, retrieval, and verification.",
            },
        )
        assert response.status_code == 200
        body = response.json()
        assert body["source"]["ingestion_status"] == "ready"
        assert body["source"]["chunk_count"] > 0
        assert body["job"]["status"] == "completed"

        evidence_store = EvidenceStore(
            str(tmp_path / "data" / "workspaces" / workspace_id / "evidence.db")
        )
        documents = evidence_store.list_documents()
        assert len(documents) == 1
        assert documents[0].metadata["workspace_id"] == workspace_id
        chunks = evidence_store.get_chunks_by_document(documents[0].document_id)
        assert len(chunks) > 0
        assert {chunk.metadata.get("chunk_level") for chunk in chunks} == {"parent", "child"}
        assert chunks[0].metadata["workspace_source_id"] == body["source"]["workspace_source_id"]

        library = client.get(f"/api/workspaces/{workspace_id}/ui/sources").json()
        assert library["totals"]["health_status"] == "healthy"
        assert library["totals"]["total_chunks"] == body["source"]["chunk_count"]
        assert library["recent_events"]
        assert library["sources"][0]["last_ingestion_job_id"] == body["job"]["ingestion_job_id"]

        detail = client.get(
            f"/api/workspaces/{workspace_id}/ui/sources/{body['source']['workspace_source_id']}"
        ).json()
        assert detail["ingestion_events"]
        assert detail["ingestion_events"][-1]["status"] == "completed"
        assert detail["ingestion_events"][-1]["severity"] == "info"
        assert detail["ingestion_events"][-1]["message"] == (
            f"Ingestion completed with {body['source']['chunk_count']} chunks"
        )
        assert detail["chunk_preview"]
        assert "Agentic RAG" in detail["chunk_preview"][0]["text_preview"]
        assert detail["evidence_preview"]
        assert detail["evidence_preview"][0]["chunk_id"] == detail["chunk_preview"][0]["chunk_id"]
        assert detail["evidence_preview"][0]["source_title"] == "Text Source"
        assert "Agentic RAG" in detail["evidence_preview"][0]["text_preview"]


def test_create_pdf_source_runs_real_pdf_ingestion(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("AGENTX_APP_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("AGENTX_APP_DB_PATH", str(tmp_path / "data" / "app.db"))
    monkeypatch.setenv(
        "AGENTX_WORKSPACE_ROOT", str(tmp_path / "data" / "workspaces")
    )

    with _create_client(tmp_path) as client:
        workspace_id = client.post("/api/workspaces", json=_workspace_request()).json()[
            "workspace_id"
        ]
        response = client.post(
            f"/api/workspaces/{workspace_id}/sources/pdf",
            files={
                "file": (
                    "paper.pdf",
                    _make_pdf_bytes("Reranking improves retrieval precision in Agentic RAG."),
                    "application/pdf",
                )
            },
            data={"title": "Paper PDF"},
        )
        assert response.status_code == 200
        body = response.json()
        assert body["source"]["ingestion_status"] == "ready"
        assert body["source"]["chunk_count"] > 0
        evidence_store = EvidenceStore(
            str(tmp_path / "data" / "workspaces" / workspace_id / "evidence.db")
        )
        assert len(evidence_store.list_documents()) == 1
        geometry_response = client.get(
            f"/api/workspaces/{workspace_id}/ui/sources/"
            f"{body['source']['workspace_source_id']}/documents/"
            f"{body['source']['document_id']}/pages/1"
        )
        assert geometry_response.status_code == 200, geometry_response.text
        geometry = geometry_response.json()
        assert geometry["page_num"] == 1
        assert geometry["page_width"] > 0
        assert geometry["page_height"] > 0
        page_response = client.get(
            f"/api/workspaces/{workspace_id}/ui/sources/"
            f"{body['source']['workspace_source_id']}/documents/"
            f"{body['source']['document_id']}/pages/1/image"
        )
        assert page_response.status_code == 200, page_response.text
        assert page_response.headers["content-type"].startswith("image/png")
        assert page_response.content.startswith(b"\x89PNG")


@pytest.mark.parametrize(
    ("fixture_path", "content_type", "expected_kind"),
    [
        (
            "data/agentx_ingestion_eval/fixtures/docx/agentx_docx_heading_table.docx",
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            "docx",
        ),
        (
            "data/agentx_ingestion_eval/fixtures/html/agentx_html_nav_footer_table.html",
            "text/html",
            "html",
        ),
        (
            "data/agentx_ingestion_eval/fixtures/spreadsheets/agentx_metrics.xlsx",
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            "xlsx",
        ),
        (
            "data/agentx_ingestion_eval/fixtures/spreadsheets/agentx_metrics.csv",
            "text/csv",
            "csv",
        ),
    ],
)
def test_create_file_source_runs_real_structured_file_ingestion(
    tmp_path: Path,
    monkeypatch,
    fixture_path: str,
    content_type: str,
    expected_kind: str,
):
    monkeypatch.setenv("AGENTX_APP_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("AGENTX_APP_DB_PATH", str(tmp_path / "data" / "app.db"))
    monkeypatch.setenv(
        "AGENTX_WORKSPACE_ROOT", str(tmp_path / "data" / "workspaces")
    )

    path = Path(fixture_path)
    assert path.exists()

    with _create_client(tmp_path) as client:
        workspace_id = client.post("/api/workspaces", json=_workspace_request()).json()[
            "workspace_id"
        ]
        response = client.post(
            f"/api/workspaces/{workspace_id}/sources/file",
            files={
                "file": (
                    path.name,
                    path.read_bytes(),
                    content_type,
                )
            },
            data={"title": f"Fixture {expected_kind}"},
        )
        assert response.status_code == 200
        body = response.json()
        assert body["source"]["source_type"] == "file"
        assert body["source"]["source_locator"]["file_kind"] == expected_kind
        assert body["source"]["ingestion_status"] == "ready"
        assert body["source"]["chunk_count"] > 0
        assert body["job"]["status"] == "completed"

        evidence_store = EvidenceStore(
            str(tmp_path / "data" / "workspaces" / workspace_id / "evidence.db")
        )
        documents = evidence_store.list_documents()
        assert len(documents) == 1
        assert documents[0].metadata["source_type"] == "file"
        chunks = evidence_store.get_chunks_by_document(documents[0].document_id)
        assert chunks
        assert chunks[0].metadata["source_locator"]["file_kind"] == expected_kind


@pytest.mark.parametrize(
    ("fixture_path", "content_type", "expected_kind"),
    [
        (
            "data/agentx_ingestion_eval/fixtures/docx/agentx_docx_heading_table.docx",
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            "docx",
        ),
        (
            "data/agentx_ingestion_eval/fixtures/html/agentx_html_nav_footer_table.html",
            "text/html",
            "html",
        ),
        (
            "data/agentx_ingestion_eval/fixtures/spreadsheets/agentx_metrics.xlsx",
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            "xlsx",
        ),
        (
            "data/agentx_ingestion_eval/fixtures/spreadsheets/agentx_metrics.csv",
            "text/csv",
            "csv",
        ),
    ],
)
def test_source_chunk_inspector_reads_real_structured_file_chunks(
    tmp_path: Path,
    monkeypatch,
    fixture_path: str,
    content_type: str,
    expected_kind: str,
):
    monkeypatch.setenv("AGENTX_APP_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("AGENTX_APP_DB_PATH", str(tmp_path / "data" / "app.db"))
    monkeypatch.setenv(
        "AGENTX_WORKSPACE_ROOT", str(tmp_path / "data" / "workspaces")
    )

    path = Path(fixture_path)
    assert path.exists()

    with _create_client(tmp_path) as client:
        workspace_id = client.post("/api/workspaces", json=_workspace_request()).json()[
            "workspace_id"
        ]
        upload = client.post(
            f"/api/workspaces/{workspace_id}/sources/file",
            files={"file": (path.name, path.read_bytes(), content_type)},
            data={"title": f"Chunk fixture {expected_kind}"},
        )
        assert upload.status_code == 200, upload.text
        source = upload.json()["source"]

        list_response = client.get(
            f"/api/workspaces/{workspace_id}/ui/sources/"
            f"{source['workspace_source_id']}/chunks"
        )
        assert list_response.status_code == 200, list_response.text
        body = list_response.json()
        assert body["workspace_id"] == workspace_id
        assert body["workspace_source_id"] == source["workspace_source_id"]
        assert body["document"]["document_id"] == source["document_id"]
        assert body["document"]["file_kind"] == expected_kind
        assert body["summary"]["total_chunks"] == source["chunk_count"]
        assert body["summary"]["total_chunks"] == len(body["chunks"])
        assert body["summary"]["total_tokens"] > 0
        assert body["chunks"][0]["chunk_id"]
        assert body["chunks"][0]["text_preview"]
        assert isinstance(body["chunks"][0]["quality_flags"], list)

        first_chunk_id = body["chunks"][0]["chunk_id"]
        detail_response = client.get(
            f"/api/workspaces/{workspace_id}/ui/sources/"
            f"{source['workspace_source_id']}/chunks/{first_chunk_id}"
        )
        assert detail_response.status_code == 200, detail_response.text
        detail = detail_response.json()
        assert detail["chunk"]["chunk_id"] == first_chunk_id
        assert detail["document"]["file_kind"] == expected_kind
        assert detail["text"]
        assert detail["neighbors"]["next_chunk_id"] or len(body["chunks"]) == 1


def test_run_chunk_inspector_exposes_task_and_claim_usage(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("AGENTX_APP_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("AGENTX_APP_DB_PATH", str(tmp_path / "data" / "app.db"))
    monkeypatch.setenv(
        "AGENTX_WORKSPACE_ROOT", str(tmp_path / "data" / "workspaces")
    )

    now = "2026-07-07T00:00:00+00:00"
    run_id = "run-chunk-inspector"
    attempt_id = "attempt-chunk-inspector"
    evidence_db = tmp_path / "run-evidence.db"
    run_pdf_path = tmp_path / "run-evidence.pdf"
    run_pdf_path.write_bytes(_make_pdf_bytes("Run evidence PDF page for overlay."))
    store = EvidenceStore(str(evidence_db))
    store.write_document(
        DocumentRecord(
            document_id="doc-run-1",
            title="Run Evidence Document",
            source_family="web",
            fetched_at=now,
            content_hash="doc-hash",
            parser_version="test-parser",
            raw_path=str(run_pdf_path),
            content_type="application/pdf",
            citation_safe=True,
            metadata={"source_type": "web"},
        )
    )
    store.write_chunks(
        [
            EvidenceChunkRecord(
                chunk_id="chunk-run-1",
                document_id="doc-run-1",
                text="AgentX run evidence chunk supports claim-level verification.",
                section_title="Verification",
                page_num=2,
                token_count=9,
                chunk_hash="chunk-hash-1",
                created_at=now,
                metadata={"section_path": ["Verification"]},
            )
        ]
    )
    store.write_chunk_scores(
        [
            ChunkScoreRecord(
                score_id="score-1",
                run_id=run_id,
                chunk_id="chunk-run-1",
                task_id="T1",
                final_score=0.87,
                final_rank=1,
                selected_for_writer=True,
                ranking_profile="hybrid_rrf",
            )
        ]
    )
    store.write_claims(
        [
            ClaimRecord(
                claim_id="CLAIM_1",
                run_id=run_id,
                claim_text="AgentX uses run evidence chunks.",
                created_at=now,
            )
        ]
    )
    store.write_claim_supports(
        [
            ClaimSupportRecord(
                claim_id="CLAIM_1",
                chunk_id="chunk-run-1",
                run_id=run_id,
                support_label="supported",
                support_score=0.91,
                rationale="The chunk states the relationship directly.",
                verifier_model="test-verifier",
                verified_at=now,
                binding_method="claim_support",
            )
        ]
    )

    with _create_client(tmp_path) as client:
        workspace = client.post("/api/workspaces", json=_workspace_request()).json()
        workspace_id = workspace["workspace_id"]
        settings = client.get(f"/api/workspaces/{workspace_id}/settings").json()
        with get_connection() as conn:
            conn.execute(
                """
                INSERT INTO research_plans (
                    research_plan_id, workspace_id, title, status, created_at, updated_at
                ) VALUES ('rp-chunk', ?, 'Chunk Plan', 'active', ?, ?)
                """,
                (workspace_id, now, now),
            )
            conn.execute(
                """
                INSERT INTO research_plan_versions (
                    plan_version_id, research_plan_id, workspace_id,
                    version_number, status, content_json, content_hash,
                    generation_method, created_at, updated_at
                ) VALUES (
                    'pv-chunk', 'rp-chunk', ?, 1, 'confirmed',
                    '{"title":"P","research_question":"Q","objective":"O","scope":{},"key_questions":[],"constraints":{},"source_policy":{},"output_requirements":{},"assumptions":[],"clarifications":[]}',
                    'pch-chunk', 'manual', ?, ?
                )
                """,
                (workspace_id, now, now),
            )
            conn.execute(
                """
                INSERT INTO coverage_plans (
                    coverage_plan_id, workspace_id, research_plan_id,
                    status, created_at, updated_at
                ) VALUES ('cp-chunk', ?, 'rp-chunk', 'active', ?, ?)
                """,
                (workspace_id, now, now),
            )
            conn.execute(
                """
                INSERT INTO coverage_plan_versions (
                    coverage_version_id, coverage_plan_id, workspace_id,
                    research_plan_id, plan_version_id, version_number,
                    status, content_hash, generation_method, created_at, updated_at
                ) VALUES (
                    'cv-chunk', 'cp-chunk', ?, 'rp-chunk', 'pv-chunk', 1,
                    'confirmed', 'cch-chunk', 'manual', ?, ?
                )
                """,
                (workspace_id, now, now),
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
                    'snap-chunk', '1.0', 'test', ?, 'rp-chunk', 'pv-chunk', 'pch-chunk',
                    'cp-chunk', 'cv-chunk', 'cch-chunk', ?, '{}', 'brief',
                    '{}', '[]', '[]', 'chunk-checksum', ?
                )
                """,
                (workspace_id, settings["active_settings_version_id"], now),
            )
            conn.execute(
                """
                INSERT INTO research_runs (
                    research_run_id, workspace_id, snapshot_id, status,
                    current_attempt_id, current_attempt_number, created_at, updated_at
                ) VALUES (?, ?, 'snap-chunk', 'completed', ?, 1, ?, ?)
                """,
                (run_id, workspace_id, attempt_id, now, now),
            )
            conn.execute(
                """
                INSERT INTO research_attempts (
                    attempt_id, research_run_id, attempt_number, status,
                    evidence_store_path, created_at, started_at, finished_at
                ) VALUES (?, ?, 1, 'completed', ?, ?, ?, ?)
                """,
                (attempt_id, run_id, str(evidence_db), now, now, now),
            )
            conn.execute(
                """
                INSERT INTO report_versions (
                    report_version_id, workspace_id, root_run_id, version_number,
                    status, source_set_checksum, created_at, updated_at
                ) VALUES ('rv-chunk', ?, ?, 1, 'completed', 'source-set-chunk', ?, ?)
                """,
                (workspace_id, run_id, now, now),
            )
            conn.execute(
                """
                INSERT INTO report_citation_graph_items (
                    citation_graph_item_id, workspace_id, report_version_id,
                    root_run_id, citation_key, marker, report_anchor,
                    claim_ids_json, chunk_ids_json, document_ids_json,
                    run_source_ids_json, source_refs_json, citation_safe,
                    verified, resolution_status, resolution_source,
                    metadata_json, created_at, updated_at
                ) VALUES (
                    'citation-graph-chunk', ?, 'rv-chunk', ?, 'CITE-1', '[1]', NULL,
                    '["CLAIM_1"]', '["chunk-run-1"]', '["doc-run-1"]',
                    '[]', '[]', 1, 1, 'resolved', 'test', '{}', ?, ?
                )
                """,
                (workspace_id, run_id, now, now),
            )

        list_response = client.get(
            f"/api/workspaces/{workspace_id}/ui/research-runs/{run_id}/chunks"
        )
        assert list_response.status_code == 200, list_response.text
        body = list_response.json()
        assert body["run_id"] == run_id
        assert body["attempt_id"] == attempt_id
        assert body["summary"]["total_chunks"] == 1
        assert body["document_count"] == 1
        item = body["chunks"][0]
        assert item["chunk_id"] == "chunk-run-1"
        assert item["task_ids"] == ["T1"]
        assert item["claim_ids"] == ["CLAIM_1"]
        assert item["citation_keys"] == ["CITE-1"]
        assert item["support_labels"] == ["supported"]
        assert item["retrieval_routes"] == ["hybrid_rrf"]
        assert item["selected_for_writer"] is True
        assert item["verified"] is True
        assert item["final_score"] == 0.87

        detail_response = client.get(
            f"/api/workspaces/{workspace_id}/ui/research-runs/{run_id}/chunks/chunk-run-1"
        )
        assert detail_response.status_code == 200, detail_response.text
        detail = detail_response.json()
        assert detail["chunk"]["task_ids"] == ["T1"]
        assert detail["chunk"]["citation_keys"] == ["CITE-1"]
        assert detail["metadata"]["run_usage"]["claim_ids"] == ["CLAIM_1"]
        geometry_response = client.get(
            f"/api/workspaces/{workspace_id}/ui/research-runs/{run_id}/documents/"
            "doc-run-1/pages/1"
        )
        assert geometry_response.status_code == 200, geometry_response.text
        geometry = geometry_response.json()
        assert geometry["page_num"] == 1
        assert geometry["page_width"] > 0
        assert geometry["page_height"] > 0
        page_response = client.get(
            f"/api/workspaces/{workspace_id}/ui/research-runs/{run_id}/documents/"
            "doc-run-1/pages/1/image"
        )
        assert page_response.status_code == 200, page_response.text
        assert page_response.headers["content-type"].startswith("image/png")
        assert page_response.content.startswith(b"\x89PNG")

        graph_response = client.get(
            f"/api/workspaces/{workspace_id}/ui/research-runs/{run_id}/chunk-graph",
            params={"focus": "chunk", "id": "chunk-run-1"},
        )
        assert graph_response.status_code == 200, graph_response.text
        graph = graph_response.json()
        relations = {edge["relation"] for edge in graph["edges"]}
        assert "document_has_chunk" in relations
        assert "task_used_chunk" in relations
        assert "claim_supported_by_chunk" in relations
        assert "citation_points_to_chunk" in relations

        claim_graph_response = client.get(
            f"/api/workspaces/{workspace_id}/ui/research-runs/{run_id}/chunk-graph",
            params={"focus": "claim", "id": "CLAIM_1"},
        )
        assert claim_graph_response.status_code == 200, claim_graph_response.text
        assert claim_graph_response.json()["relation_counts"][
            "claim_supported_by_chunk"
        ] == 1

        citation_graph_response = client.get(
            f"/api/workspaces/{workspace_id}/ui/research-runs/{run_id}/chunk-graph",
            params={"focus": "citation", "id": "CITE-1"},
        )
        assert citation_graph_response.status_code == 200, citation_graph_response.text
        assert citation_graph_response.json()["relation_counts"][
            "citation_points_to_chunk"
        ] == 1


def test_create_url_source_runs_real_fetch_ingestion(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("AGENTX_APP_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("AGENTX_APP_DB_PATH", str(tmp_path / "data" / "app.db"))
    monkeypatch.setenv(
        "AGENTX_WORKSPACE_ROOT", str(tmp_path / "data" / "workspaces")
    )
    site_dir = tmp_path / "site"
    site_dir.mkdir()
    (site_dir / "index.html").write_text(
        """
        <html><body><h1>AgentX Workspace</h1>
        <p>Workspace ingestion should fetch this page and create evidence chunks.</p>
        </body></html>
        """,
        encoding="utf-8",
    )

    with _LocalHttpServer(site_dir) as base_url:
        with _create_client(tmp_path) as client:
            workspace_id = client.post("/api/workspaces", json=_workspace_request()).json()[
                "workspace_id"
            ]
            response = client.post(
                f"/api/workspaces/{workspace_id}/sources/url",
                json={"url": f"{base_url}/index.html", "title": "Local Page"},
            )
            assert response.status_code == 200
            body = response.json()
            assert body["source"]["ingestion_status"] == "ready"
            assert body["source"]["current_asset_id"] is not None
            jobs = client.get(f"/api/workspaces/{workspace_id}/ingestion-jobs").json()[
                "items"
            ]
            assert len(jobs) == 1
            events = client.get(
                f"/api/workspaces/{workspace_id}/ingestion-jobs/{jobs[0]['ingestion_job_id']}/events"
            ).json()["items"]
            assert any(event["event_type"] == "job_completed" for event in events)


def test_promote_run_source_to_workspace_source(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("AGENTX_APP_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("AGENTX_APP_DB_PATH", str(tmp_path / "data" / "app.db"))
    monkeypatch.setenv(
        "AGENTX_WORKSPACE_ROOT", str(tmp_path / "data" / "workspaces")
    )
    site_dir = tmp_path / "site"
    site_dir.mkdir()
    (site_dir / "index.html").write_text(
        """
        <html><body><h1>Promoted AgentX Source</h1>
        <p>Run evidence sources can be saved into the workspace library.</p>
        </body></html>
        """,
        encoding="utf-8",
    )
    (site_dir / "second.html").write_text(
        """
        <html><body><h1>Second Promoted AgentX Source</h1>
        <p>Batch promotion can save cited run sources into the workspace library.</p>
        </body></html>
        """,
        encoding="utf-8",
    )

    with _LocalHttpServer(site_dir) as base_url:
        with _create_client(tmp_path) as client:
            workspace = client.post("/api/workspaces", json=_workspace_request()).json()
            workspace_id = workspace["workspace_id"]
            settings = client.get(f"/api/workspaces/{workspace_id}/settings").json()
            run_id = "run-promote-1"
            attempt_id = "attempt-promote-1"
            evidence_db = tmp_path / "run-evidence.db"
            source_url = f"{base_url}/index.html"
            second_source_url = f"{base_url}/second.html"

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
                        search_provider TEXT,
                        is_external_source INTEGER DEFAULT 1,
                        selected_for_writer INTEGER DEFAULT 0,
                        used_count INTEGER DEFAULT 0,
                        score REAL,
                        created_at TEXT,
                        metadata TEXT
                    )
                    """
                )
                evidence_conn.execute(
                    """
                    INSERT INTO evidence (
                        task_id, query, source_url, title, chunk_text,
                        search_provider, is_external_source, selected_for_writer,
                        used_count, score, created_at, metadata
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        "T1",
                        "promotion source",
                        source_url,
                        "Promoted AgentX Source",
                        "Run evidence sources can be saved.",
                        "serper",
                        1,
                        1,
                        1,
                        0.8,
                        "2026-07-01T00:00:00+00:00",
                        json.dumps({
                            "coverage_ids": ["COV_001"],
                            "origin": "external_search",
                            "source_family": "web",
                        }),
                    ),
                )
                evidence_conn.execute(
                    """
                    INSERT INTO evidence (
                        task_id, query, source_url, title, chunk_text,
                        search_provider, is_external_source, selected_for_writer,
                        used_count, score, created_at, metadata
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        "T2",
                        "batch promotion source",
                        second_source_url,
                        "Second Promoted AgentX Source",
                        "Batch promotion can save cited run sources.",
                        "serper",
                        1,
                        1,
                        1,
                        0.7,
                        "2026-07-01T00:00:00+00:00",
                        json.dumps({
                            "coverage_ids": ["COV_002"],
                            "origin": "external_search",
                            "source_family": "official_doc",
                        }),
                    ),
                )

            with get_connection() as conn:
                conn.execute(
                    """
                    INSERT INTO research_plans (
                        research_plan_id, workspace_id, title, status, created_at, updated_at
                    ) VALUES ('rp-1', ?, 'Promotion Plan', 'active', ?, ?)
                    """,
                    (
                        workspace_id,
                        "2026-07-01T00:00:00+00:00",
                        "2026-07-01T00:00:00+00:00",
                    ),
                )
                conn.execute(
                    """
                    INSERT INTO research_plan_versions (
                        plan_version_id, research_plan_id, workspace_id,
                        version_number, status, content_json, content_hash,
                        generation_method, created_at, updated_at
                    ) VALUES (
                        'pv-1', 'rp-1', ?, 1, 'confirmed',
                        '{"title":"P","research_question":"Q","objective":"O","scope":{},"key_questions":[],"constraints":{},"source_policy":{},"output_requirements":{},"assumptions":[],"clarifications":[]}',
                        'pch', 'manual', ?, ?
                    )
                    """,
                    (
                        workspace_id,
                        "2026-07-01T00:00:00+00:00",
                        "2026-07-01T00:00:00+00:00",
                    ),
                )
                conn.execute(
                    """
                    INSERT INTO coverage_plans (
                        coverage_plan_id, workspace_id, research_plan_id,
                        status, created_at, updated_at
                    ) VALUES ('cp-1', ?, 'rp-1', 'active', ?, ?)
                    """,
                    (
                        workspace_id,
                        "2026-07-01T00:00:00+00:00",
                        "2026-07-01T00:00:00+00:00",
                    ),
                )
                conn.execute(
                    """
                    INSERT INTO coverage_plan_versions (
                        coverage_version_id, coverage_plan_id, workspace_id,
                        research_plan_id, plan_version_id, version_number,
                        status, content_hash, generation_method, created_at, updated_at
                    ) VALUES (
                        'cv-1', 'cp-1', ?, 'rp-1', 'pv-1', 1,
                        'confirmed', 'cch', 'manual', ?, ?
                    )
                    """,
                    (
                        workspace_id,
                        "2026-07-01T00:00:00+00:00",
                        "2026-07-01T00:00:00+00:00",
                    ),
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
                        'snap-promote-1', '1.0', 'test', ?, 'rp-1', 'pv-1', 'pch',
                        'cp-1', 'cv-1', 'cch', ?, '{}', 'brief',
                        '{}', '[]', '[]', 'promote-checksum', '2026-07-01T00:00:00+00:00'
                    )
                    """,
                    (workspace_id, settings["active_settings_version_id"]),
                )
                conn.execute(
                    """
                    INSERT INTO research_runs (
                        research_run_id, workspace_id, snapshot_id, status,
                        current_attempt_id, current_attempt_number, created_at, updated_at
                    ) VALUES (?, ?, 'snap-promote-1', 'completed', ?, 1, ?, ?)
                    """,
                    (
                        run_id,
                        workspace_id,
                        attempt_id,
                        "2026-07-01T00:00:00+00:00",
                        "2026-07-01T00:00:00+00:00",
                    ),
                )
                conn.execute(
                    """
                    INSERT INTO research_attempts (
                        attempt_id, research_run_id, attempt_number, status,
                        evidence_store_path, created_at, started_at, finished_at
                    ) VALUES (?, ?, 1, 'completed', ?, ?, ?, ?)
                    """,
                    (
                        attempt_id,
                        run_id,
                        str(evidence_db),
                        "2026-07-01T00:00:00+00:00",
                        "2026-07-01T00:00:00+00:00",
                        "2026-07-01T00:00:00+00:00",
                    ),
                )

            detail = client.get(
                f"/api/workspaces/{workspace_id}/ui/research-runs/{run_id}"
            ).json()
            first_source = next(
                item
                for item in detail["source_items"]
                if item["title"] == "Promoted AgentX Source"
            )
            second_source = next(
                item
                for item in detail["source_items"]
                if item["title"] == "Second Promoted AgentX Source"
            )
            run_source_id = first_source["run_source_id"]
            response = client.post(
                f"/api/workspaces/{workspace_id}/research-runs/{run_id}/sources/promotions",
                json={"run_source_id": run_source_id, "reason": "acceptance test"},
            )
            assert response.status_code == 200, response.text
            body = response.json()
            assert body["status"] == "promoted"
            assert body["source"]["source_locator"]["url"] == source_url
            assert body["source"]["source_locator"]["promotion_metadata"][
                "promoted_from_run_source_id"
            ] == run_source_id
            assert body["job"]["status"] == "completed"
            workspace_source_id = body["source"]["workspace_source_id"]

            with get_connection() as conn:
                promotion_row = conn.execute(
                    """
                    SELECT * FROM workspace_source_promotions
                    WHERE workspace_id = ? AND research_run_id = ? AND run_source_id = ?
                    """,
                    (workspace_id, run_id, run_source_id),
                ).fetchone()
                assert promotion_row is not None
                assert promotion_row["workspace_source_id"] == workspace_source_id
                assert promotion_row["promotion_mode"] == "selected"
                assert promotion_row["promotion_status"] == "promoted"
                assert promotion_row["citation_count"] == 1
                lifecycle_row = conn.execute(
                    """
                    SELECT event_type, event_status, run_source_id, payload_json
                    FROM source_lifecycle_events
                    WHERE workspace_id = ? AND research_run_id = ? AND run_source_id = ?
                    ORDER BY created_at DESC
                    LIMIT 1
                    """,
                    (workspace_id, run_id, run_source_id),
                ).fetchone()
                assert lifecycle_row is not None
                assert lifecycle_row["event_type"] == "promoted_to_workspace"
                assert lifecycle_row["event_status"] == "promoted"
                assert json.loads(lifecycle_row["payload_json"])["sync_source"] == "live_execution"
                locator_without_embedded_lineage = json.dumps(
                    {"url": source_url},
                    ensure_ascii=False,
                )
                conn.execute(
                    """
                    UPDATE workspace_sources
                    SET source_locator_json = ?
                    WHERE workspace_source_id = ?
                    """,
                    (locator_without_embedded_lineage, workspace_source_id),
                )

            source_detail = client.get(
                f"/api/workspaces/{workspace_id}/ui/sources/{workspace_source_id}"
            ).json()
            promotion_metadata = source_detail["source"]["metadata"][
                "source_locator"
            ]["promotion_metadata"]
            assert promotion_metadata["promoted_from_run_id"] == run_id
            assert promotion_metadata["promoted_from_run_source_id"] == run_source_id
            assert promotion_metadata["promotion_mode"] == "selected"
            assert promotion_metadata["promotion_status"] == "promoted"
            assert promotion_metadata["workspace_source_promotion_id"]

            duplicate = client.post(
                f"/api/workspaces/{workspace_id}/research-runs/{run_id}/sources/promotions",
                json={"run_source_id": run_source_id, "reason": "duplicate"},
            )
            assert duplicate.status_code == 200, duplicate.text
            assert duplicate.json()["status"] == "already_promoted"
            rebuild_lifecycle = client.post(
                f"/api/workspaces/{workspace_id}/research-runs/{run_id}/source-lifecycle/rebuild"
            )
            assert rebuild_lifecycle.status_code == 200, rebuild_lifecycle.text
            duplicate_detail = client.get(
                f"/api/workspaces/{workspace_id}/ui/research-runs/{run_id}"
            ).json()
            assert any(
                item["event_type"] == "promoted_to_workspace"
                and item["event_status"] == "already_promoted"
                and item["sync_source"] == "live_execution"
                for item in duplicate_detail["source_lifecycle_timeline"]
            )

            run_id_2 = "run-promote-2"
            attempt_id_2 = "attempt-promote-2"
            evidence_db_2 = tmp_path / "run-evidence-2.db"
            with sqlite3.connect(evidence_db_2) as evidence_conn:
                evidence_conn.execute(
                    """
                    CREATE TABLE evidence (
                        id INTEGER PRIMARY KEY,
                        task_id TEXT,
                        query TEXT,
                        source_url TEXT,
                        title TEXT,
                        chunk_text TEXT,
                        search_provider TEXT,
                        is_external_source INTEGER DEFAULT 1,
                        selected_for_writer INTEGER DEFAULT 0,
                        used_count INTEGER DEFAULT 0,
                        score REAL,
                        created_at TEXT,
                        metadata TEXT
                    )
                    """
                )
                evidence_conn.execute(
                    """
                    INSERT INTO evidence (
                        task_id, query, source_url, title, chunk_text,
                        search_provider, is_external_source, selected_for_writer,
                        used_count, score, created_at, metadata
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        "T3",
                        "verified promotion source",
                        source_url,
                        "Promoted AgentX Source",
                        "The same URL was verified in a later run.",
                        "tavily",
                        1,
                        1,
                        2,
                        0.92,
                        "2026-07-02T00:00:00+00:00",
                        json.dumps({
                            "coverage_ids": ["COV_004"],
                            "origin": "external_search",
                            "source_family": "web",
                        }),
                    ),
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
                    INSERT INTO documents (
                        document_id, canonical_url, original_url, title, domain,
                        source_family, fetched_at, content_hash, parser_version,
                        citation_safe, metadata_json
                    ) VALUES (
                        'doc-verified', ?, ?, 'Promoted AgentX Source',
                        '127.0.0.1', 'web', ?, 'hash-verified',
                        'test-parser', 1, '{}'
                    )
                    """,
                    (
                        source_url,
                        source_url,
                        "2026-07-02T00:00:00+00:00",
                    ),
                )
                evidence_conn.execute(
                    """
                    INSERT INTO evidence_chunks (
                        chunk_id, document_id, text, token_count,
                        chunk_hash, created_at
                    ) VALUES (
                        'chunk-verified-1', 'doc-verified',
                        'The same URL was verified in a later run.',
                        9, 'chunk-hash-verified', ?
                    )
                    """,
                    ("2026-07-02T00:00:00+00:00",),
                )
                evidence_conn.execute(
                    """
                    INSERT INTO claims (
                        claim_id, run_id, claim_text, risk_level,
                        required_evidence_count, created_at, metadata_json
                    ) VALUES (
                        'CLAIM_1', ?, 'The source was verified.',
                        'medium', 1, ?, '{}'
                    )
                    """,
                    (run_id_2, "2026-07-02T00:00:00+00:00"),
                )
                evidence_conn.execute(
                    """
                    INSERT INTO claim_support (
                        claim_id, chunk_id, run_id, support_label,
                        support_score, rationale, verifier_model,
                        verified_at, binding_method, metadata_json
                    ) VALUES (
                        'CLAIM_1', 'chunk-verified-1', ?, 'supports',
                        0.92, 'Verified by claim support fixture.',
                        'test-verifier', ?, 'claim_support', '{}'
                    )
                    """,
                    (run_id_2, "2026-07-02T00:00:00+00:00"),
                )

            with get_connection() as conn:
                conn.execute(
                    """
                    INSERT INTO research_runs (
                        research_run_id, workspace_id, snapshot_id, status,
                        current_attempt_id, current_attempt_number, created_at, updated_at
                    ) VALUES (?, ?, 'snap-promote-1', 'completed', ?, 1, ?, ?)
                    """,
                    (
                        run_id_2,
                        workspace_id,
                        attempt_id_2,
                        "2026-07-02T00:00:00+00:00",
                        "2026-07-02T00:00:00+00:00",
                    ),
                )
                conn.execute(
                    """
                    INSERT INTO research_attempts (
                        attempt_id, research_run_id, attempt_number, status,
                        evidence_store_path, created_at, started_at, finished_at
                    ) VALUES (?, ?, 1, 'completed', ?, ?, ?, ?)
                    """,
                    (
                        attempt_id_2,
                        run_id_2,
                        str(evidence_db_2),
                        "2026-07-02T00:00:00+00:00",
                        "2026-07-02T00:00:00+00:00",
                        "2026-07-02T00:00:00+00:00",
                    ),
                )

            detail_2 = client.get(
                f"/api/workspaces/{workspace_id}/ui/research-runs/{run_id_2}"
            ).json()
            verified_source = next(
                item
                for item in detail_2["source_items"]
                if item["title"] == "Promoted AgentX Source"
            )
            assert verified_source["verified"] is True
            assert verified_source["trust_score"] == 0.92

            verified_duplicate = client.post(
                f"/api/workspaces/{workspace_id}/research-runs/{run_id_2}/sources/promotions",
                json={
                    "run_source_id": verified_source["run_source_id"],
                    "reason": "verified reuse",
                },
            )
            assert verified_duplicate.status_code == 200, verified_duplicate.text
            assert verified_duplicate.json()["status"] == "already_promoted"
            assert verified_duplicate.json()["promotion_metadata"]["verified"] is True
            assert verified_duplicate.json()["promotion_metadata"]["trust_score"] == 0.92

            batch = client.post(
                f"/api/workspaces/{workspace_id}/research-runs/{run_id}/sources/promotions/batch",
                json={"mode": "cited", "reason": "batch acceptance test"},
            )
            assert batch.status_code == 200, batch.text
            batch_body = batch.json()
            assert batch_body["mode"] == "cited"
            assert batch_body["requested_count"] == 2
            assert batch_body["promoted_count"] == 1
            assert batch_body["already_promoted_count"] == 1
            assert batch_body["skipped_count"] == 0
            assert {
                result["run_source_id"] for result in batch_body["results"]
            } == {run_source_id, second_source["run_source_id"]}
            with get_connection() as conn:
                rows = conn.execute(
                    """
                    SELECT run_source_id, promotion_mode, promotion_status
                    FROM workspace_source_promotions
                    WHERE workspace_id = ? AND research_run_id = ?
                    """,
                    (workspace_id, run_id),
                ).fetchall()
                assert {row["run_source_id"] for row in rows} == {
                    run_source_id,
                    second_source["run_source_id"],
                }
                assert {row["promotion_mode"] for row in rows} == {"cited"}

            selected = client.post(
                f"/api/workspaces/{workspace_id}/research-runs/{run_id}/sources/promotions/batch",
                json={
                    "mode": "selected",
                    "run_source_ids": [second_source["run_source_id"], "missing-source"],
                    "reason": "selected acceptance test",
                },
            )
            assert selected.status_code == 200, selected.text
            selected_body = selected.json()
            assert selected_body["requested_count"] == 2
            assert selected_body["already_promoted_count"] == 1
            assert selected_body["skipped_count"] == 1
            assert selected_body["skipped"][0]["run_source_id"] == "missing-source"

            refreshed = client.get(
                f"/api/workspaces/{workspace_id}/ui/research-runs/{run_id}"
            ).json()
            assert all(
                item["promotion_status"] == "promoted"
                for item in refreshed["source_items"]
            )

            lifecycle_detail = client.get(
                f"/api/workspaces/{workspace_id}/ui/sources/{workspace_source_id}"
            ).json()
            lifecycle = lifecycle_detail["lifecycle_summary"]
            assert lifecycle["promotion_count"] == 2
            assert lifecycle["historical_run_count"] == 2
            assert lifecycle["reused_run_count"] == 2
            assert lifecycle["verified_promotion_count"] == 1
            assert lifecycle["trust_score"] == 0.92
            assert source_url.rstrip("/") in lifecycle["url_dedupe_keys"]
            historical_runs = lifecycle_detail["historical_runs"]
            assert {row["research_run_id"] for row in historical_runs} == {
                run_id,
                run_id_2,
            }
            verified_history = next(
                row for row in historical_runs if row["research_run_id"] == run_id_2
            )
            assert verified_history["relationship"] == "promoted_and_reused"
            assert verified_history["verified"] is True
            assert verified_history["trust_score"] == 0.92


def test_reingest_creates_new_job_and_source_soft_delete(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("AGENTX_APP_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("AGENTX_APP_DB_PATH", str(tmp_path / "data" / "app.db"))
    monkeypatch.setenv(
        "AGENTX_WORKSPACE_ROOT", str(tmp_path / "data" / "workspaces")
    )

    with _create_client(tmp_path) as client:
        workspace_id = client.post("/api/workspaces", json=_workspace_request()).json()[
            "workspace_id"
        ]
        create = client.post(
            f"/api/workspaces/{workspace_id}/sources/text",
            json={"title": "Text Source", "text": "first version"},
        ).json()
        source_id = create["source"]["workspace_source_id"]
        first_job_id = create["job"]["ingestion_job_id"]

        reingest = client.post(
            f"/api/workspaces/{workspace_id}/sources/{source_id}/reingest"
        )
        assert reingest.status_code == 200
        second_job_id = reingest.json()["job"]["ingestion_job_id"]
        assert second_job_id != first_job_id

        delete_response = client.delete(
            f"/api/workspaces/{workspace_id}/sources/{source_id}"
        )
        assert delete_response.status_code == 200
        assert delete_response.json()["business_status"] == "deleted"


def test_failed_reingest_keeps_previous_ready_source_state(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("AGENTX_APP_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("AGENTX_APP_DB_PATH", str(tmp_path / "data" / "app.db"))
    monkeypatch.setenv(
        "AGENTX_WORKSPACE_ROOT", str(tmp_path / "data" / "workspaces")
    )

    with _create_client(tmp_path) as client:
        workspace_id = client.post("/api/workspaces", json=_workspace_request()).json()[
            "workspace_id"
        ]
        created = client.post(
            f"/api/workspaces/{workspace_id}/sources/text",
            json={"title": "Text Source", "text": "stable content"},
        ).json()
        source_id = created["source"]["workspace_source_id"]
        chunk_count = created["source"]["chunk_count"]
        asset_id = created["source"]["current_asset_id"]
        assert asset_id

        asset_path = tmp_path / "data" / "source-assets" / asset_id / "original"
        asset_path.unlink()

        reingest = client.post(
            f"/api/workspaces/{workspace_id}/sources/{source_id}/reingest"
        )
        assert reingest.status_code == 200
        body = reingest.json()
        assert body["job"]["status"] == "failed"
        assert body["source"]["ingestion_status"] == "ready"
        assert body["source"]["chunk_count"] == chunk_count
        assert body["source"]["current_asset_id"] == asset_id
        assert body["source"]["error_code"] == "INGESTION_FAILED"
        assert "Required source asset is unavailable." == body["source"]["error_message"]
        assert str(tmp_path) not in body["source"]["error_message"]

        detail = client.get(
            f"/api/workspaces/{workspace_id}/ui/sources/{source_id}"
        ).json()
        latest_job = detail["ingestion_jobs"][0]
        assert latest_job["status"] == "failed"
        assert latest_job["error_code"] == "INGESTION_FAILED"
        assert latest_job["error_message"] == "Required source asset is unavailable."
        assert detail["ingestion_events"][-1]["status"] == "failed"
        assert detail["ingestion_events"][-1]["severity"] == "error"
        assert detail["ingestion_events"][-1]["message"] == (
            "Ingestion failed: Required source asset is unavailable."
        )


def test_reingest_creates_separate_job_history_and_events(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("AGENTX_APP_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("AGENTX_APP_DB_PATH", str(tmp_path / "data" / "app.db"))
    monkeypatch.setenv(
        "AGENTX_WORKSPACE_ROOT", str(tmp_path / "data" / "workspaces")
    )

    with _create_client(tmp_path) as client:
        workspace_id = client.post("/api/workspaces", json=_workspace_request()).json()[
            "workspace_id"
        ]
        created = client.post(
            f"/api/workspaces/{workspace_id}/sources/text",
            json={"title": "Text Source", "text": "history content"},
        ).json()
        source_id = created["source"]["workspace_source_id"]
        first_job_id = created["job"]["ingestion_job_id"]
        first_events = client.get(
            f"/api/workspaces/{workspace_id}/ingestion-jobs/{first_job_id}/events"
        ).json()["items"]
        assert first_events

        reingest = client.post(
            f"/api/workspaces/{workspace_id}/sources/{source_id}/reingest"
        ).json()
        second_job_id = reingest["job"]["ingestion_job_id"]
        assert second_job_id != first_job_id

        jobs = client.get(f"/api/workspaces/{workspace_id}/ingestion-jobs").json()["items"]
        job_ids = [job["ingestion_job_id"] for job in jobs]
        assert first_job_id in job_ids
        assert second_job_id in job_ids

        second_events = client.get(
            f"/api/workspaces/{workspace_id}/ingestion-jobs/{second_job_id}/events"
        ).json()["items"]
        assert second_events


def test_same_text_asset_reused_across_workspaces_with_isolated_sources(
    tmp_path: Path, monkeypatch
):
    monkeypatch.setenv("AGENTX_APP_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("AGENTX_APP_DB_PATH", str(tmp_path / "data" / "app.db"))
    monkeypatch.setenv(
        "AGENTX_WORKSPACE_ROOT", str(tmp_path / "data" / "workspaces")
    )

    with _create_client(tmp_path) as client:
        workspace_a = client.post(
            "/api/workspaces", json=_workspace_request()
        ).json()["workspace_id"]
        workspace_b = client.post(
            "/api/workspaces", json={"title": "Workspace B", "settings": {}}
        ).json()["workspace_id"]

        payload = {"title": "Shared Text", "text": "shared content for reuse"}
        source_a = client.post(
            f"/api/workspaces/{workspace_a}/sources/text",
            json=payload,
        ).json()["source"]
        source_b = client.post(
            f"/api/workspaces/{workspace_b}/sources/text",
            json=payload,
        ).json()["source"]

        assert source_a["current_asset_id"] == source_b["current_asset_id"]
        assert source_a["workspace_id"] != source_b["workspace_id"]

        evidence_a = EvidenceStore(
            str(tmp_path / "data" / "workspaces" / workspace_a / "evidence.db")
        )
        evidence_b = EvidenceStore(
            str(tmp_path / "data" / "workspaces" / workspace_b / "evidence.db")
        )
        assert len(evidence_a.list_documents()) == 1
        assert len(evidence_b.list_documents()) == 1


def test_cross_workspace_job_access_is_blocked(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("AGENTX_APP_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("AGENTX_APP_DB_PATH", str(tmp_path / "data" / "app.db"))
    monkeypatch.setenv(
        "AGENTX_WORKSPACE_ROOT", str(tmp_path / "data" / "workspaces")
    )

    with _create_client(tmp_path) as client:
        workspace_a = client.post(
            "/api/workspaces", json=_workspace_request()
        ).json()["workspace_id"]
        workspace_b = client.post(
            "/api/workspaces", json={"title": "Workspace B", "settings": {}}
        ).json()["workspace_id"]
        created = client.post(
            f"/api/workspaces/{workspace_a}/sources/text",
            json={"title": "Owned", "text": "owned content"},
        ).json()
        job_id = created["job"]["ingestion_job_id"]

        response = client.get(
            f"/api/workspaces/{workspace_b}/ingestion-jobs/{job_id}"
        )
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "CROSS_WORKSPACE_RESOURCE_ACCESS"


def test_cross_workspace_source_access_is_blocked(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("AGENTX_APP_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("AGENTX_APP_DB_PATH", str(tmp_path / "data" / "app.db"))
    monkeypatch.setenv(
        "AGENTX_WORKSPACE_ROOT", str(tmp_path / "data" / "workspaces")
    )

    with _create_client(tmp_path) as client:
        workspace_a = client.post(
            "/api/workspaces", json=_workspace_request()
        ).json()["workspace_id"]
        workspace_b = client.post(
            "/api/workspaces", json={"title": "Workspace B", "settings": {}}
        ).json()["workspace_id"]
        created = client.post(
            f"/api/workspaces/{workspace_a}/sources/text",
            json={"title": "Owned", "text": "owned content"},
        ).json()
        source_id = created["source"]["workspace_source_id"]

        response = client.get(
            f"/api/workspaces/{workspace_b}/sources/{source_id}"
        )
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "SOURCE_NOT_FOUND"


def test_workspace_source_creation_blocked_when_archived(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("AGENTX_APP_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("AGENTX_APP_DB_PATH", str(tmp_path / "data" / "app.db"))
    monkeypatch.setenv(
        "AGENTX_WORKSPACE_ROOT", str(tmp_path / "data" / "workspaces")
    )

    with _create_client(tmp_path) as client:
        workspace_id = client.post("/api/workspaces", json=_workspace_request()).json()[
            "workspace_id"
        ]
        client.post(f"/api/workspaces/{workspace_id}/archive")
        response = client.post(
            f"/api/workspaces/{workspace_id}/sources/text",
            json={"title": "Blocked", "text": "blocked"},
        )
        assert response.status_code == 409
        assert response.json()["error"]["code"] == "WORKSPACE_ARCHIVED"


def test_missing_source_and_job_errors_are_exposed(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("AGENTX_APP_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("AGENTX_APP_DB_PATH", str(tmp_path / "data" / "app.db"))
    monkeypatch.setenv(
        "AGENTX_WORKSPACE_ROOT", str(tmp_path / "data" / "workspaces")
    )

    with _create_client(tmp_path) as client:
        workspace_id = client.post("/api/workspaces", json=_workspace_request()).json()[
            "workspace_id"
        ]
        source_response = client.get(
            f"/api/workspaces/{workspace_id}/sources/missing-source"
        )
        assert source_response.status_code == 404
        assert source_response.json()["error"]["code"] == "SOURCE_NOT_FOUND"

        job_response = client.get(
            f"/api/workspaces/{workspace_id}/ingestion-jobs/missing-job"
        )
        assert job_response.status_code == 404
        assert job_response.json()["error"]["code"] == "INGESTION_JOB_NOT_FOUND"


def test_deleting_same_source_twice_returns_conflict(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("AGENTX_APP_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("AGENTX_APP_DB_PATH", str(tmp_path / "data" / "app.db"))
    monkeypatch.setenv(
        "AGENTX_WORKSPACE_ROOT", str(tmp_path / "data" / "workspaces")
    )

    with _create_client(tmp_path) as client:
        workspace_id = client.post("/api/workspaces", json=_workspace_request()).json()[
            "workspace_id"
        ]
        create = client.post(
            f"/api/workspaces/{workspace_id}/sources/text",
            json={"title": "Text Source", "text": "delete twice"},
        ).json()
        source_id = create["source"]["workspace_source_id"]

        first_delete = client.delete(
            f"/api/workspaces/{workspace_id}/sources/{source_id}"
        )
        assert first_delete.status_code == 200

        second_delete = client.delete(
            f"/api/workspaces/{workspace_id}/sources/{source_id}"
        )
        assert second_delete.status_code == 409
        assert second_delete.json()["error"]["code"] == "SOURCE_ALREADY_DELETED"
