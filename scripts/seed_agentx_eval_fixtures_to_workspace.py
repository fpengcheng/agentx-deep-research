#!/usr/bin/env python3
"""Seed compact ingestion-eval fixtures into AgentX workspace sources.

This imports the local fixture set only. It intentionally does not import the
full OmniDocBench shards, which should remain an offline ingestion gate.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from open_deep_research_app.main import create_app

DEFAULT_FIXTURES = [
    "data/agentx_ingestion_eval/fixtures/plain_text/agentx_plain_text_evidence.txt",
    "data/agentx_ingestion_eval/fixtures/markdown/agentx_markdown_table_code.md",
    "data/agentx_ingestion_eval/fixtures/pdf/agentx_text_table_pdf.pdf",
    "data/agentx_ingestion_eval/fixtures/pdf/agentx_image_only_pdf.pdf",
    "data/agentx_ingestion_eval/fixtures/docx/agentx_docx_heading_table.docx",
    "data/agentx_ingestion_eval/fixtures/html/agentx_html_nav_footer_table.html",
    "data/agentx_ingestion_eval/fixtures/spreadsheets/agentx_metrics.csv",
    "data/agentx_ingestion_eval/fixtures/spreadsheets/agentx_metrics.xlsx",
]


CONTENT_TYPES = {
    ".txt": "text/plain",
    ".md": "text/markdown",
    ".markdown": "text/markdown",
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".html": "text/html",
    ".htm": "text/html",
    ".csv": "text/csv",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--workspace-id",
        default=None,
        help="Existing workspace ID. If omitted, a new workspace is created.",
    )
    parser.add_argument(
        "--workspace-title",
        default="AgentX Ingestion Eval Fixtures",
        help="Title used when creating a workspace.",
    )
    parser.add_argument(
        "--fixture",
        action="append",
        default=[],
        help="Fixture path to import. Can be repeated. Defaults to the compact fixture pack.",
    )
    parser.add_argument(
        "--output",
        default=None,
        help="Optional path for the seed result JSON.",
    )
    args = parser.parse_args()

    fixture_paths = [Path(path) for path in (args.fixture or DEFAULT_FIXTURES)]
    missing = [str(path) for path in fixture_paths if not path.exists()]
    if missing:
        raise SystemExit(f"Missing fixture files: {missing}")

    app = create_app()
    with TestClient(app) as client:
        workspace_id = args.workspace_id or _create_workspace(
            client,
            title=args.workspace_title,
        )
        results = []
        for path in fixture_paths:
            results.append(_upload_fixture(client, workspace_id=workspace_id, path=path))

    payload = {
        "workspace_id": workspace_id,
        "fixture_count": len(results),
        "ready_count": sum(1 for item in results if item["source"]["ingestion_status"] == "ready"),
        "results": results,
    }
    text = json.dumps(payload, ensure_ascii=False, indent=2)
    if args.output:
        Path(args.output).parent.mkdir(parents=True, exist_ok=True)
        Path(args.output).write_text(text + "\n", encoding="utf-8")
    print(text)


def _create_workspace(client: TestClient, *, title: str) -> str:
    response = client.post("/api/workspaces", json={"title": title, "settings": {}})
    response.raise_for_status()
    return str(response.json()["workspace_id"])


def _upload_fixture(client: TestClient, *, workspace_id: str, path: Path) -> dict[str, Any]:
    suffix = path.suffix.lower()
    content_type = CONTENT_TYPES.get(suffix, "application/octet-stream")
    title = path.stem.replace("_", " ").replace("-", " ").strip()
    response = client.post(
        f"/api/workspaces/{workspace_id}/sources/file",
        files={"file": (path.name, path.read_bytes(), content_type)},
        data={"title": title},
    )
    response.raise_for_status()
    body = response.json()
    return {
        "path": str(path),
        "content_type": content_type,
        "source": body["source"],
        "job": body["job"],
    }


if __name__ == "__main__":
    main()
