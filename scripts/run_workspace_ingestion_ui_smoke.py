#!/usr/bin/env python3
"""Smoke-test workspace file upload ingestion and UI read models.

This is intentionally compact. It imports the local AgentX ingestion fixtures
through the same FastAPI source upload endpoint used by the frontend, then
checks that the source library and chunk inspector read models expose the
ingested evidence.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sqlite3
import sys
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from open_deep_research_app.core import config as app_config
from open_deep_research_app.main import create_app


DEFAULT_FIXTURES = [
    "data/agentx_ingestion_eval/fixtures/plain_text/agentx_plain_text_evidence.txt",
    "data/agentx_ingestion_eval/fixtures/markdown/agentx_markdown_table_code.md",
    "data/agentx_ingestion_eval/fixtures/html/agentx_html_nav_footer_table.html",
    "data/agentx_ingestion_eval/fixtures/spreadsheets/agentx_metrics.csv",
    "data/agentx_ingestion_eval/fixtures/spreadsheets/agentx_metrics.xlsx",
    "data/agentx_ingestion_eval/fixtures/docx/agentx_docx_heading_table.docx",
    "data/agentx_ingestion_eval/fixtures/pdf/agentx_text_table_pdf.pdf",
    "data/agentx_ingestion_eval/fixtures/pdf/agentx_image_only_pdf.pdf",
]


CONTENT_TYPES = {
    ".txt": "text/plain",
    ".md": "text/markdown",
    ".markdown": "text/markdown",
    ".html": "text/html",
    ".htm": "text/html",
    ".csv": "text/csv",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".pdf": "application/pdf",
}


@dataclass
class SourceSmokeResult:
    path: str
    content_type: str
    workspace_source_id: str | None
    document_id: str | None
    ingestion_status: str | None
    business_status: str | None
    chunk_count: int
    ui_detail_ok: bool
    chunk_list_ok: bool
    chunk_detail_ok: bool
    evidence_db_document_count: int
    evidence_db_chunk_count: int
    first_chunk_id: str | None
    failures: list[str]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--output-dir",
        default="data/agentx_ingestion_eval/runs/workspace_ui_smoke_latest",
        help="Isolated app data directory and report output root.",
    )
    parser.add_argument(
        "--fixture",
        action="append",
        default=[],
        help="Fixture file to upload. Can be repeated. Defaults to the compact fixture pack.",
    )
    parser.add_argument(
        "--keep-output",
        action="store_true",
        help="Do not clear output-dir before running.",
    )
    parser.add_argument(
        "--fail-on-error",
        action="store_true",
        help="Exit non-zero if any upload/read-model check fails.",
    )
    args = parser.parse_args()

    output_dir = Path(args.output_dir)
    if output_dir.exists() and not args.keep_output:
        shutil.rmtree(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    fixture_paths = [Path(path) for path in (args.fixture or DEFAULT_FIXTURES)]
    missing = [str(path) for path in fixture_paths if not path.exists()]
    if missing:
        raise SystemExit(f"Missing fixture files: {missing}")

    data_dir = output_dir / "app_data"
    os.environ["AGENTX_APP_DATA_DIR"] = str(data_dir)
    os.environ["AGENTX_APP_DB_PATH"] = str(data_dir / "app.db")
    os.environ["AGENTX_WORKSPACE_ROOT"] = str(data_dir / "workspaces")
    app_config._settings = None

    app = create_app()
    with TestClient(app) as client:
        workspace_id = _create_workspace(client)
        results = [
            _upload_and_validate(client, workspace_id=workspace_id, path=path)
            for path in fixture_paths
        ]
        library = _get_json(client, f"/api/workspaces/{workspace_id}/ui/sources")

    summary = {
        "workspace_id": workspace_id,
        "fixture_count": len(results),
        "ready_count": sum(1 for item in results if item.ingestion_status == "ready"),
        "source_ui_ok_count": sum(1 for item in results if item.ui_detail_ok),
        "chunk_list_ok_count": sum(1 for item in results if item.chunk_list_ok),
        "chunk_detail_ok_count": sum(1 for item in results if item.chunk_detail_ok),
        "total_chunks_from_sources": sum(item.chunk_count for item in results),
        "total_chunks_from_library": int((library.get("totals") or {}).get("total_chunks") or 0),
        "failure_count": sum(1 for item in results if item.failures),
    }
    report = {
        "schema_version": "agentx-workspace-ingestion-ui-smoke-v1",
        "generated_at": datetime.now(UTC).isoformat(),
        "output_dir": str(output_dir),
        "app_data_dir": str(data_dir),
        "summary": summary,
        "library_totals": library.get("totals") or {},
        "sources": [asdict(item) for item in results],
    }
    report_path = output_dir / "workspace_ingestion_ui_smoke_report.json"
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    print(f"Report: {report_path}")

    if args.fail_on_error and summary["failure_count"]:
        sys.exit(2)


def _create_workspace(client: TestClient) -> str:
    response = client.post(
        "/api/workspaces",
        json={"title": "AgentX Workspace Ingestion UI Smoke", "settings": {}},
    )
    response.raise_for_status()
    return str(response.json()["workspace_id"])


def _upload_and_validate(
    client: TestClient,
    *,
    workspace_id: str,
    path: Path,
) -> SourceSmokeResult:
    content_type = CONTENT_TYPES.get(path.suffix.lower(), "application/octet-stream")
    failures: list[str] = []
    response = client.post(
        f"/api/workspaces/{workspace_id}/sources/file",
        files={"file": (path.name, path.read_bytes(), content_type)},
        data={"title": path.stem.replace("_", " ")},
    )
    if response.status_code != 200:
        return SourceSmokeResult(
            path=str(path),
            content_type=content_type,
            workspace_source_id=None,
            document_id=None,
            ingestion_status=None,
            business_status=None,
            chunk_count=0,
            ui_detail_ok=False,
            chunk_list_ok=False,
            chunk_detail_ok=False,
            evidence_db_document_count=0,
            evidence_db_chunk_count=0,
            first_chunk_id=None,
            failures=[f"upload_status:{response.status_code}:{response.text[:300]}"],
        )

    source = response.json()["source"]
    source_id = str(source["workspace_source_id"])
    document_id = str(source.get("document_id") or "")
    chunk_count = int(source.get("chunk_count") or 0)
    if source.get("ingestion_status") != "ready":
        failures.append("source_not_ready")
    if chunk_count <= 0:
        failures.append("source_chunk_count_zero")
    if not document_id:
        failures.append("missing_document_id")

    detail_ok = False
    detail_response = client.get(f"/api/workspaces/{workspace_id}/ui/sources/{source_id}")
    if detail_response.status_code == 200:
        detail = detail_response.json()
        detail_ok = bool((detail.get("source") or {}).get("workspace_source_id") == source_id)
        if not detail.get("chunk_preview"):
            failures.append("source_detail_missing_chunk_preview")
        if not detail.get("evidence_preview"):
            failures.append("source_detail_missing_evidence_preview")
    else:
        failures.append(f"source_detail_status:{detail_response.status_code}")

    chunk_list_ok = False
    chunk_detail_ok = False
    first_chunk_id = None
    chunks_response = client.get(f"/api/workspaces/{workspace_id}/ui/sources/{source_id}/chunks")
    if chunks_response.status_code == 200:
        chunks_payload = chunks_response.json()
        chunks = chunks_payload.get("chunks") or []
        chunk_list_ok = (
            chunks_payload.get("workspace_source_id") == source_id
            and int((chunks_payload.get("summary") or {}).get("total_chunks") or 0) == chunk_count
            and len(chunks) == chunk_count
        )
        if not chunk_list_ok:
            failures.append("chunk_list_mismatch")
        if chunks:
            first_chunk_id = str(chunks[0].get("chunk_id") or "")
            chunk_detail_response = client.get(
                f"/api/workspaces/{workspace_id}/ui/sources/{source_id}/chunks/{first_chunk_id}"
            )
            if chunk_detail_response.status_code == 200:
                chunk_detail = chunk_detail_response.json()
                chunk_detail_ok = (
                    (chunk_detail.get("chunk") or {}).get("chunk_id") == first_chunk_id
                    and bool(chunk_detail.get("text"))
                )
                if not chunk_detail_ok:
                    failures.append("chunk_detail_invalid")
            else:
                failures.append(f"chunk_detail_status:{chunk_detail_response.status_code}")
        else:
            failures.append("chunk_list_empty")
    else:
        failures.append(f"chunk_list_status:{chunks_response.status_code}")

    db_counts = _workspace_evidence_counts(workspace_id)
    return SourceSmokeResult(
        path=str(path),
        content_type=content_type,
        workspace_source_id=source_id,
        document_id=document_id or None,
        ingestion_status=str(source.get("ingestion_status") or ""),
        business_status=str(source.get("business_status") or ""),
        chunk_count=chunk_count,
        ui_detail_ok=detail_ok,
        chunk_list_ok=chunk_list_ok,
        chunk_detail_ok=chunk_detail_ok,
        evidence_db_document_count=db_counts["documents"],
        evidence_db_chunk_count=db_counts["chunks"],
        first_chunk_id=first_chunk_id,
        failures=failures,
    )


def _workspace_evidence_counts(workspace_id: str) -> dict[str, int]:
    db_path = Path(os.environ["AGENTX_WORKSPACE_ROOT"]) / workspace_id / "evidence.db"
    if not db_path.exists():
        return {"documents": 0, "chunks": 0}
    with sqlite3.connect(str(db_path)) as conn:
        documents = int(conn.execute("SELECT COUNT(*) FROM documents").fetchone()[0])
        chunks = int(conn.execute("SELECT COUNT(*) FROM evidence_chunks").fetchone()[0])
    return {"documents": documents, "chunks": chunks}


def _get_json(client: TestClient, path: str) -> dict[str, Any]:
    response = client.get(path)
    response.raise_for_status()
    payload = response.json()
    return payload if isinstance(payload, dict) else {}


if __name__ == "__main__":
    main()
