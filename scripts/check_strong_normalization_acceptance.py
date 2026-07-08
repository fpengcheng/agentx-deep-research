#!/usr/bin/env python3
"""Check strong normalization acceptance fields in ingestion eval outputs."""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path
from typing import Any


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("run_dirs", nargs="+", help="Ingestion eval output directories.")
    parser.add_argument(
        "--require-visual",
        action="store_true",
        help="Require at least one chunk with normalized visual payload fields.",
    )
    args = parser.parse_args()

    reports = [check_run(Path(run_dir)) for run_dir in args.run_dirs]
    summary = {
        "run_count": len(reports),
        "case_count": sum(item["case_count"] for item in reports),
        "success_count": sum(item["success_count"] for item in reports),
        "document_count": sum(item["document_count"] for item in reports),
        "chunk_count": sum(item["chunk_count"] for item in reports),
        "normalized_document_count": sum(item["normalized_document_count"] for item in reports),
        "normalized_child_chunk_count": sum(item["normalized_child_chunk_count"] for item in reports),
        "table_chunk_count": sum(item["table_chunk_count"] for item in reports),
        "table_structured_chunk_count": sum(item["table_structured_chunk_count"] for item in reports),
        "visual_chunk_count": sum(item["visual_chunk_count"] for item in reports),
        "visual_payload_chunk_count": sum(item["visual_payload_chunk_count"] for item in reports),
        "failures": [failure for item in reports for failure in item["failures"]],
        "runs": reports,
    }
    if args.require_visual and summary["visual_payload_chunk_count"] <= 0:
        summary["failures"].append("visual_payload_chunk_count")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    if summary["failures"]:
        sys.exit(2)


def check_run(run_dir: Path) -> dict[str, Any]:
    report_path = run_dir / "ingestion_eval_report.json"
    db_path = run_dir / "evidence.db"
    failures: list[str] = []
    if not report_path.exists():
        return _missing_run(run_dir, "missing_report")
    if not db_path.exists():
        return _missing_run(run_dir, "missing_evidence_db")

    report = json.loads(report_path.read_text(encoding="utf-8"))
    summary = report.get("summary") or {}
    case_count = int(summary.get("case_count") or 0)
    success_count = int(summary.get("success_count") or 0)
    if case_count <= 0 or success_count < case_count:
        failures.append("case_success_count")
    if int(summary.get("unresolved_chunk_count") or 0) > 0:
        failures.append("unresolved_chunk_count")
    if int(summary.get("vlm_failed_count") or 0) > 0:
        failures.append("vlm_failed_count")

    conn = sqlite3.connect(str(db_path))
    documents = [_json(row[0]) for row in conn.execute("select metadata_json from documents")]
    chunks = [_json(row[0]) for row in conn.execute("select metadata_json from evidence_chunks")]

    normalized_documents = [
        doc
        for doc in documents
        if isinstance(doc.get("normalization_trace"), dict)
        and doc.get("normalization_version") == "agentx_strong_normalization_v1"
    ]
    if len(normalized_documents) < len(documents):
        failures.append("document_normalization_trace")

    child_chunks = [
        chunk
        for chunk in chunks
        if chunk.get("chunk_level") != "parent"
    ]
    normalized_child_chunks = [
        chunk
        for chunk in child_chunks
        if isinstance(chunk.get("normalization_qualities"), list)
        and chunk.get("normalization_qualities")
    ]
    if len(normalized_child_chunks) < len(child_chunks):
        failures.append("chunk_normalization_qualities")

    table_chunks = [
        chunk
        for chunk in chunks
        if int(chunk.get("table_count") or 0) > 0
    ]
    table_structured_chunks = [
        chunk
        for chunk in table_chunks
        if chunk.get("table_columns") and chunk.get("table_rows")
    ]
    if len(table_structured_chunks) < len(table_chunks):
        failures.append("table_structure_metadata")

    visual_chunks = [
        chunk
        for chunk in chunks
        if chunk.get("has_visual") or chunk.get("visual_kinds")
    ]
    visual_payload_chunks = [
        chunk
        for chunk in visual_chunks
        if chunk.get("visual_payloads")
        and (
            chunk.get("visible_text")
            or chunk.get("visual_data_points")
            or chunk.get("media_descriptions")
        )
    ]
    return {
        "run_dir": str(run_dir),
        "case_count": case_count,
        "success_count": success_count,
        "document_count": len(documents),
        "chunk_count": len(chunks),
        "normalized_document_count": len(normalized_documents),
        "child_chunk_count": len(child_chunks),
        "normalized_child_chunk_count": len(normalized_child_chunks),
        "table_chunk_count": len(table_chunks),
        "table_structured_chunk_count": len(table_structured_chunks),
        "visual_chunk_count": len(visual_chunks),
        "visual_payload_chunk_count": len(visual_payload_chunks),
        "failures": failures,
    }


def _json(raw: str | None) -> dict[str, Any]:
    if not raw:
        return {}
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError:
        return {}
    return payload if isinstance(payload, dict) else {}


def _missing_run(run_dir: Path, reason: str) -> dict[str, Any]:
    return {
        "run_dir": str(run_dir),
        "case_count": 0,
        "success_count": 0,
        "document_count": 0,
        "chunk_count": 0,
        "normalized_document_count": 0,
        "child_chunk_count": 0,
        "normalized_child_chunk_count": 0,
        "table_chunk_count": 0,
        "table_structured_chunk_count": 0,
        "visual_chunk_count": 0,
        "visual_payload_chunk_count": 0,
        "failures": [reason],
    }


if __name__ == "__main__":
    main()
