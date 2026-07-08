#!/usr/bin/env python3
"""Prepare a compact AgentX ingestion evaluation dataset.

The dataset is intentionally small and repeatable:
- a sampled OmniDocBench subset for PDF/OCR/layout/table coverage;
- local fixtures for DOCX, Markdown, HTML, CSV, XLSX, TXT, and synthetic PDFs;
- a manifest that records intended coverage and source attribution.

Large public datasets are referenced but not fully downloaded.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import shutil
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import fitz
from docx import Document
from openpyxl import Workbook

OMNIDOC_REPO = "opendatalab/OmniDocBench"
OMNIDOC_JSON = "OmniDocBench.json"


@dataclass(frozen=True)
class PreparedFile:
    dataset: str
    case_id: str
    path: Path
    content_type: str
    focus: list[str]
    source_url: str | None = None
    annotation_path: Path | None = None
    metadata: dict[str, Any] | None = None


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--root",
        default="data/agentx_ingestion_eval",
        help="Output root for generated fixtures and sampled public data.",
    )
    parser.add_argument(
        "--omni-sample-size",
        type=int,
        default=12,
        help="Number of OmniDocBench pages to sample.",
    )
    parser.add_argument(
        "--omni-selection-mode",
        choices=["coverage", "sequential"],
        default="coverage",
        help="Coverage-first sampling or sequential benchmark order.",
    )
    parser.add_argument(
        "--omni-offset",
        type=int,
        default=0,
        help="Skip this many OmniDocBench records before sampling.",
    )
    parser.add_argument(
        "--omni-shard-count",
        type=int,
        default=1,
        help="Prepare one shard out of N OmniDocBench records.",
    )
    parser.add_argument(
        "--omni-shard-index",
        type=int,
        default=0,
        help="Zero-based OmniDocBench shard index to prepare.",
    )
    parser.add_argument(
        "--skip-public-downloads",
        action="store_true",
        help="Only generate local fixtures and public dataset plan.",
    )
    parser.add_argument(
        "--skip-local-fixtures",
        action="store_true",
        help="Only prepare public dataset entries; useful for OmniDocBench shard roots.",
    )
    args = parser.parse_args()

    root = Path(args.root)
    root.mkdir(parents=True, exist_ok=True)
    prepared: list[PreparedFile] = []
    public_status: dict[str, Any] = {}

    if not args.skip_public_downloads:
        omni_files, omni_status = prepare_omnidocbench_sample(
            root=root,
            sample_size=args.omni_sample_size,
            selection_mode=args.omni_selection_mode,
            offset=args.omni_offset,
            shard_count=args.omni_shard_count,
            shard_index=args.omni_shard_index,
        )
        prepared.extend(omni_files)
        public_status["omnidocbench"] = omni_status
    else:
        public_status["omnidocbench"] = {
            "status": "skipped",
            "reason": "skip_public_downloads",
        }

    if not args.skip_local_fixtures:
        prepared.extend(prepare_local_fixtures(root=root))
    write_manifest(root=root, prepared=prepared, public_status=public_status)

    print(f"Prepared {len(prepared)} files under {root}")
    print(f"Manifest: {root / 'manifests' / 'agentx_ingestion_eval_manifest.json'}")


def prepare_omnidocbench_sample(
    *,
    root: Path,
    sample_size: int,
    selection_mode: str,
    offset: int,
    shard_count: int,
    shard_index: int,
) -> tuple[list[PreparedFile], dict[str, Any]]:
    try:
        from huggingface_hub import HfApi, hf_hub_download
    except Exception as exc:
        return [], {
            "status": "unavailable",
            "reason": type(exc).__name__,
            "message": str(exc),
        }

    cache_dir = root / "download_cache" / "hf" / "opendatalab__OmniDocBench"
    cache_dir.mkdir(parents=True, exist_ok=True)
    json_path = Path(
        hf_hub_download(
            repo_id=OMNIDOC_REPO,
            repo_type="dataset",
            filename=OMNIDOC_JSON,
            local_dir=cache_dir,
        )
    )
    records = json.loads(json_path.read_text(encoding="utf-8"))
    selected = select_omnidocbench_records(
        records,
        sample_size=sample_size,
        selection_mode=selection_mode,
        offset=offset,
        shard_count=shard_count,
        shard_index=shard_index,
    )

    files = HfApi().list_repo_files(OMNIDOC_REPO, repo_type="dataset")
    file_set = set(files)
    output_dir = root / "public" / "omnidocbench" / "sample"
    images_dir = output_dir / "images"
    pdfs_dir = output_dir / "pdfs"
    annotations_dir = output_dir / "annotations"
    images_dir.mkdir(parents=True, exist_ok=True)
    pdfs_dir.mkdir(parents=True, exist_ok=True)
    annotations_dir.mkdir(parents=True, exist_ok=True)

    prepared: list[PreparedFile] = []
    for record in selected:
        page_info = record.get("page_info") or {}
        image_name = str(page_info.get("image_path") or "")
        remote_image = f"images/{image_name}"
        if remote_image not in file_set:
            continue
        local_image = Path(
            hf_hub_download(
                repo_id=OMNIDOC_REPO,
                repo_type="dataset",
                filename=remote_image,
                local_dir=cache_dir,
            )
        )
        case_id = Path(image_name).stem
        image_out = images_dir / image_name
        if not image_out.exists():
            shutil.copyfile(local_image, image_out)
        pdf_out = pdfs_dir / f"{case_id}.pdf"
        image_to_pdf(image_out, pdf_out)
        annotation_out = annotations_dir / f"{case_id}.json"
        annotation_out.write_text(
            json.dumps(record, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        focus = omnidoc_focus(record)
        prepared.append(
            PreparedFile(
                dataset="OmniDocBench",
                case_id=f"omni_{case_id}",
                path=pdf_out,
                content_type="application/pdf",
                focus=focus,
                source_url=f"https://huggingface.co/datasets/{OMNIDOC_REPO}",
                annotation_path=annotation_out,
                metadata={
                    "image_path": str(image_out),
                    "page_attribute": page_info.get("page_attribute") or {},
                    "layout_category_counts": category_counts(record),
                },
            )
        )

    status = {
        "status": "ready",
        "repo": OMNIDOC_REPO,
        "annotation_json": str(json_path),
        "available_pages": len(records),
        "sample_size_requested": sample_size,
        "sample_size_ready": len(prepared),
        "selection_mode": selection_mode,
        "offset": offset,
        "shard_count": shard_count,
        "shard_index": shard_index,
    }
    return prepared, status


def select_omnidocbench_records(
    records: list[dict[str, Any]],
    *,
    sample_size: int,
    selection_mode: str,
    offset: int,
    shard_count: int,
    shard_index: int,
) -> list[dict[str, Any]]:
    candidate_records = [
        record
        for record in records
        if str((record.get("page_info") or {}).get("image_path") or "")
    ]
    if offset > 0:
        candidate_records = candidate_records[offset:]
    if shard_count > 1:
        if shard_index < 0 or shard_index >= shard_count:
            raise ValueError("omni-shard-index must satisfy 0 <= omni-shard-index < omni-shard-count")
        candidate_records = [
            record
            for index, record in enumerate(candidate_records)
            if index % shard_count == shard_index
        ]
    if selection_mode == "sequential":
        return candidate_records[:sample_size]

    targets = [
        ("table", lambda item: has_category(item, "table")),
        ("figure", lambda item: has_category(item, "figure")),
        ("equation", lambda item: has_category(item, "equation_isolated")),
        ("double_column", lambda item: page_attr(item, "layout") == "double_column"),
        ("three_column", lambda item: page_attr(item, "layout") == "three_column"),
        ("simplified_chinese", lambda item: page_attr(item, "language") == "simplified_chinese"),
        ("english", lambda item: page_attr(item, "language") == "english"),
        ("mixed_language", lambda item: page_attr(item, "language") == "en_ch_mixed"),
        ("research_report", lambda item: page_attr(item, "data_source") == "research_report"),
        ("newspaper", lambda item: page_attr(item, "data_source") == "newspaper"),
        ("exam_paper", lambda item: page_attr(item, "data_source") == "exam_paper"),
        ("table_hard", lambda item: page_attr(item, "subset") == "table_hard"),
        ("layout_hard", lambda item: page_attr(item, "subset") == "layout_hard"),
    ]
    selected: list[dict[str, Any]] = []
    seen_images: set[str] = set()
    for _, predicate in targets:
        for item in candidate_records:
            image_path = str((item.get("page_info") or {}).get("image_path") or "")
            if not image_path or image_path in seen_images:
                continue
            if predicate(item):
                selected.append(item)
                seen_images.add(image_path)
                break
        if len(selected) >= sample_size:
            return selected[:sample_size]

    for item in candidate_records:
        image_path = str((item.get("page_info") or {}).get("image_path") or "")
        if image_path and image_path not in seen_images:
            selected.append(item)
            seen_images.add(image_path)
        if len(selected) >= sample_size:
            break
    return selected[:sample_size]


def prepare_local_fixtures(*, root: Path) -> list[PreparedFile]:
    fixtures_dir = root / "fixtures"
    fixtures_dir.mkdir(parents=True, exist_ok=True)
    prepared: list[PreparedFile] = []

    prepared.append(make_text_fixture(fixtures_dir))
    prepared.append(make_markdown_fixture(fixtures_dir))
    prepared.append(make_html_fixture(fixtures_dir))
    prepared.append(make_csv_fixture(fixtures_dir))
    prepared.append(make_xlsx_fixture(fixtures_dir))
    prepared.append(make_docx_fixture(fixtures_dir))
    prepared.extend(make_pdf_fixtures(fixtures_dir))
    return prepared


def make_text_fixture(root: Path) -> PreparedFile:
    path = root / "plain_text" / "agentx_plain_text_evidence.txt"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "\n\n".join(
            [
                "AgentX plain text fixture. It verifies that text uploads become structured document blocks.",
                "The second paragraph mentions revenue, margin, and claim-level evidence binding.",
            ]
        ),
        encoding="utf-8",
    )
    return PreparedFile(
        dataset="local_fixture",
        case_id="fixture_plain_text",
        path=path,
        content_type="text/plain",
        focus=["plain_text", "document_blocks", "parent_child_chunks"],
    )


def make_markdown_fixture(root: Path) -> PreparedFile:
    path = root / "markdown" / "agentx_markdown_table_code.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        """# AgentX Markdown Fixture

The markdown parser should preserve headings, body paragraphs, tables, and fenced code.

| Metric | Value | Notes |
| --- | ---: | --- |
| Revenue | 100 | audited |
| Margin | 20 | verified |

```python
def evidence_score(value: int) -> int:
    return value * 2
```

<table>
  <tr><th>Finding</th><th>Status</th></tr>
  <tr><td>HTML table</td><td>preserved</td></tr>
</table>

Name | Score
Parser | 95
Chunker | 90
""",
        encoding="utf-8",
    )
    return PreparedFile(
        dataset="local_fixture",
        case_id="fixture_markdown_table_code",
        path=path,
        content_type="text/markdown",
        focus=["markdown", "heading", "table", "html_table", "borderless_table", "code"],
    )


def make_html_fixture(root: Path) -> PreparedFile:
    path = root / "html" / "agentx_html_nav_footer_table.html"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        """<!doctype html>
<html>
  <head><title>AgentX HTML Fixture</title></head>
  <body>
    <nav>Navigation should be removed.</nav>
    <header>Repeated header should not dominate evidence.</header>
    <main>
      <h1>AgentX HTML Fixture</h1>
      <p>The parser should preserve meaningful HTML content.</p>
      <table>
        <tr><th>Metric</th><th>Value</th></tr>
        <tr><td>Coverage</td><td>strong</td></tr>
      </table>
    </main>
    <footer>Footer boilerplate should be removed.</footer>
  </body>
</html>
""",
        encoding="utf-8",
    )
    return PreparedFile(
        dataset="local_fixture",
        case_id="fixture_html_nav_footer_table",
        path=path,
        content_type="text/html",
        focus=["html", "boilerplate_cleaning", "table"],
    )


def make_csv_fixture(root: Path) -> PreparedFile:
    path = root / "spreadsheets" / "agentx_metrics.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["Metric", "Value", "Source"])
        writer.writerow(["Revenue", "100", "fixture"])
        writer.writerow(["Margin", "20", "fixture"])
    return PreparedFile(
        dataset="local_fixture",
        case_id="fixture_csv_metrics",
        path=path,
        content_type="text/csv",
        focus=["csv", "table", "spreadsheet"],
    )


def make_xlsx_fixture(root: Path) -> PreparedFile:
    from openpyxl.drawing.image import Image as WorksheetImage
    from PIL import Image

    path = root / "spreadsheets" / "agentx_metrics.xlsx"
    path.parent.mkdir(parents=True, exist_ok=True)
    image_path = path.parent / "agentx_metrics_chart.png"
    Image.new("RGB", (4, 4), color=(0, 128, 255)).save(image_path)
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Metrics"
    sheet.append(["Metric", "Value", "Source"])
    sheet.append(["Revenue", 100, "fixture"])
    sheet.append(["Margin", 20, "fixture"])
    sheet.add_image(WorksheetImage(str(image_path)), "D4")
    workbook.save(path)
    return PreparedFile(
        dataset="local_fixture",
        case_id="fixture_xlsx_metrics",
        path=path,
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        focus=["xlsx", "table", "spreadsheet", "worksheet_image"],
    )


def make_docx_fixture(root: Path) -> PreparedFile:
    from PIL import Image

    path = root / "docx" / "agentx_docx_heading_table.docx"
    path.parent.mkdir(parents=True, exist_ok=True)
    image_path = path.parent / "agentx_docx_image.png"
    Image.new("RGB", (4, 4), color=(255, 64, 64)).save(image_path)
    document = Document()
    document.add_heading("AgentX DOCX Fixture", level=1)
    document.add_paragraph("The DOCX parser should preserve headings and paragraphs.")
    document.add_picture(str(image_path))
    table = document.add_table(rows=3, cols=2)
    table.rows[0].cells[0].text = "Metric"
    table.rows[0].cells[1].text = "Value"
    table.rows[1].cells[0].text = "Revenue"
    table.rows[1].cells[1].text = "100"
    table.rows[2].cells[0].text = "Margin"
    table.rows[2].cells[1].text = "20"
    document.add_heading("Post Table Section", level=1)
    document.add_paragraph("This paragraph verifies that tables retain their original section path.")
    document.save(path)
    return PreparedFile(
        dataset="local_fixture",
        case_id="fixture_docx_heading_table",
        path=path,
        content_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        focus=["docx", "heading", "table", "embedded_image", "body_order"],
    )


def make_pdf_fixtures(root: Path) -> list[PreparedFile]:
    pdf_dir = root / "pdf"
    pdf_dir.mkdir(parents=True, exist_ok=True)
    text_pdf = pdf_dir / "agentx_text_table_pdf.pdf"
    doc = fitz.open()
    page = doc.new_page(width=612, height=792)
    page.insert_text((72, 72), "AgentX PDF Fixture", fontsize=18)
    page.insert_text((72, 120), "This PDF contains selectable text and a simple table-like region.", fontsize=11)
    page.insert_text((72, 160), "Metric      Value", fontsize=11)
    page.insert_text((72, 182), "Revenue     100", fontsize=11)
    page.insert_text((72, 204), "Margin      20", fontsize=11)
    page.draw_rect(fitz.Rect(68, 145, 250, 220), color=(0, 0, 0), width=0.5)
    doc.save(text_pdf)
    doc.close()

    scanned_pdf = pdf_dir / "agentx_image_only_pdf.pdf"
    doc = fitz.open()
    page = doc.new_page(width=612, height=792)
    pix_doc = fitz.open()
    pix_page = pix_doc.new_page(width=612, height=792)
    pix_page.insert_text((72, 72), "Image-only PDF fixture for OCR smoke.", fontsize=18)
    pix_page.insert_text((72, 120), "Revenue 100. Margin 20.", fontsize=12)
    pix = pix_page.get_pixmap(matrix=fitz.Matrix(1.5, 1.5))
    page.insert_image(page.rect, stream=pix.tobytes("png"))
    doc.save(scanned_pdf)
    doc.close()
    pix_doc.close()

    return [
        PreparedFile(
            dataset="local_fixture",
            case_id="fixture_text_table_pdf",
            path=text_pdf,
            content_type="application/pdf",
            focus=["pdf", "text", "table_like_region", "positions"],
        ),
        PreparedFile(
            dataset="local_fixture",
            case_id="fixture_image_only_pdf",
            path=scanned_pdf,
            content_type="application/pdf",
            focus=["pdf", "scanned", "ocr_fallback", "deepdoc_success_target"],
        ),
    ]


def image_to_pdf(image_path: Path, pdf_path: Path) -> None:
    pix = fitz.Pixmap(str(image_path))
    width = float(pix.width)
    height = float(pix.height)
    pix = None
    doc = fitz.open()
    page = doc.new_page(width=width, height=height)
    page.insert_image(fitz.Rect(0, 0, width, height), filename=str(image_path))
    doc.save(pdf_path)
    doc.close()


def write_manifest(
    *,
    root: Path,
    prepared: list[PreparedFile],
    public_status: dict[str, Any],
) -> None:
    manifests_dir = root / "manifests"
    manifests_dir.mkdir(parents=True, exist_ok=True)
    payload = {
        "schema_version": "agentx-ingestion-eval-v1",
        "generated_at": datetime.now(UTC).isoformat(),
        "root": str(root),
        "purpose": "Evaluate AgentX parsing, cleaning, chunking, media evidence, and ingestion traces.",
        "public_status": public_status,
        "public_dataset_plan": [
            {
                "name": "OmniDocBench",
                "role": "primary PDF parsing/layout/OCR/table sample set",
                "source": f"https://huggingface.co/datasets/{OMNIDOC_REPO}",
                "local_subset": "public/omnidocbench/sample",
            },
            {
                "name": "DocLayNet",
                "role": "optional layout regression expansion",
                "source": "https://github.com/DS4SD/DocLayNet",
                "status": "planned_not_downloaded",
            },
            {
                "name": "PubTables-1M",
                "role": "optional table structure regression expansion",
                "source": "https://www.microsoft.com/en-us/research/publication/pubtables-1m/",
                "status": "planned_not_downloaded",
            },
            {
                "name": "SROIE",
                "role": "optional scanned OCR receipt regression expansion",
                "source": "https://rrc.cvc.uab.es/?ch=13",
                "status": "planned_not_downloaded",
            },
        ],
        "coverage_requirements": [
            "pdf_text",
            "pdf_scanned_or_image_only",
            "pdf_table_or_table_like_region",
            "pdf_figure_or_image",
            "layout_header_footer",
            "layout_multicolumn",
            "docx_heading_table",
            "docx_embedded_image",
            "docx_body_order",
            "markdown_table_code",
            "markdown_html_table",
            "markdown_borderless_table",
            "html_boilerplate_table",
            "csv_table",
            "xlsx_table",
            "xlsx_worksheet_image",
            "plain_text_blocks",
        ],
        "entries": [manifest_entry(root, item) for item in prepared],
    }
    (manifests_dir / "agentx_ingestion_eval_manifest.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    rows_path = manifests_dir / "agentx_ingestion_eval_manifest.jsonl"
    rows_path.write_text(
        "\n".join(json.dumps(entry, ensure_ascii=False) for entry in payload["entries"]) + "\n",
        encoding="utf-8",
    )
    readme = root / "README.md"
    readme.write_text(
        "\n".join(
            [
                "# AgentX Ingestion Eval Dataset",
                "",
                "Generated by `scripts/prepare_agentx_ingestion_eval_dataset.py`.",
                "",
                "Use the manifest at `manifests/agentx_ingestion_eval_manifest.json` as the source of truth.",
                "",
                "The public OmniDocBench subset is sampled from Hugging Face and converted to one-page PDFs so it can run through the AgentX PDF ingestion pipeline.",
                "",
                "Large optional datasets such as DocLayNet, PubTables-1M, and SROIE are referenced in the manifest but not downloaded by default.",
                "",
            ]
        ),
        encoding="utf-8",
    )


def manifest_entry(root: Path, item: PreparedFile) -> dict[str, Any]:
    metadata = dict(item.metadata or {})
    return {
        "case_id": item.case_id,
        "dataset": item.dataset,
        "path": str(item.path.relative_to(root)),
        "content_type": item.content_type,
        "focus": item.focus,
        "source_url": item.source_url,
        "annotation_path": str(item.annotation_path.relative_to(root)) if item.annotation_path else None,
        "sha256": sha256_file(item.path),
        "size_bytes": item.path.stat().st_size,
        "metadata": metadata,
    }


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def has_category(item: dict[str, Any], category: str) -> bool:
    return any(det.get("category_type") == category for det in item.get("layout_dets") or [])


def page_attr(item: dict[str, Any], key: str) -> Any:
    return ((item.get("page_info") or {}).get("page_attribute") or {}).get(key)


def category_counts(item: dict[str, Any]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for det in item.get("layout_dets") or []:
        category = str(det.get("category_type") or "unknown")
        counts[category] = counts.get(category, 0) + 1
    return dict(sorted(counts.items()))


def omnidoc_focus(item: dict[str, Any]) -> list[str]:
    counts = category_counts(item)
    attrs = (item.get("page_info") or {}).get("page_attribute") or {}
    focus = ["pdf", "omnidocbench", "layout_annotations"]
    for category in ("table", "figure", "equation_isolated", "header", "footer", "title"):
        if counts.get(category, 0) > 0:
            focus.append(category)
    layout = attrs.get("layout")
    if layout:
        focus.append(str(layout))
    language = attrs.get("language")
    if language:
        focus.append(str(language))
    data_source = attrs.get("data_source")
    if data_source:
        focus.append(str(data_source))
    return list(dict.fromkeys(focus))


if __name__ == "__main__":
    main()
