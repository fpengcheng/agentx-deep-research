#!/usr/bin/env python3
"""Run AgentX ingestion quality checks over the prepared fixture manifest."""

from __future__ import annotations

import argparse
import html
import json
import os
import re
import shutil
import sys
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path

from open_deep_research.evidence import EvidenceStore
from open_deep_research.ingestion.chunker import AdaptiveChunkConfig, AdaptiveEvidenceChunker
from open_deep_research.ingestion.document_pipeline import DocumentIngestionPipeline
from open_deep_research.ingestion.media_enhancer import MockMediaEnhancer, VlmMediaEnhancer
from open_deep_research.retrieval.providers.base import SearchResultCandidate
from open_deep_research.vlm import build_vision_model_provider


@dataclass
class CaseMetrics:
    case_id: str
    path: str
    content_type: str
    status: str
    error: str | None
    document_id: str | None
    parser_version: str | None
    block_count: int
    table_block_count: int
    image_block_count: int
    equation_block_count: int
    chunk_count: int
    table_chunk_count: int
    image_chunk_count: int
    equation_chunk_count: int
    position_chunk_count: int
    media_chunk_count: int
    oversized_chunk_count: int
    vlm_enabled: bool
    vlm_event_count: int
    vlm_success_count: int
    vlm_skipped_count: int
    vlm_failed_count: int
    vlm_skip_reasons: list[str]
    vlm_provider: str | None
    is_pdf: bool
    pdf_deepdoc_selected: bool
    pdf_fallback_used: bool
    text_retrieval_query_count: int
    text_retrieval_hit_count: int
    table_retrieval_query_count: int
    table_retrieval_hit_count: int
    image_retrieval_query_count: int
    image_retrieval_hit_count: int
    equation_retrieval_query_count: int
    equation_retrieval_hit_count: int
    media_description_retrieval_query_count: int
    media_description_retrieval_hit_count: int
    resolvable_chunk_count: int
    unresolved_chunk_count: int
    trace_required_chunk_count: int
    page_trace_chunk_count: int
    media_artifact_resolvable_count: int
    media_artifact_missing_count: int
    table_block_without_chunk_count: int
    image_block_without_chunk_count: int
    equation_block_without_chunk_count: int
    focus: list[str]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--manifest",
        default="data/agentx_ingestion_eval/manifests/agentx_ingestion_eval_manifest.json",
        help="Prepared ingestion eval manifest.",
    )
    parser.add_argument(
        "--output-dir",
        default="data/agentx_ingestion_eval/runs/latest",
        help="Directory for eval evidence DB and report JSON.",
    )
    parser.add_argument("--limit", type=int, default=0, help="Optional max number of cases.")
    parser.add_argument("--offset", type=int, default=0, help="Skip this many selected cases before running.")
    parser.add_argument("--shard-count", type=int, default=1, help="Run one shard out of N selected cases.")
    parser.add_argument("--shard-index", type=int, default=0, help="Zero-based shard index to run.")
    parser.add_argument(
        "--focus",
        action="append",
        default=[],
        help="Only run cases containing this focus tag. Can be repeated.",
    )
    parser.add_argument(
        "--dataset",
        action="append",
        default=[],
        help="Only run cases from this dataset. Can be repeated.",
    )
    parser.add_argument(
        "--keep-output",
        action="store_true",
        help="Do not clear the output directory before running.",
    )
    parser.add_argument(
        "--disable-deepdoc",
        action="store_true",
        help="Disable optional DeepDoc PDF parsing for a fallback-only local smoke run.",
    )
    parser.add_argument(
        "--enable-vlm",
        action="store_true",
        help="Enable media enhancement for table/image blocks.",
    )
    parser.add_argument(
        "--mock-vlm",
        action="store_true",
        help="Use deterministic mock VLM enhancement instead of an external API.",
    )
    parser.add_argument("--vlm-provider", default="qwen3vl_flash", help="VLM provider/profile name.")
    parser.add_argument("--vlm-model", default="", help="Optional VLM model id override.")
    parser.add_argument("--vlm-base-url", default=None, help="Optional VLM provider base URL.")
    parser.add_argument(
        "--env-file",
        default=None,
        help="Optional dotenv-style file to load before provider construction.",
    )
    parser.add_argument(
        "--vlm-api-key-env",
        default="DASHSCOPE_API_KEY",
        help="Environment variable containing the VLM API key.",
    )
    parser.add_argument(
        "--vlm-timeout-seconds",
        type=int,
        default=60,
        help="VLM provider request timeout.",
    )
    parser.add_argument("--vlm-temperature", type=float, default=0.1, help="VLM sampling temperature.")
    parser.add_argument("--vlm-max-tokens", type=int, default=1024, help="VLM max output tokens.")
    parser.add_argument(
        "--vlm-max-media",
        type=int,
        default=20,
        help="Maximum media blocks to enhance per document.",
    )
    parser.add_argument(
        "--fail-on-fallback",
        action="store_true",
        help="Exit non-zero when any PDF falls back away from DeepDoc.",
    )
    parser.add_argument(
        "--fail-on-retrieval-miss",
        action="store_true",
        help="Exit non-zero when any retrieval probe misses its source chunks.",
    )
    parser.add_argument(
        "--fail-on-missing-media-artifact",
        action="store_true",
        help="Exit non-zero when chunk metadata references missing media artifacts.",
    )
    parser.add_argument(
        "--fail-on-media-chunk-mismatch",
        action="store_true",
        help="Exit non-zero when parsed table/image blocks are not preserved as table/image chunks.",
    )
    parser.add_argument(
        "--fail-on-vlm-failure",
        action="store_true",
        help="Exit non-zero when VLM enhancement has failed events.",
    )
    args = parser.parse_args()

    manifest_path = Path(args.manifest)
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    root = Path(manifest.get("root") or manifest_path.parents[1])
    output_dir = Path(args.output_dir)
    if output_dir.exists() and not args.keep_output:
        shutil.rmtree(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    if args.env_file:
        load_env_file(Path(args.env_file))

    store = EvidenceStore(str(output_dir / "evidence.db"))
    media_enhancer = build_media_enhancer(args)
    pipeline = DocumentIngestionPipeline(
        artifact_dir=output_dir / "artifacts",
        enable_deepdoc_parser=not args.disable_deepdoc,
        enable_vlm_media_enhancement=args.enable_vlm or args.mock_vlm,
        media_enhancer=media_enhancer,
        chunker=AdaptiveEvidenceChunker(
            AdaptiveChunkConfig(
                enable_parent_child_chunks=True,
                enable_table_aware_chunking=True,
                enable_media_context=True,
                enable_position_propagation=True,
            )
        ),
    )

    entries = select_entries(
        manifest.get("entries") or [],
        focus_tags=set(args.focus),
        datasets=set(args.dataset),
    )
    entries = select_entry_window(
        entries,
        offset=args.offset,
        shard_count=args.shard_count,
        shard_index=args.shard_index,
    )
    if args.limit and args.limit > 0:
        entries = entries[: args.limit]

    metrics = []
    for entry in entries:
        metrics.append(run_case(root=root, entry=entry, pipeline=pipeline, store=store))

    summary = summarize(metrics)
    report = {
        "schema_version": "agentx-ingestion-eval-report-v1",
        "generated_at": datetime.now(UTC).isoformat(),
        "manifest": str(manifest_path),
        "output_dir": str(output_dir),
        "summary": summary,
        "cases": [asdict(item) for item in metrics],
    }
    report_path = output_dir / "ingestion_eval_report.json"
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    print(f"Report: {report_path}")
    failures = acceptance_failures(summary=summary, args=args)
    if failures:
        print(json.dumps({"acceptance_failures": failures}, ensure_ascii=False, indent=2))
        sys.exit(2)


def select_entries(entries: list[dict], *, focus_tags: set[str], datasets: set[str]) -> list[dict]:
    if not focus_tags and not datasets:
        return entries
    selected = []
    for entry in entries:
        if datasets and str(entry.get("dataset") or "") not in datasets:
            continue
        focus = {str(item) for item in entry.get("focus") or []}
        if not focus_tags or focus_tags <= focus:
            selected.append(entry)
    return selected


def select_entry_window(
    entries: list[dict],
    *,
    offset: int,
    shard_count: int,
    shard_index: int,
) -> list[dict]:
    if offset > 0:
        entries = entries[offset:]
    if shard_count <= 1:
        return entries
    if shard_index < 0 or shard_index >= shard_count:
        raise ValueError("shard-index must satisfy 0 <= shard-index < shard-count")
    return [entry for index, entry in enumerate(entries) if index % shard_count == shard_index]


def build_media_enhancer(args: argparse.Namespace):
    if args.mock_vlm:
        return MockMediaEnhancer()
    if not args.enable_vlm:
        return None
    return VlmMediaEnhancer(
        provider=build_vision_model_provider(
            provider=args.vlm_provider,
            model=args.vlm_model,
            base_url=args.vlm_base_url,
            api_key_env=args.vlm_api_key_env,
            timeout_seconds=args.vlm_timeout_seconds,
            temperature=args.vlm_temperature,
            max_tokens=args.vlm_max_tokens,
        ),
        max_media_blocks=args.vlm_max_media,
    )


def load_env_file(path: Path) -> None:
    if not path.exists():
        raise FileNotFoundError(f"env file not found: {path}")
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip("\"'")
        if not key or key in os.environ:
            continue
        os.environ[key] = value


def run_case(
    *,
    root: Path,
    entry: dict,
    pipeline: DocumentIngestionPipeline,
    store: EvidenceStore,
) -> CaseMetrics:
    case_id = str(entry.get("case_id") or Path(str(entry.get("path") or "")).stem)
    relative_path = Path(str(entry.get("path") or ""))
    local_path = relative_path if relative_path.is_absolute() else root / relative_path
    content_type = str(entry.get("content_type") or "application/octet-stream")
    focus = [str(item) for item in entry.get("focus") or []]

    candidate = SearchResultCandidate(
        title=case_id,
        url=f"file://{local_path}",
        provider="agentx_ingestion_eval",
        metadata={"content_type": content_type, "case_id": case_id, "focus": focus},
    )
    if not local_path.exists():
        return CaseMetrics(
            case_id=case_id,
            path=str(local_path),
            content_type=content_type,
            status="missing_file",
            error="missing_file",
            document_id=None,
            parser_version=None,
            block_count=0,
            table_block_count=0,
            image_block_count=0,
            equation_block_count=0,
            chunk_count=0,
            table_chunk_count=0,
            image_chunk_count=0,
            equation_chunk_count=0,
            position_chunk_count=0,
            media_chunk_count=0,
            oversized_chunk_count=0,
            vlm_enabled=False,
            vlm_event_count=0,
            vlm_success_count=0,
            vlm_skipped_count=0,
            vlm_failed_count=0,
            vlm_skip_reasons=[],
            vlm_provider=None,
            is_pdf=content_type == "application/pdf",
            pdf_deepdoc_selected=False,
            pdf_fallback_used=False,
            text_retrieval_query_count=0,
            text_retrieval_hit_count=0,
            table_retrieval_query_count=0,
            table_retrieval_hit_count=0,
            image_retrieval_query_count=0,
            image_retrieval_hit_count=0,
            equation_retrieval_query_count=0,
            equation_retrieval_hit_count=0,
            media_description_retrieval_query_count=0,
            media_description_retrieval_hit_count=0,
            resolvable_chunk_count=0,
            unresolved_chunk_count=0,
            trace_required_chunk_count=0,
            page_trace_chunk_count=0,
            media_artifact_resolvable_count=0,
            media_artifact_missing_count=0,
            table_block_without_chunk_count=0,
            image_block_without_chunk_count=0,
            equation_block_without_chunk_count=0,
            focus=focus,
        )

    result = pipeline.ingest_local_file(
        candidate,
        local_path=local_path,
        content_type=content_type,
        store=store,
        source_family="local",
    )
    if result.error or result.document is None:
        return CaseMetrics(
            case_id=case_id,
            path=str(local_path),
            content_type=content_type,
            status="failed",
            error=result.error,
            document_id=None,
            parser_version=None,
            block_count=0,
            table_block_count=0,
            image_block_count=0,
            equation_block_count=0,
            chunk_count=0,
            table_chunk_count=0,
            image_chunk_count=0,
            equation_chunk_count=0,
            position_chunk_count=0,
            media_chunk_count=0,
            oversized_chunk_count=0,
            vlm_enabled=False,
            vlm_event_count=0,
            vlm_success_count=0,
            vlm_skipped_count=0,
            vlm_failed_count=0,
            vlm_skip_reasons=[],
            vlm_provider=None,
            is_pdf=content_type == "application/pdf",
            pdf_deepdoc_selected=False,
            pdf_fallback_used=False,
            text_retrieval_query_count=0,
            text_retrieval_hit_count=0,
            table_retrieval_query_count=0,
            table_retrieval_hit_count=0,
            image_retrieval_query_count=0,
            image_retrieval_hit_count=0,
            equation_retrieval_query_count=0,
            equation_retrieval_hit_count=0,
            media_description_retrieval_query_count=0,
            media_description_retrieval_hit_count=0,
            resolvable_chunk_count=0,
            unresolved_chunk_count=0,
            trace_required_chunk_count=0,
            page_trace_chunk_count=0,
            media_artifact_resolvable_count=0,
            media_artifact_missing_count=0,
            table_block_without_chunk_count=0,
            image_block_without_chunk_count=0,
            equation_block_without_chunk_count=0,
            focus=focus,
        )

    structured_blocks = result.document.metadata.get("structured_blocks") or []
    block_types = [str(block.get("block_type") or "") for block in structured_blocks if isinstance(block, dict)]
    vlm_metrics = media_enhancement_metrics(result.document.metadata.get("media_enhancement_trace"))
    pdf_trace = result.document.metadata.get("pdf_parse_trace") or {}
    chunks = result.chunks
    table_block_count = sum(1 for block_type in block_types if block_type == "table")
    image_block_count = sum(1 for block_type in block_types if block_type == "image")
    equation_block_count = sum(1 for block_type in block_types if block_type == "equation")
    table_chunk_count = sum(1 for chunk in chunks if int(chunk.metadata.get("table_count") or 0) > 0)
    image_chunk_count = sum(1 for chunk in chunks if int(chunk.metadata.get("image_count") or 0) > 0)
    equation_chunk_count = sum(1 for chunk in chunks if int(chunk.metadata.get("equation_count") or 0) > 0)
    retrieval_metrics = retrieval_and_trace_metrics(
        store=store,
        chunks=chunks,
        document_id=result.document.document_id,
    )
    return CaseMetrics(
        case_id=case_id,
        path=str(local_path),
        content_type=content_type,
        status="success",
        error=None,
        document_id=result.document.document_id,
        parser_version=result.document.parser_version,
        block_count=len(structured_blocks),
        table_block_count=table_block_count,
        image_block_count=image_block_count,
        equation_block_count=equation_block_count,
        chunk_count=len(chunks),
        table_chunk_count=table_chunk_count,
        image_chunk_count=image_chunk_count,
        equation_chunk_count=equation_chunk_count,
        position_chunk_count=sum(1 for chunk in chunks if chunk.metadata.get("positions")),
        media_chunk_count=sum(1 for chunk in chunks if chunk.metadata.get("media_refs")),
        oversized_chunk_count=sum(1 for chunk in chunks if chunk.token_count > 2200),
        vlm_enabled=vlm_metrics["enabled"],
        vlm_event_count=vlm_metrics["event_count"],
        vlm_success_count=vlm_metrics["success_count"],
        vlm_skipped_count=vlm_metrics["skipped_count"],
        vlm_failed_count=vlm_metrics["failed_count"],
        vlm_skip_reasons=vlm_metrics["skip_reasons"],
        vlm_provider=vlm_metrics["provider"],
        is_pdf=content_type == "application/pdf",
        pdf_deepdoc_selected=result.document.parser_version == "agentx-deepdoc-v1",
        pdf_fallback_used=bool(pdf_trace.get("fallback_used")),
        text_retrieval_query_count=retrieval_metrics["text_query_count"],
        text_retrieval_hit_count=retrieval_metrics["text_hit_count"],
        table_retrieval_query_count=retrieval_metrics["table_query_count"],
        table_retrieval_hit_count=retrieval_metrics["table_hit_count"],
        image_retrieval_query_count=retrieval_metrics["image_query_count"],
        image_retrieval_hit_count=retrieval_metrics["image_hit_count"],
        equation_retrieval_query_count=retrieval_metrics["equation_query_count"],
        equation_retrieval_hit_count=retrieval_metrics["equation_hit_count"],
        media_description_retrieval_query_count=retrieval_metrics[
            "media_description_query_count"
        ],
        media_description_retrieval_hit_count=retrieval_metrics[
            "media_description_hit_count"
        ],
        resolvable_chunk_count=retrieval_metrics["resolvable_chunk_count"],
        unresolved_chunk_count=retrieval_metrics["unresolved_chunk_count"],
        trace_required_chunk_count=retrieval_metrics["trace_required_chunk_count"],
        page_trace_chunk_count=retrieval_metrics["page_trace_chunk_count"],
        media_artifact_resolvable_count=retrieval_metrics[
            "media_artifact_resolvable_count"
        ],
        media_artifact_missing_count=retrieval_metrics["media_artifact_missing_count"],
        table_block_without_chunk_count=max(0, table_block_count - table_chunk_count),
        image_block_without_chunk_count=max(0, image_block_count - image_chunk_count),
        equation_block_without_chunk_count=(
            1 if equation_block_count > 0 and equation_chunk_count <= 0 else 0
        ),
        focus=focus,
    )


def media_enhancement_metrics(trace: object) -> dict:
    if not isinstance(trace, dict):
        return {
            "enabled": False,
            "event_count": 0,
            "success_count": 0,
            "skipped_count": 0,
            "failed_count": 0,
            "skip_reasons": [],
            "provider": None,
        }
    events = [event for event in trace.get("events") or [] if isinstance(event, dict)]
    skipped = [event for event in events if event.get("status") == "skipped"]
    failed = [event for event in events if event.get("status") == "failed"]
    reasons = sorted(
        {
            str(event.get("reason"))
            for event in [*skipped, *failed]
            if event.get("reason")
        }
    )
    return {
        "enabled": bool(trace.get("enabled")),
        "event_count": int(trace.get("event_count") or len(events)),
        "success_count": int(
            trace.get("success_count")
            if trace.get("success_count") is not None
            else sum(1 for event in events if event.get("status") == "success")
        ),
        "skipped_count": len(skipped),
        "failed_count": len(failed),
        "skip_reasons": reasons,
        "provider": str(trace.get("provider")) if trace.get("provider") else None,
    }


def retrieval_and_trace_metrics(
    *,
    store: EvidenceStore,
    chunks: list,
    document_id: str,
) -> dict[str, int]:
    chunk_ids = {chunk.chunk_id for chunk in chunks}
    text_queries = [_retrieval_probe_query(chunk.text) for chunk in chunks[:1]]
    table_queries = [
        _retrieval_probe_query(chunk.text)
        for chunk in chunks
        if int(chunk.metadata.get("table_count") or 0) > 0
    ]
    image_queries = [
        _retrieval_probe_query(chunk.text)
        for chunk in chunks
        if int(chunk.metadata.get("image_count") or 0) > 0
    ]
    equation_queries = [
        _retrieval_probe_query(chunk.text)
        for chunk in chunks
        if int(chunk.metadata.get("equation_count") or 0) > 0
    ]
    media_description_queries = [
        _retrieval_probe_query(" ".join(chunk.metadata.get("media_descriptions") or []))
        for chunk in chunks
        if chunk.metadata.get("media_descriptions")
    ]
    text_queries = [query for query in text_queries if query]
    table_queries = [query for query in table_queries if query]
    image_queries = [query for query in image_queries if query]
    equation_queries = [query for query in equation_queries if query]
    media_description_queries = [query for query in media_description_queries if query]

    document = store.get_document(document_id)
    resolvable_chunk_count = 0
    unresolved_chunk_count = 0
    trace_required_chunk_count = 0
    page_trace_chunk_count = 0
    media_artifact_resolvable_count = 0
    media_artifact_missing_count = 0
    for chunk in chunks:
        stored_chunk = store.get_chunk(chunk.chunk_id)
        trace_required = chunk.metadata.get("chunk_level") != "parent"
        if trace_required:
            trace_required_chunk_count += 1
            if document is not None and stored_chunk is not None and chunk.metadata.get("block_ids"):
                resolvable_chunk_count += 1
            else:
                unresolved_chunk_count += 1
        if chunk.metadata.get("positions") or chunk.metadata.get("page_range") or chunk.page_num is not None:
            page_trace_chunk_count += 1
        for artifact_path in chunk.metadata.get("media_artifact_paths") or []:
            if Path(str(artifact_path)).exists():
                media_artifact_resolvable_count += 1
            else:
                media_artifact_missing_count += 1

    return {
        "text_query_count": len(text_queries),
        "text_hit_count": _retrieval_hit_count(store, text_queries, chunk_ids),
        "table_query_count": len(table_queries),
        "table_hit_count": _retrieval_hit_count(store, table_queries, chunk_ids),
        "image_query_count": len(image_queries),
        "image_hit_count": _retrieval_hit_count(store, image_queries, chunk_ids),
        "equation_query_count": len(equation_queries),
        "equation_hit_count": _retrieval_hit_count(store, equation_queries, chunk_ids),
        "media_description_query_count": len(media_description_queries),
        "media_description_hit_count": _retrieval_hit_count(
            store,
            media_description_queries,
            chunk_ids,
        ),
        "resolvable_chunk_count": resolvable_chunk_count,
        "unresolved_chunk_count": unresolved_chunk_count,
        "trace_required_chunk_count": trace_required_chunk_count,
        "page_trace_chunk_count": page_trace_chunk_count,
        "media_artifact_resolvable_count": media_artifact_resolvable_count,
        "media_artifact_missing_count": media_artifact_missing_count,
    }


def _retrieval_probe_query(text: str) -> str:
    cleaned = html.unescape(re.sub(r"<[^>]+>", " ", text or ""))
    raw_tokens = re.findall(
        r"[A-Za-z0-9_.-]*[\u4e00-\u9fff][\u4e00-\u9fffA-Za-z0-9_.-]*|"
        r"[A-Za-z][A-Za-z0-9_-]{3,}|\d{3,}",
        cleaned,
        flags=re.UNICODE,
    )
    tokens: list[str] = []
    seen: set[str] = set()
    for raw_token in raw_tokens:
        token = raw_token.lower().strip("._-")
        if not token or token in _RETRIEVAL_PROBE_STOPWORDS:
            continue
        if len(token) < 4 and not re.search(r"[\u4e00-\u9fff]", token):
            continue
        if token in seen:
            continue
        seen.add(token)
        tokens.append(token)
        if len(tokens) >= 8:
            break
    return " ".join(tokens[:6])


_RETRIEVAL_PROBE_STOPWORDS = {
    "abstract",
    "article",
    "caption",
    "chapter",
    "contents",
    "copyright",
    "date",
    "figure",
    "footer",
    "header",
    "image",
    "journal",
    "page",
    "paper",
    "ref",
    "refs",
    "table",
    "that",
    "their",
    "there",
    "these",
    "this",
    "with",
}


def _retrieval_hit_count(
    store: EvidenceStore,
    queries: list[str],
    expected_chunk_ids: set[str],
) -> int:
    hits = 0
    for query in queries:
        matches = store.search_chunks_fts(query, limit=20)
        matched_ids = {
            match["chunk"].chunk_id
            for match in matches
            if isinstance(match, dict) and match.get("chunk")
        }
        if matched_ids & expected_chunk_ids:
            hits += 1
    return hits


def summarize(metrics: list[CaseMetrics]) -> dict:
    total = len(metrics)
    successes = [item for item in metrics if item.status == "success"]
    return {
        "case_count": total,
        "success_count": len(successes),
        "failure_count": total - len(successes),
        "table_block_count": sum(item.table_block_count for item in metrics),
        "image_block_count": sum(item.image_block_count for item in metrics),
        "equation_block_count": sum(item.equation_block_count for item in metrics),
        "chunk_count": sum(item.chunk_count for item in metrics),
        "table_chunk_count": sum(item.table_chunk_count for item in metrics),
        "image_chunk_count": sum(item.image_chunk_count for item in metrics),
        "equation_chunk_count": sum(item.equation_chunk_count for item in metrics),
        "position_chunk_count": sum(item.position_chunk_count for item in metrics),
        "media_chunk_count": sum(item.media_chunk_count for item in metrics),
        "oversized_chunk_count": sum(item.oversized_chunk_count for item in metrics),
        "vlm_enabled_case_count": sum(1 for item in metrics if item.vlm_enabled),
        "vlm_event_count": sum(item.vlm_event_count for item in metrics),
        "vlm_success_count": sum(item.vlm_success_count for item in metrics),
        "vlm_skipped_count": sum(item.vlm_skipped_count for item in metrics),
        "vlm_failed_count": sum(item.vlm_failed_count for item in metrics),
        "vlm_skip_reasons": sorted(
            {reason for item in metrics for reason in item.vlm_skip_reasons}
        ),
        "pdf_case_count": sum(1 for item in metrics if item.is_pdf),
        "pdf_deepdoc_selected_count": sum(
            1 for item in metrics if item.is_pdf and item.pdf_deepdoc_selected
        ),
        "pdf_fallback_count": sum(1 for item in metrics if item.is_pdf and item.pdf_fallback_used),
        "text_retrieval_query_count": sum(item.text_retrieval_query_count for item in metrics),
        "text_retrieval_hit_count": sum(item.text_retrieval_hit_count for item in metrics),
        "table_retrieval_query_count": sum(item.table_retrieval_query_count for item in metrics),
        "table_retrieval_hit_count": sum(item.table_retrieval_hit_count for item in metrics),
        "image_retrieval_query_count": sum(item.image_retrieval_query_count for item in metrics),
        "image_retrieval_hit_count": sum(item.image_retrieval_hit_count for item in metrics),
        "equation_retrieval_query_count": sum(
            item.equation_retrieval_query_count for item in metrics
        ),
        "equation_retrieval_hit_count": sum(
            item.equation_retrieval_hit_count for item in metrics
        ),
        "media_description_retrieval_query_count": sum(
            item.media_description_retrieval_query_count for item in metrics
        ),
        "media_description_retrieval_hit_count": sum(
            item.media_description_retrieval_hit_count for item in metrics
        ),
        "resolvable_chunk_count": sum(item.resolvable_chunk_count for item in metrics),
        "unresolved_chunk_count": sum(item.unresolved_chunk_count for item in metrics),
        "trace_required_chunk_count": sum(item.trace_required_chunk_count for item in metrics),
        "page_trace_chunk_count": sum(item.page_trace_chunk_count for item in metrics),
        "media_artifact_resolvable_count": sum(
            item.media_artifact_resolvable_count for item in metrics
        ),
        "media_artifact_missing_count": sum(
            item.media_artifact_missing_count for item in metrics
        ),
        "table_block_without_chunk_count": sum(
            item.table_block_without_chunk_count for item in metrics
        ),
        "image_block_without_chunk_count": sum(
            item.image_block_without_chunk_count for item in metrics
        ),
        "equation_block_without_chunk_count": sum(
            item.equation_block_without_chunk_count for item in metrics
        ),
    }


def acceptance_failures(*, summary: dict, args: argparse.Namespace) -> list[str]:
    failures: list[str] = []
    if args.fail_on_fallback and int(summary.get("pdf_fallback_count") or 0) > 0:
        failures.append("pdf_fallback_count")
    if args.fail_on_retrieval_miss:
        for prefix in ("text", "table", "image", "equation", "media_description"):
            query_count = int(summary.get(f"{prefix}_retrieval_query_count") or 0)
            hit_count = int(summary.get(f"{prefix}_retrieval_hit_count") or 0)
            if hit_count < query_count:
                failures.append(f"{prefix}_retrieval_miss")
        if int(summary.get("unresolved_chunk_count") or 0) > 0:
            failures.append("unresolved_chunk_count")
    if args.fail_on_missing_media_artifact and int(summary.get("media_artifact_missing_count") or 0) > 0:
        failures.append("media_artifact_missing_count")
    if args.fail_on_media_chunk_mismatch:
        if int(summary.get("table_block_without_chunk_count") or 0) > 0:
            failures.append("table_block_without_chunk_count")
        if int(summary.get("image_block_without_chunk_count") or 0) > 0:
            failures.append("image_block_without_chunk_count")
        if int(summary.get("equation_block_without_chunk_count") or 0) > 0:
            failures.append("equation_block_without_chunk_count")
    if args.fail_on_vlm_failure and int(summary.get("vlm_failed_count") or 0) > 0:
        failures.append("vlm_failed_count")
    return failures


if __name__ == "__main__":
    main()
