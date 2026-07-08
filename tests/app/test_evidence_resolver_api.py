from __future__ import annotations

import json
import os
import sqlite3
import uuid
from datetime import UTC, datetime
from pathlib import Path

from fastapi.testclient import TestClient

from open_deep_research.evidence.document_models import (
    DocumentRecord,
    EvidenceChunkRecord,
)
from open_deep_research.evidence.evidence_store import EvidenceStore
from open_deep_research_app.core import config as app_config
from open_deep_research_app.main import create_app


def _create_client() -> TestClient:
    app_config._settings = None
    return TestClient(create_app())


def _workspace_payload() -> dict:
    return {"title": "Evidence Resolver Workspace", "settings": {}}


def _now_iso() -> str:
    return datetime.now(UTC).isoformat()


def _write_evidence_store(
    path: Path,
    *,
    evidence_id: int = 1,
    chunk_id: str = "chunk-1",
    document_id: str = "doc-1",
    text: str = "Report citation resolves to this evidence chunk.",
) -> None:
    store = EvidenceStore(str(path))
    store.write_document(
        DocumentRecord(
            document_id=document_id,
            canonical_url="https://example.com/evidence",
            original_url="https://example.com/evidence",
            title="Evidence Source",
            domain="example.com",
            source_family="web",
            fetched_at=_now_iso(),
            content_type="text/html",
            content_hash=f"hash-{document_id}",
            parser_version="test",
            citation_safe=True,
            metadata={"test_document": True},
        )
    )
    store.write_chunks(
        [
            EvidenceChunkRecord(
                chunk_id=chunk_id,
                document_id=document_id,
                text=text,
                section_title="Findings",
                page_num=1,
                char_start=0,
                char_end=len(text),
                token_count=max(1, len(text.split())),
                chunk_hash=f"hash-{chunk_id}",
                created_at=_now_iso(),
                metadata={"section_path": ["Findings"], "test_chunk": True},
            )
        ]
    )
    with store._connect() as conn:
        existing_columns = {
            row["name"] for row in conn.execute("PRAGMA table_info(evidence)").fetchall()
        }
        if "chunk_id" not in existing_columns:
            conn.execute("ALTER TABLE evidence ADD COLUMN chunk_id TEXT")
        if "document_id" not in existing_columns:
            conn.execute("ALTER TABLE evidence ADD COLUMN document_id TEXT")
        conn.execute(
            """
            INSERT INTO evidence (
                id, task_id, query, source_url, title, chunk_text, summary,
                search_provider, retrieval_status, is_external_source, score,
                chunk_id, document_id, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                evidence_id,
                "task-1",
                "agent evidence",
                "https://example.com/evidence",
                "Evidence Source",
                text,
                "Evidence summary",
                "web",
                "success",
                1,
                0.92,
                chunk_id,
                document_id,
                _now_iso(),
            ),
        )
        conn.commit()


def test_report_citation_resolves_global_evidence_ref(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("AGENTX_APP_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("AGENTX_APP_DB_PATH", str(tmp_path / "data" / "app.db"))
    monkeypatch.setenv(
        "AGENTX_WORKSPACE_ROOT", str(tmp_path / "data" / "workspaces")
    )

    with _create_client() as client:
        workspace_id = client.post(
            "/api/workspaces",
            json=_workspace_payload(),
        ).json()["workspace_id"]
        run_id = f"run-{uuid.uuid4().hex}"
        attempt_id = f"attempt-{uuid.uuid4().hex}"
        report_version_id = f"rv-{uuid.uuid4().hex}"
        evidence_path = tmp_path / "run-evidence.db"
        _write_evidence_store(evidence_path)
        now = _now_iso()
        global_ref = f"evref://{run_id}/{attempt_id}/1"

        with sqlite3.connect(os.environ["AGENTX_APP_DB_PATH"]) as conn:
            conn.execute(
                """
                INSERT INTO research_runs (
                    research_run_id, workspace_id, snapshot_id, status, outcome,
                    current_attempt_id, current_attempt_number, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    run_id,
                    workspace_id,
                    "snapshot-1",
                    "completed",
                    "complete",
                    attempt_id,
                    1,
                    now,
                    now,
                ),
            )
            conn.execute(
                """
                INSERT INTO research_attempts (
                    attempt_id, research_run_id, attempt_number, status,
                    evidence_store_path, created_at, started_at, finished_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    attempt_id,
                    run_id,
                    1,
                    "completed",
                    str(evidence_path),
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
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    report_version_id,
                    workspace_id,
                    run_id,
                    1,
                    "completed",
                    "checksum",
                    now,
                    now,
                    now,
                ),
            )
            conn.execute(
                """
                INSERT INTO report_version_artifacts (
                    artifact_id, report_version_id, artifact_type,
                    content_json, created_at
                ) VALUES (?, ?, ?, ?, ?)
                """,
                (
                    f"rva-{uuid.uuid4().hex}",
                    report_version_id,
                    "citation_map",
                    json.dumps(
                        {
                            "citation_count": 1,
                            "citations": [
                                {
                                    "marker": "[C1]",
                                    "global_evidence_ref": global_ref,
                                }
                            ],
                        }
                    ),
                    now,
                ),
            )

        response = client.post(
            f"/api/workspaces/{workspace_id}/ui/evidence/resolve",
            json={
                "targets": [
                    {
                        "kind": "report_citation",
                        "report_version_id": report_version_id,
                        "citation_key": "1",
                    },
                    {
                        "kind": "report_citation",
                        "report_version_id": report_version_id,
                        "citation_key": "[C1]",
                    },
                    {
                        "kind": "global_evidence_ref",
                        "ref": global_ref,
                    },
                ]
            },
        )

        assert response.status_code == 200, response.text
        results = response.json()["results"]
        assert [item["resolved"] for item in results] == [True, True, True]
        for item in results:
            assert item["evidence_id"] == "1"
            assert item["chunk_id"] == "chunk-1"
            assert item["provider"] == "web"
            assert item["source_type"] == "web"
            assert item["is_external_source"] is True
            assert "resolves to this evidence chunk" in item["text"]


def test_report_citation_prefers_citation_graph_trace(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("AGENTX_APP_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("AGENTX_APP_DB_PATH", str(tmp_path / "data" / "app.db"))
    monkeypatch.setenv(
        "AGENTX_WORKSPACE_ROOT", str(tmp_path / "data" / "workspaces")
    )

    with _create_client() as client:
        workspace_id = client.post(
            "/api/workspaces",
            json=_workspace_payload(),
        ).json()["workspace_id"]
        run_id = f"run-{uuid.uuid4().hex}"
        attempt_id = f"attempt-{uuid.uuid4().hex}"
        report_version_id = f"rv-{uuid.uuid4().hex}"
        evidence_path = tmp_path / "run-evidence.db"
        _write_evidence_store(
            evidence_path,
            chunk_id="chunk-citation-graph",
            document_id="doc-citation-graph",
            text="Citation graph chunk text is the authoritative report trace.",
        )
        now = _now_iso()

        with sqlite3.connect(os.environ["AGENTX_APP_DB_PATH"]) as conn:
            conn.execute(
                """
                INSERT INTO research_runs (
                    research_run_id, workspace_id, snapshot_id, status, outcome,
                    current_attempt_id, current_attempt_number, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    run_id,
                    workspace_id,
                    "snapshot-graph",
                    "completed",
                    "complete",
                    attempt_id,
                    1,
                    now,
                    now,
                ),
            )
            conn.execute(
                """
                INSERT INTO research_attempts (
                    attempt_id, research_run_id, attempt_number, status,
                    evidence_store_path, created_at, started_at, finished_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    attempt_id,
                    run_id,
                    1,
                    "completed",
                    str(evidence_path),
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
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    report_version_id,
                    workspace_id,
                    run_id,
                    1,
                    "completed",
                    "checksum",
                    now,
                    now,
                    now,
                ),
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
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    f"cg-{uuid.uuid4().hex}",
                    workspace_id,
                    report_version_id,
                    run_id,
                    "C1",
                    "[1]",
                    "executive-summary",
                    json.dumps(["CLAIM_1"]),
                    json.dumps(["chunk-citation-graph"]),
                    json.dumps(["doc-citation-graph"]),
                    json.dumps(["run-source-1"]),
                    json.dumps(
                        [
                            {
                                "title": "Graph Source",
                                "source_family": "web",
                                "url": "https://example.com/graph",
                            }
                        ]
                    ),
                    1,
                    1,
                    "resolved",
                    "report_citation_graph",
                    json.dumps({"writer_section": "Executive summary"}),
                    now,
                    now,
                ),
            )
            conn.execute(
                """
                INSERT INTO report_version_artifacts (
                    artifact_id, report_version_id, artifact_type,
                    content_json, created_at
                ) VALUES (?, ?, ?, ?, ?)
                """,
                (
                    f"rva-{uuid.uuid4().hex}",
                    report_version_id,
                    "citation_map",
                    json.dumps(
                        {
                            "citation_count": 1,
                            "citations": [
                                {
                                    "marker": "[1]",
                                    "global_evidence_ref": (
                                        f"evref://{run_id}/{attempt_id}/999"
                                    ),
                                }
                            ],
                        }
                    ),
                    now,
                ),
            )

        response = client.post(
            f"/api/workspaces/{workspace_id}/ui/evidence/resolve",
            json={
                "targets": [
                    {
                        "kind": "report_citation",
                        "report_version_id": report_version_id,
                        "citation_key": "1",
                    }
                ]
            },
        )

        assert response.status_code == 200, response.text
        evidence = response.json()["results"][0]
        assert evidence["resolved"] is True
        assert evidence["citation_key"] == "C1"
        assert evidence["citation_marker"] == "[1]"
        assert evidence["report_anchor"] == "executive-summary"
        assert evidence["claim_ids"] == ["CLAIM_1"]
        assert evidence["chunk_id"] == "chunk-citation-graph"
        assert evidence["chunk_ids"] == ["chunk-citation-graph"]
        assert evidence["document_id"] == "doc-citation-graph"
        assert evidence["document_ids"] == ["doc-citation-graph"]
        assert evidence["trace_status"] == "chunk_bound"
        assert evidence["resolution_source"] == "report_citation_graph"
        assert evidence["citation_safe"] is True
        assert evidence["verified"] is True
        assert "authoritative report trace" in evidence["text"]
        assert evidence["metadata"]["citation_trace"]["run_source_ids"] == [
            "run-source-1"
        ]
        assert evidence["metadata"]["writer_section"] == "Executive summary"


def test_global_evidence_ref_uses_attempt_from_ref(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("AGENTX_APP_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("AGENTX_APP_DB_PATH", str(tmp_path / "data" / "app.db"))
    monkeypatch.setenv(
        "AGENTX_WORKSPACE_ROOT", str(tmp_path / "data" / "workspaces")
    )

    with _create_client() as client:
        workspace_id = client.post(
            "/api/workspaces",
            json=_workspace_payload(),
        ).json()["workspace_id"]
        run_id = f"run-{uuid.uuid4().hex}"
        first_attempt_id = f"attempt-{uuid.uuid4().hex}"
        latest_attempt_id = f"attempt-{uuid.uuid4().hex}"
        first_evidence_path = tmp_path / "first-attempt-evidence.db"
        latest_evidence_path = tmp_path / "latest-attempt-evidence.db"
        _write_evidence_store(
            first_evidence_path,
            chunk_id="chunk-from-first-attempt",
            text="Evidence from the report's original attempt.",
        )
        _write_evidence_store(
            latest_evidence_path,
            chunk_id="chunk-from-latest-attempt",
            text="Evidence from a later rerun.",
        )
        now = _now_iso()

        with sqlite3.connect(os.environ["AGENTX_APP_DB_PATH"]) as conn:
            conn.execute(
                """
                INSERT INTO research_runs (
                    research_run_id, workspace_id, snapshot_id, status, outcome,
                    current_attempt_id, current_attempt_number, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    run_id,
                    workspace_id,
                    "snapshot-1",
                    "completed",
                    "complete",
                    latest_attempt_id,
                    2,
                    now,
                    now,
                ),
            )
            conn.executemany(
                """
                INSERT INTO research_attempts (
                    attempt_id, research_run_id, attempt_number, status,
                    evidence_store_path, created_at, started_at, finished_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        first_attempt_id,
                        run_id,
                        1,
                        "completed",
                        str(first_evidence_path),
                        now,
                        now,
                        now,
                    ),
                    (
                        latest_attempt_id,
                        run_id,
                        2,
                        "completed",
                        str(latest_evidence_path),
                        now,
                        now,
                        now,
                    ),
                ],
            )

        response = client.post(
            f"/api/workspaces/{workspace_id}/ui/evidence/resolve",
            json={
                "targets": [
                    {
                        "kind": "global_evidence_ref",
                        "ref": f"evref://{run_id}/{first_attempt_id}/1",
                    }
                ]
            },
        )

        assert response.status_code == 200, response.text
        evidence = response.json()["results"][0]
        assert evidence["resolved"] is True
        assert evidence["chunk_id"] == "chunk-from-first-attempt"
        assert "original attempt" in evidence["text"]
