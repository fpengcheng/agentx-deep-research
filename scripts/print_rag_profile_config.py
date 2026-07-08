"""Print the effective configuration for a RAG profile."""

from __future__ import annotations

import argparse
import json
from typing import Any

from open_deep_research.configuration import Configuration

DEFAULT_KEYS = [
    "rag_profile",
    "enable_dag_research_planning",
    "enable_fulltext_ingestion",
    "enable_chunk_level_evidence",
    "enable_structured_document_blocks",
    "enable_html_parser_ensemble",
    "enable_pdf_parser_router",
    "enable_grobid_parser",
    "grobid_server_url",
    "enable_marker_parser",
    "marker_command",
    "pdf_max_pages",
    "pdf_max_bytes",
    "pdf_enable_ocr",
    "enable_ingestion_quality_trace",
    "enable_adaptive_evidence_chunker",
    "enable_parent_child_chunks",
    "enable_sentence_window_metadata",
    "enable_table_aware_chunking",
    "enable_hybrid_retrieval",
    "retrieval_ranking_profile",
    "enable_retrieval_ablation_trace",
    "disable_embedding_when_mock",
    "enable_compression_funnel_trace",
    "enable_source_gate_explain",
    "enable_coverage_aware_compression",
    "enable_claim_evidence_outline",
    "enable_claim_bound_writer",
    "enable_claim_outline_trace",
    "enable_citation_render_trace",
    "enable_claim_level_verifier",
    "enable_claim_level_gap_repair",
    "enable_llm_claim_extractor",
    "enable_verifier_before_after_metrics",
    "max_claims_to_repair",
    "max_searches_per_claim",
    "max_iterative_retrieval_rounds",
    "red_blue_enabled",
    "red_blue_mode",
    "red_blue_enable_active_search",
    "red_blue_enable_iterative_retrieval",
    "red_blue_active_search_write_back",
    "final_report_context_budget",
    "final_report_timeout_seconds",
]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--profile",
        default="dag_fulltext_claim_bound_verified",
        help="RAG profile name to expand.",
    )
    parser.add_argument(
        "--key",
        action="append",
        dest="keys",
        help="Specific config key to print. Can be passed multiple times.",
    )
    parser.add_argument(
        "--all",
        action="store_true",
        help="Print all Configuration fields instead of the v3 RAG key subset.",
    )
    return parser.parse_args()


def _jsonable(value: Any) -> Any:
    if hasattr(value, "value"):
        return value.value
    return value


def main() -> None:
    args = parse_args()
    configuration = Configuration.from_runnable_config(
        {"configurable": {"rag_profile": args.profile}}
    )
    keys = list(configuration.model_fields) if args.all else (args.keys or DEFAULT_KEYS)
    payload = {
        key: _jsonable(getattr(configuration, key))
        for key in keys
        if hasattr(configuration, key)
    }
    print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
