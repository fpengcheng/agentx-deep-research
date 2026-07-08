"""Configuration management for the Open Deep Research system."""

import os
from enum import Enum
from typing import Any, get_args, get_origin

from langchain_core.runnables import RunnableConfig
from pydantic import BaseModel, ConfigDict
from pydantic import Field as PydanticField

CONFIG_KEY_ALIASES: dict[str, list[str]] = {
    "evidence_store_path": ["evidence_db_path"],
    "embedding_provider": ["evidence_embedding_mode", "embedding_mode"],
    "chunking_method": ["default_method"],
    "enable_title_hierarchy_chunking": ["enable_title_detection"],
    "enable_parent_child_chunks": ["enable_parent_child"],
    "enable_retrieval_trace": ["enable_retrieval_ablation_trace"],
    "enable_retrieval_ablation_trace": ["enable_retrieval_trace"],
    "final_report_max_tokens": ["final_report_model_max_tokens"],
    "final_report_model_max_tokens": ["final_report_max_tokens"],
}

ENV_KEY_ALIASES: dict[str, list[str]] = {
    "evidence_store_path": ["EVIDENCE_DB_PATH"],
    "embedding_provider": ["EMBEDDING_MODE"],
    "embedding_api_key": ["DASHSCOPE_API_KEY"],
    "llm_reranker_api_key": ["DASHSCOPE_API_KEY"],
    "vlm_provider": ["VISION_DEFAULT", "VLM_PROVIDER"],
    "vlm_model": ["DASHSCOPE_VLM_MODEL", "QWEN_VL_MODEL"],
    "vlm_base_url": ["DASHSCOPE_BASE_URL"],
    "vlm_api_key_env": ["VLM_API_KEY_ENV"],
    "vlm_temperature": ["VLM_TEMPERATURE"],
    "vlm_max_tokens": ["VLM_MAX_TOKENS"],
    "chunking_method": ["DEFAULT_METHOD"],
    "enable_title_hierarchy_chunking": ["ENABLE_TITLE_DETECTION"],
    "enable_parent_child_chunks": ["ENABLE_PARENT_CHILD"],
    "enable_retrieval_trace": ["ENABLE_RETRIEVAL_ABLATION_TRACE"],
    "enable_retrieval_ablation_trace": ["ENABLE_RETRIEVAL_TRACE"],
}

RAG_PROFILE_OVERRIDES: dict[str, dict[str, Any]] = {
    "baseline": {
        "enable_dag_research_planning": False,
    },
    "dag_snippet": {
        "enable_dag_research_planning": True,
    },
    "dag_fulltext": {
        "enable_dag_research_planning": True,
        "enable_fulltext_ingestion": True,
        "enable_chunk_level_evidence": True,
        "enable_hybrid_retrieval": True,
        "enable_structured_document_blocks": True,
        "enable_html_parser_ensemble": True,
        "enable_pdf_parser_router": True,
        "enable_deepdoc_parser": True,
        "enable_block_cleaning": True,
        "block_cleaning_mode": "strong",
        "enable_media_context": True,
        "enable_child_delimiter_split": True,
        "enable_position_propagation": True,
        "enable_vlm_media_enhancement": False,
        "enable_ingestion_quality_trace": True,
        "enable_adaptive_evidence_chunker": True,
        "enable_parent_child_chunks": True,
        "enable_sentence_window_metadata": True,
        "enable_table_aware_chunking": True,
        "enable_parent_expansion": True,
        "enable_section_context_expansion": True,
        "enable_table_visual_intent_boost": True,
        "retrieval_ranking_profile": "hybrid_with_reranker",
        "enable_llm_reranker": True,
        "enable_retrieval_ablation_trace": True,
        "disable_embedding_when_mock": True,
        "enable_compression_funnel_trace": True,
        "enable_source_gate_explain": True,
        "enable_coverage_aware_compression": True,
    },
    "dag_fulltext_claim_bound": {
        "enable_dag_research_planning": True,
        "enable_fulltext_ingestion": True,
        "enable_chunk_level_evidence": True,
        "enable_hybrid_retrieval": True,
        "enable_structured_document_blocks": True,
        "enable_html_parser_ensemble": True,
        "enable_pdf_parser_router": True,
        "enable_deepdoc_parser": True,
        "enable_block_cleaning": True,
        "block_cleaning_mode": "strong",
        "enable_media_context": True,
        "enable_child_delimiter_split": True,
        "enable_position_propagation": True,
        "enable_vlm_media_enhancement": False,
        "enable_ingestion_quality_trace": True,
        "enable_adaptive_evidence_chunker": True,
        "enable_parent_child_chunks": True,
        "enable_sentence_window_metadata": True,
        "enable_table_aware_chunking": True,
        "enable_parent_expansion": True,
        "enable_section_context_expansion": True,
        "enable_table_visual_intent_boost": True,
        "retrieval_ranking_profile": "hybrid_with_reranker",
        "enable_llm_reranker": True,
        "enable_retrieval_ablation_trace": True,
        "disable_embedding_when_mock": True,
        "enable_compression_funnel_trace": True,
        "enable_source_gate_explain": True,
        "enable_coverage_aware_compression": True,
        "enable_claim_evidence_outline": True,
        "enable_claim_bound_writer": True,
        "enable_claim_outline_trace": True,
        "enable_citation_render_trace": True,
    },
    "dag_fulltext_claim_bound_verified": {
        "enable_dag_research_planning": True,
        "enable_fulltext_ingestion": True,
        "enable_chunk_level_evidence": True,
        "enable_hybrid_retrieval": True,
        "enable_structured_document_blocks": True,
        "enable_html_parser_ensemble": True,
        "enable_pdf_parser_router": True,
        "enable_deepdoc_parser": True,
        "enable_block_cleaning": True,
        "block_cleaning_mode": "strong",
        "enable_media_context": True,
        "enable_child_delimiter_split": True,
        "enable_position_propagation": True,
        "enable_vlm_media_enhancement": False,
        "enable_ingestion_quality_trace": True,
        "enable_adaptive_evidence_chunker": True,
        "enable_parent_child_chunks": True,
        "enable_sentence_window_metadata": True,
        "enable_table_aware_chunking": True,
        "enable_parent_expansion": True,
        "enable_section_context_expansion": True,
        "enable_table_visual_intent_boost": True,
        "retrieval_ranking_profile": "auto",
        "enable_llm_reranker": True,
        "enable_retrieval_ablation_trace": True,
        "disable_embedding_when_mock": True,
        "enable_compression_funnel_trace": True,
        "enable_source_gate_explain": True,
        "enable_coverage_aware_compression": True,
        "enable_claim_evidence_outline": True,
        "enable_claim_bound_writer": True,
        "enable_claim_outline_trace": True,
        "enable_citation_render_trace": True,
        "enable_claim_level_verifier": True,
        "enable_claim_level_gap_repair": True,
        "enable_verifier_before_after_metrics": True,
        "red_blue_enabled": True,
        "red_blue_mode": "full",
        "red_blue_enable_active_search": True,
        "red_blue_enable_iterative_retrieval": True,
        "red_blue_active_search_write_back": True,
        "final_report_context_budget": 60000,
        "final_report_timeout_seconds": 300.0,
    },
}


def Field(
    *args: Any,
    optional: bool | None = None,
    metadata: dict[str, Any] | None = None,
    **kwargs: Any,
) -> Any:
    """Compatibility wrapper that maps deprecated Pydantic v1 kwargs to v2."""

    del optional
    json_schema_extra = kwargs.pop("json_schema_extra", None)
    if metadata is not None:
        json_schema_extra = {
            **(json_schema_extra or {}),
            **metadata,
        }
    if json_schema_extra is not None:
        kwargs["json_schema_extra"] = json_schema_extra
    return PydanticField(*args, **kwargs)


def _annotation_contains(annotation: Any, target: type) -> bool:
    """Check whether a field annotation directly or indirectly contains a target type."""

    if annotation is target:
        return True
    origin = get_origin(annotation)
    if origin is None:
        return False
    if origin is target:
        return True
    if origin is list and target is list:
        return True
    return any(_annotation_contains(arg, target) for arg in get_args(annotation))


def _field_is_list(annotation: Any) -> bool:
    """Return True when an annotation represents a list field."""

    origin = get_origin(annotation)
    if origin is list:
        return True
    return any(get_origin(arg) is list for arg in get_args(annotation))


def parse_bool(value: Any) -> bool | None:
    """Parse bool-like config values while preserving None."""

    if isinstance(value, bool):
        return value
    if value is None:
        return None
    normalized = str(value).strip().lower()
    if normalized in {"1", "true", "yes", "y", "on"}:
        return True
    if normalized in {"0", "false", "no", "n", "off"}:
        return False
    return None


def pick_config_value(
    configurable: dict[str, Any],
    key: str,
    *,
    env_keys: list[str] | None = None,
) -> Any:
    """Return a scalar config value with runnable-config priority over env."""

    for candidate_key in [key, *CONFIG_KEY_ALIASES.get(key, [])]:
        value = configurable.get(candidate_key)
        if value is not None:
            return value

    for env_key in env_keys or [key.upper()]:
        env_value = os.environ.get(env_key)
        if env_value is not None:
            return env_value

    return None


def pick_list_config_value(
    configurable: dict[str, Any],
    key: str,
    *,
    env_keys: list[str] | None = None,
) -> list[str] | None:
    """Return a list config value with runnable-config priority over env."""

    value = pick_config_value(configurable, key, env_keys=env_keys)
    if value is None:
        return None
    if isinstance(value, list):
        return value
    if isinstance(value, str):
        return [item.strip() for item in value.split(",") if item.strip()]
    return list(value)


def pick_bool_config_value(
    configurable: dict[str, Any],
    key: str,
    *,
    env_keys: list[str] | None = None,
) -> bool | None:
    """Return a bool config value with runnable-config priority over env."""

    value = pick_config_value(configurable, key, env_keys=env_keys)
    parsed = parse_bool(value)
    if parsed is not None:
        return parsed
    return value


class SearchAPI(Enum):
    """Enumeration of available search API providers."""
    
    ANTHROPIC = "anthropic"
    OPENAI = "openai"
    DUCKDUCKGO = "duckduckgo"
    TAVILY = "tavily"
    SERPER = "serper"
    NONE = "none"

class MCPConfig(BaseModel):
    """Configuration for Model Context Protocol (MCP) servers."""
    
    url: str | None = Field(
        default=None,
        optional=True,
    )
    """The URL of the MCP server"""
    tools: list[str] | None = Field(
        default=None,
        optional=True,
    )
    """The tools to make available to the LLM"""
    auth_required: bool | None = Field(
        default=False,
        optional=True,
    )
    """Whether the MCP server requires authentication"""

class Configuration(BaseModel):
    """Main configuration class for the Deep Research agent."""

    model_config = ConfigDict(arbitrary_types_allowed=True)
    
    # General Configuration
    max_structured_output_retries: int = Field(
        default=3,
        metadata={
            "x_oap_ui_config": {
                "type": "number",
                "default": 3,
                "min": 1,
                "max": 10,
                "description": "Maximum number of retries for structured output calls from models"
            }
        }
    )
    allow_clarification: bool = Field(
        default=True,
        metadata={
            "x_oap_ui_config": {
                "type": "boolean",
                "default": True,
                "description": "Whether to allow the researcher to ask the user clarifying questions before starting research"
            }
        }
    )
    max_concurrent_research_units: int = Field(
        default=5,
        metadata={
            "x_oap_ui_config": {
                "type": "slider",
                "default": 5,
                "min": 1,
                "max": 20,
                "step": 1,
                "description": "Maximum number of research units to run concurrently. This will allow the researcher to use multiple sub-agents to conduct research. Note: with more concurrency, you may run into rate limits."
            }
        }
    )
    rag_profile: str = Field(
        default="baseline",
        metadata={
            "x_oap_ui_config": {
                "type": "select",
                "default": "baseline",
                "description": "RAG evidence profile. Profiles expand into feature flags unless individual flags are explicitly configured.",
                "options": [
                    {"label": "Baseline", "value": "baseline"},
                    {"label": "DAG Snippet", "value": "dag_snippet"},
                    {"label": "DAG Fulltext", "value": "dag_fulltext"},
                    {
                        "label": "DAG Fulltext Claim Bound",
                        "value": "dag_fulltext_claim_bound",
                    },
                    {
                        "label": "DAG Fulltext Claim Bound Verified",
                        "value": "dag_fulltext_claim_bound_verified",
                    },
                ],
            }
        },
    )
    enable_fulltext_ingestion: bool = Field(
        default=False,
        metadata={
            "x_oap_ui_config": {
                "type": "boolean",
                "default": False,
                "description": "Whether DAG retrieval should fetch, parse, and chunk full documents instead of relying on search snippets.",
            }
        },
    )
    enable_chunk_level_evidence: bool = Field(
        default=False,
        metadata={
            "x_oap_ui_config": {
                "type": "boolean",
                "default": False,
                "description": "Whether DAG evidence should be represented as document-backed chunks.",
            }
        },
    )
    enable_hybrid_retrieval: bool = Field(
        default=False,
        metadata={
            "x_oap_ui_config": {
                "type": "boolean",
                "default": False,
                "description": "Whether chunk retrieval should combine FTS/BM25-style sparse search with persisted embedding similarity.",
            }
        },
    )
    enable_evidence_evaluator: bool = Field(
        default=False,
        metadata={
            "x_oap_ui_config": {
                "type": "boolean",
                "default": False,
                "description": "Whether to run optional evidence-quality judging for retrieved chunks.",
            }
        },
    )
    enable_evidence_sufficiency_judge: bool = Field(
        default=False,
        metadata={
            "x_oap_ui_config": {
                "type": "boolean",
                "default": False,
                "description": "Whether to judge task/claim evidence sufficiency before writing.",
            }
        },
    )
    enable_iterative_task_retrieval: bool = Field(
        default=False,
        metadata={
            "x_oap_ui_config": {
                "type": "boolean",
                "default": False,
                "description": "Whether full-text DAG tasks may run bounded query-repair retrieval rounds.",
            }
        },
    )
    enable_claim_evidence_outline: bool = Field(
        default=False,
        metadata={
            "x_oap_ui_config": {
                "type": "boolean",
                "default": False,
                "description": "Whether the final writer should first build a claim-evidence outline.",
            }
        },
    )
    enable_claim_bound_writer: bool = Field(
        default=False,
        metadata={
            "x_oap_ui_config": {
                "type": "boolean",
                "default": False,
                "description": "Whether final writing should be constrained to claim-level supported evidence.",
            }
        },
    )
    enable_claim_level_verifier: bool = Field(
        default=False,
        metadata={
            "x_oap_ui_config": {
                "type": "boolean",
                "default": False,
                "description": "Whether Red-Blue verification should bind claims to chunk-level evidence.",
            }
        },
    )
    enable_claim_level_gap_repair: bool = Field(
        default=False,
        metadata={
            "x_oap_ui_config": {
                "type": "boolean",
                "default": False,
                "description": "Whether unsupported claims can trigger targeted chunk-level retrieval repair.",
            }
        },
    )
    enable_rag_metrics_export: bool = Field(
        default=True,
        metadata={
            "x_oap_ui_config": {
                "type": "boolean",
                "default": True,
                "description": "Whether to export RAG evidence metrics when trace artifacts are available.",
            }
        },
    )
    enable_structured_document_blocks: bool = Field(
        default=False,
        metadata={
            "x_oap_ui_config": {
                "type": "boolean",
                "default": False,
                "description": "Whether full-text ingestion should preserve structured document blocks before cleaning and chunking.",
            }
        },
    )
    enable_adapter: bool = Field(
        default=False,
        metadata={
            "x_oap_ui_config": {
                "type": "boolean",
                "default": False,
                "description": "Whether ingestion should normalize parser outputs through ParserOutputAdapter before cleaning and chunking.",
            }
        },
    )
    parser_validation: bool = Field(
        default=True,
        metadata={
            "x_oap_ui_config": {
                "type": "boolean",
                "default": True,
                "description": "Whether ParserOutputAdapter should validate and prune malformed parser blocks.",
            }
        },
    )
    enable_html_parser_ensemble: bool = Field(
        default=False,
        metadata={
            "x_oap_ui_config": {
                "type": "boolean",
                "default": False,
                "description": "Whether HTML ingestion may use multiple parser strategies and choose the highest-quality parse.",
            }
        },
    )
    enable_pdf_parser_router: bool = Field(
        default=False,
        metadata={
            "x_oap_ui_config": {
                "type": "boolean",
                "default": False,
                "description": "Whether PDF ingestion should route between page/block parser strategies.",
            }
        },
    )
    enable_grobid_parser: bool = Field(
        default=False,
        metadata={
            "x_oap_ui_config": {
                "type": "boolean",
                "default": False,
                "description": "Whether PDF routing may try a configured GROBID parser before PyMuPDF fallback.",
            }
        },
    )
    grobid_server_url: str | None = Field(
        default=None,
        metadata={
            "x_oap_ui_config": {
                "type": "text",
                "default": "",
                "description": "Optional GROBID server URL for scientific PDF parsing.",
            }
        },
    )
    enable_marker_parser: bool = Field(
        default=False,
        metadata={
            "x_oap_ui_config": {
                "type": "boolean",
                "default": False,
                "description": "Whether PDF routing may try a configured Marker command for layout-rich PDFs.",
            }
        },
    )
    marker_command: str | None = Field(
        default=None,
        metadata={
            "x_oap_ui_config": {
                "type": "text",
                "default": "",
                "description": "Optional Marker command used by the PDF parser router.",
            }
        },
    )
    pdf_max_pages: int = Field(
        default=80,
        metadata={
            "x_oap_ui_config": {
                "type": "number",
                "default": 80,
                "description": "Maximum page budget warning threshold for PDF parser routing.",
            }
        },
    )
    pdf_max_bytes: int = Field(
        default=30_000_000,
        metadata={
            "x_oap_ui_config": {
                "type": "number",
                "default": 30_000_000,
                "description": "Maximum byte budget warning threshold for PDF parser routing.",
            }
        },
    )
    pdf_enable_ocr: bool = Field(
        default=False,
        metadata={
            "x_oap_ui_config": {
                "type": "boolean",
                "default": False,
                "description": "Whether PDF routing may use OCR-capable parsers when configured.",
            }
        },
    )
    enable_deepdoc_parser: bool = Field(
        default=False,
        metadata={
            "x_oap_ui_config": {
                "type": "boolean",
                "default": False,
                "description": "Whether strong PDF ingestion may use the local DeepDoc adapter before fallback parsers.",
            }
        },
    )
    enable_block_cleaning: bool = Field(
        default=False,
        metadata={
            "x_oap_ui_config": {
                "type": "boolean",
                "default": False,
                "description": "Whether parser blocks should pass through the strong block-level cleaning pipeline.",
            }
        },
    )
    block_cleaning_mode: str = Field(
        default="conservative",
        metadata={
            "x_oap_ui_config": {
                "type": "text",
                "default": "conservative",
                "description": "Block cleaning mode. Deep/Full profiles use strong.",
            }
        },
    )
    enable_media_context: bool = Field(
        default=False,
        metadata={
            "x_oap_ui_config": {
                "type": "boolean",
                "default": False,
                "description": "Whether table/image evidence chunks should attach neighboring text context.",
            }
        },
    )
    enable_child_delimiter_split: bool = Field(
        default=False,
        metadata={
            "x_oap_ui_config": {
                "type": "boolean",
                "default": False,
                "description": "Whether adaptive chunking should split oversized child blocks by structural delimiters.",
            }
        },
    )
    enable_position_propagation: bool = Field(
        default=False,
        metadata={
            "x_oap_ui_config": {
                "type": "boolean",
                "default": False,
                "description": "Whether PDF/page position metadata should propagate from blocks to child and parent chunks.",
            }
        },
    )
    enable_vlm_media_enhancement: bool = Field(
        default=False,
        metadata={
            "x_oap_ui_config": {
                "type": "boolean",
                "default": False,
                "description": "Whether media evidence may call an external vision model. Tests should mock this path.",
            }
        },
    )
    vlm_provider: str = Field(
        default="qwen3vl_flash",
        metadata={
            "x_oap_ui_config": {
                "type": "text",
                "default": "qwen3vl_flash",
                "description": "Vision model profile/provider for media evidence enhancement.",
            }
        },
    )
    vlm_model: str = Field(
        default="qwen3-vl-flash",
        metadata={
            "x_oap_ui_config": {
                "type": "text",
                "default": "qwen3-vl-flash",
                "description": "Vision model id used for table/image evidence enhancement.",
            }
        },
    )
    vlm_base_url: str = Field(
        default="https://dashscope.aliyuncs.com/compatible-mode/v1",
        metadata={
            "x_oap_ui_config": {
                "type": "text",
                "default": "https://dashscope.aliyuncs.com/compatible-mode/v1",
                "description": "OpenAI-compatible VLM base URL.",
            }
        },
    )
    vlm_api_key_env: str = Field(
        default="DASHSCOPE_API_KEY",
        metadata={
            "x_oap_ui_config": {
                "type": "text",
                "default": "DASHSCOPE_API_KEY",
                "description": "Environment variable name that stores the VLM API key.",
            }
        },
    )
    vlm_timeout_seconds: int = Field(
        default=60,
        metadata={
            "x_oap_ui_config": {
                "type": "number",
                "default": 60,
                "description": "Timeout in seconds for a VLM media enhancement request.",
            }
        },
    )
    vlm_temperature: float = Field(
        default=0.1,
        metadata={
            "x_oap_ui_config": {
                "type": "number",
                "default": 0.1,
                "description": "Sampling temperature for VLM media enhancement.",
            }
        },
    )
    vlm_max_tokens: int = Field(
        default=1024,
        metadata={
            "x_oap_ui_config": {
                "type": "number",
                "default": 1024,
                "description": "Maximum output tokens for one VLM media enhancement request.",
            }
        },
    )
    vlm_max_media_per_document: int = Field(
        default=20,
        metadata={
            "x_oap_ui_config": {
                "type": "number",
                "default": 20,
                "description": "Maximum table/image blocks enhanced by VLM per document.",
            }
        },
    )
    enable_ingestion_quality_trace: bool = Field(
        default=False,
        metadata={
            "x_oap_ui_config": {
                "type": "boolean",
                "default": False,
                "description": "Whether ingestion should emit parse, cleaning, and fetch-quality trace artifacts.",
            }
        },
    )
    enable_adaptive_evidence_chunker: bool = Field(
        default=False,
        metadata={
            "x_oap_ui_config": {
                "type": "boolean",
                "default": False,
                "description": "Whether document-backed evidence should use adaptive section-aware chunking.",
            }
        },
    )
    enable_parent_child_chunks: bool = Field(
        default=False,
        metadata={
            "x_oap_ui_config": {
                "type": "boolean",
                "default": False,
                "description": "Whether chunking should preserve parent/child chunk relationships in metadata.",
            }
        },
    )
    enable_sentence_window_metadata: bool = Field(
        default=False,
        metadata={
            "x_oap_ui_config": {
                "type": "boolean",
                "default": False,
                "description": "Whether chunks should include neighboring sentence-window metadata.",
            }
        },
    )
    enable_table_aware_chunking: bool = Field(
        default=False,
        metadata={
            "x_oap_ui_config": {
                "type": "boolean",
                "default": False,
                "description": "Whether tables should be preserved and chunked with table-aware metadata.",
            }
        },
    )
    enable_chunker_router: bool = Field(
        default=False,
        metadata={
            "x_oap_ui_config": {
                "type": "boolean",
                "default": False,
                "description": "Whether ingestion should route structured documents through the chunk-strategy router.",
            }
        },
    )
    chunking_method: str = Field(
        default="token",
        metadata={
            "x_oap_ui_config": {
                "type": "text",
                "default": "token",
                "description": "Chunking method for the router, such as token, title_hierarchy, or auto.",
            }
        },
    )
    enable_title_hierarchy_chunking: bool = Field(
        default=False,
        metadata={
            "x_oap_ui_config": {
                "type": "boolean",
                "default": False,
                "description": "Whether router-based chunking may auto-detect section hierarchy and use title-aware chunking.",
            }
        },
    )
    enable_paper_detection: bool = Field(
        default=False,
        metadata={
            "x_oap_ui_config": {
                "type": "boolean",
                "default": False,
                "description": "Reserved compatibility flag for paper-specific chunking heuristics from the v2 rollout plan.",
            }
        },
    )
    include_heading_in_title_chunks: bool = Field(
        default=True,
        metadata={
            "x_oap_ui_config": {
                "type": "boolean",
                "default": True,
                "description": "Whether title-hierarchy chunks should prepend the section heading when it is missing from the parsed body blocks.",
            }
        },
    )
    fetch_connect_timeout_seconds: float = Field(
        default=12.0,
        metadata={
            "x_oap_ui_config": {
                "type": "number",
                "default": 12.0,
                "description": "TCP connect timeout in seconds for document fetching.",
            }
        },
    )
    fetch_proxy_url: str | None = Field(
        default=None,
        optional=True,
        metadata={
            "x_oap_ui_config": {
                "type": "text",
                "description": "Optional proxy URL used for fetch fallback.",
            }
        },
    )
    fetch_enable_proxy_fallback: bool = Field(
        default=True,
        metadata={
            "x_oap_ui_config": {
                "type": "boolean",
                "default": True,
                "description": "Whether document fetching may retry via proxy after direct connect failures.",
            }
        },
    )
    max_fetch_urls_per_task: int = Field(
        default=4,
        metadata={
            "x_oap_ui_config": {
                "type": "number",
                "default": 4,
                "description": "Maximum URL fetch attempts for one task during full-text ingestion.",
            }
        },
    )
    max_successful_docs_per_task: int = Field(
        default=3,
        metadata={
            "x_oap_ui_config": {
                "type": "number",
                "default": 3,
                "description": "Stop fetching after this many successful full-text documents in one task.",
            }
        },
    )
    task_fetch_budget_seconds: int = Field(
        default=90,
        metadata={
            "x_oap_ui_config": {
                "type": "number",
                "default": 90,
                "description": "Total time budget for URL fetching in one task.",
            }
        },
    )
    min_fulltext_docs_per_task: int = Field(
        default=2,
        metadata={
            "x_oap_ui_config": {
                "type": "number",
                "default": 2,
                "description": "Target minimum successful full-text documents before allowing early stop.",
            }
        },
    )
    enable_task_fetch_early_stop: bool = Field(
        default=True,
        metadata={
            "x_oap_ui_config": {
                "type": "boolean",
                "default": True,
                "description": "Whether full-text ingestion should stop early when task fetch budgets are met.",
            }
        },
    )
    snippet_fallback_enabled: bool = Field(
        default=True,
        metadata={
            "x_oap_ui_config": {
                "type": "boolean",
                "default": True,
                "description": "Whether failed full-text fetches may write weak snippet fallback evidence.",
            }
        },
    )
    bad_url_cache_enabled: bool = Field(
        default=True,
        metadata={
            "x_oap_ui_config": {
                "type": "boolean",
                "default": True,
                "description": "Whether repeated bad URLs should be skipped using a persistent cache.",
            }
        },
    )
    fetch_observability_enabled: bool = Field(
        default=True,
        metadata={
            "x_oap_ui_config": {
                "type": "boolean",
                "default": True,
                "description": "Whether to record per-URL fetch events and summary artifacts.",
            }
        },
    )
    retrieval_ranking_profile: str = Field(
        default="hybrid_with_reranker",
        metadata={
            "x_oap_ui_config": {
                "type": "text",
                "default": "hybrid_with_reranker",
                "description": "Ranking profile for chunk retrieval, such as hybrid_with_reranker, hybrid_rrf_dense_80, fts_only, dense_only, or auto.",
            }
        },
    )
    enable_llm_reranker: bool = Field(
        default=False,
        metadata={
            "x_oap_ui_config": {
                "type": "boolean",
                "default": False,
                "description": "Whether to apply a lightweight LLM reranker on the top retrieval candidates.",
            }
        },
    )
    llm_reranker_model: str = Field(
        default="qwen-flash",
        metadata={
            "x_oap_ui_config": {
                "type": "text",
                "default": "qwen-flash",
                "description": "OpenAI-compatible model used for the lightweight LLM reranker.",
            }
        },
    )
    llm_reranker_api_base_url: str = Field(
        default="https://dashscope.aliyuncs.com/compatible-mode/v1",
        metadata={
            "x_oap_ui_config": {
                "type": "text",
                "default": "https://dashscope.aliyuncs.com/compatible-mode/v1",
                "description": "OpenAI-compatible base URL for the LLM reranker.",
            }
        },
    )
    llm_reranker_api_key: str | None = Field(
        default=None,
        optional=True,
        metadata={
            "x_oap_ui_config": {
                "type": "text",
                "description": "Optional API key for the LLM reranker. Falls back to DASHSCOPE_API_KEY env alias.",
            }
        },
    )
    llm_reranker_top_n: int = Field(
        default=20,
        metadata={
            "x_oap_ui_config": {
                "type": "number",
                "default": 20,
                "description": "How many top retrieval candidates should be reranked by the LLM.",
            }
        },
    )
    llm_reranker_excerpt_chars: int = Field(
        default=260,
        metadata={
            "x_oap_ui_config": {
                "type": "number",
                "default": 260,
                "description": "Characters kept for each candidate snippet in the LLM rerank prompt.",
            }
        },
    )
    llm_reranker_max_tokens: int = Field(
        default=256,
        metadata={
            "x_oap_ui_config": {
                "type": "number",
                "default": 256,
                "description": "Maximum output tokens for the LLM reranker response.",
            }
        },
    )
    llm_reranker_timeout_seconds: int = Field(
        default=120,
        metadata={
            "x_oap_ui_config": {
                "type": "number",
                "default": 120,
                "description": "Timeout in seconds for one LLM rerank request.",
            }
        },
    )
    enable_retrieval_ablation_trace: bool = Field(
        default=False,
        metadata={
            "x_oap_ui_config": {
                "type": "boolean",
                "default": False,
                "description": "Whether retrieval should emit ranking deltas and ablation trace metadata.",
            }
        },
    )
    enable_retrieval_trace: bool = Field(
        default=False,
        metadata={
            "x_oap_ui_config": {
                "type": "boolean",
                "default": False,
                "description": "Compatibility alias for retrieval trace instrumentation in the v2 rollout plan.",
            }
        },
    )
    enable_toc_enhance: bool = Field(
        default=False,
        metadata={
            "x_oap_ui_config": {
                "type": "boolean",
                "default": False,
                "description": "Whether chunk retrieval may expand results with TOC-matched sections from the top document.",
            }
        },
    )
    enable_parent_expansion: bool = Field(
        default=False,
        metadata={
            "x_oap_ui_config": {
                "type": "boolean",
                "default": False,
                "description": "Whether retrieval may replace matched child chunks with their parent section chunks.",
            }
        },
    )
    toc_top_n: int = Field(
        default=3,
        metadata={
            "x_oap_ui_config": {
                "type": "number",
                "default": 3,
                "description": "Maximum TOC-matched sections added during retrieval enhancement for one top document.",
            }
        },
    )
    enable_section_context_expansion: bool = Field(
        default=False,
        metadata={
            "x_oap_ui_config": {
                "type": "boolean",
                "default": False,
                "description": "Whether retrieval may add same-section sibling chunks around matched chunks for long documents.",
            }
        },
    )
    section_context_top_n: int = Field(
        default=2,
        metadata={
            "x_oap_ui_config": {
                "type": "number",
                "default": 2,
                "description": "Maximum same-section sibling chunks added per retrieval call.",
            }
        },
    )
    enable_table_visual_intent_boost: bool = Field(
        default=False,
        metadata={
            "x_oap_ui_config": {
                "type": "boolean",
                "default": False,
                "description": "Whether retrieval should boost table or visual chunks when the query asks for tables, figures, metrics, trends, or comparisons.",
            }
        },
    )
    table_visual_intent_boost_weight: float = Field(
        default=0.2,
        metadata={
            "x_oap_ui_config": {
                "type": "number",
                "default": 0.2,
                "description": "Maximum additive retrieval score boost for table/visual intent matches.",
            }
        },
    )
    max_context_tokens: int = Field(
        default=4000,
        metadata={
            "x_oap_ui_config": {
                "type": "number",
                "default": 4000,
                "description": "Token budget for normalized retrieval context passed into prompting utilities.",
            }
        },
    )
    include_scores_in_context: bool = Field(
        default=False,
        metadata={
            "x_oap_ui_config": {
                "type": "boolean",
                "default": False,
                "description": "Whether retrieval context formatting should append score details for each normalized chunk.",
            }
        },
    )
    disable_embedding_when_mock: bool = Field(
        default=False,
        metadata={
            "x_oap_ui_config": {
                "type": "boolean",
                "default": False,
                "description": "Whether mock embedding mode should avoid external embedding calls.",
            }
        },
    )
    enable_compression_funnel_trace: bool = Field(
        default=False,
        metadata={
            "x_oap_ui_config": {
                "type": "boolean",
                "default": False,
                "description": "Whether evidence compression should record retrieved-to-selected funnel stages.",
            }
        },
    )
    enable_source_gate_explain: bool = Field(
        default=False,
        metadata={
            "x_oap_ui_config": {
                "type": "boolean",
                "default": False,
                "description": "Whether source-gate decisions should include explicit accept/reject reasons.",
            }
        },
    )
    enable_coverage_aware_compression: bool = Field(
        default=False,
        metadata={
            "x_oap_ui_config": {
                "type": "boolean",
                "default": False,
                "description": "Whether compression should protect coverage-critical evidence from being dropped.",
            }
        },
    )
    enable_claim_outline_trace: bool = Field(
        default=False,
        metadata={
            "x_oap_ui_config": {
                "type": "boolean",
                "default": False,
                "description": "Whether claim-outline construction should be exposed as a trace artifact.",
            }
        },
    )
    enable_citation_render_trace: bool = Field(
        default=False,
        metadata={
            "x_oap_ui_config": {
                "type": "boolean",
                "default": False,
                "description": "Whether citation rendering should write marker validity details.",
            }
        },
    )
    include_page_numbers: bool = Field(
        default=True,
        metadata={
            "x_oap_ui_config": {
                "type": "boolean",
                "default": True,
                "description": "Whether rendered chunk-source references should include page numbers when available.",
            }
        },
    )
    include_section_path: bool = Field(
        default=True,
        metadata={
            "x_oap_ui_config": {
                "type": "boolean",
                "default": True,
                "description": "Whether rendered chunk-source references should include section path context when available.",
            }
        },
    )
    include_bbox: bool = Field(
        default=False,
        metadata={
            "x_oap_ui_config": {
                "type": "boolean",
                "default": False,
                "description": "Whether rendered chunk-source references should include bbox coordinates when available.",
            }
        },
    )
    enable_llm_claim_extractor: bool = Field(
        default=False,
        metadata={
            "x_oap_ui_config": {
                "type": "boolean",
                "default": False,
                "description": "Whether claim extraction may use an LLM instead of the deterministic extractor.",
            }
        },
    )
    enable_verifier_before_after_metrics: bool = Field(
        default=False,
        metadata={
            "x_oap_ui_config": {
                "type": "boolean",
                "default": False,
                "description": "Whether verifier repair should expose before/after support metrics.",
            }
        },
    )
    max_claims_to_repair: int = Field(
        default=8,
        metadata={
            "x_oap_ui_config": {
                "type": "number",
                "default": 8,
                "description": "Maximum unsupported or weakly supported claims targeted for repair.",
            }
        },
    )
    max_searches_per_claim: int = Field(
        default=2,
        metadata={
            "x_oap_ui_config": {
                "type": "number",
                "default": 2,
                "description": "Maximum active-search attempts for each claim repair target.",
            }
        },
    )
    max_total_active_search: int = Field(
        default=12,
        metadata={
            "x_oap_ui_config": {
                "type": "number",
                "default": 12,
                "description": "Maximum total active-search attempts across claim repair rounds.",
            }
        },
    )
    max_iterative_retrieval_rounds: int = Field(
        default=2,
        metadata={
            "x_oap_ui_config": {
                "type": "number",
                "default": 2,
                "description": "Maximum iterative retrieval rounds for verified claim repair.",
            }
        },
    )
    max_retrieval_rounds: int = Field(
        default=3,
        metadata={
            "x_oap_ui_config": {
                "type": "number",
                "default": 3,
                "description": "Maximum full-text evidence retrieval rounds per DAG task.",
            }
        },
    )
    max_queries_per_round: int = Field(
        default=4,
        metadata={
            "x_oap_ui_config": {
                "type": "number",
                "default": 4,
                "description": "Maximum query count per full-text retrieval round.",
            }
        },
    )
    max_candidates_per_query: int = Field(
        default=8,
        metadata={
            "x_oap_ui_config": {
                "type": "number",
                "default": 8,
                "description": "Maximum search candidates considered per full-text retrieval query.",
            }
        },
    )
    max_documents_to_fetch_per_task: int = Field(
        default=20,
        metadata={
            "x_oap_ui_config": {
                "type": "number",
                "default": 20,
                "description": "Maximum documents fetched and parsed for one evidence-centric DAG task.",
            }
        },
    )
    max_chunks_for_task_writer: int = Field(
        default=120,
        metadata={
            "x_oap_ui_config": {
                "type": "number",
                "default": 120,
                "description": "Maximum candidate chunks per task before compression funnel selection.",
            }
        },
    )
    max_chunks_per_document: int = Field(
        default=3,
        metadata={
            "x_oap_ui_config": {
                "type": "number",
                "default": 3,
                "description": "Maximum selected writer chunks from the same document.",
            }
        },
    )
    max_chunks_per_domain: int = Field(
        default=5,
        metadata={
            "x_oap_ui_config": {
                "type": "number",
                "default": 5,
                "description": "Maximum selected writer chunks from the same source domain.",
            }
        },
    )
    min_independent_documents_for_high_risk: int = Field(
        default=2,
        metadata={
            "x_oap_ui_config": {
                "type": "number",
                "default": 2,
                "description": "Minimum independent documents required for high-risk task evidence sufficiency.",
            }
        },
    )
    enable_dag_research_planning: bool = Field(
        default=False,
        metadata={
            "x_oap_ui_config": {
                "type": "boolean",
                "default": False,
                "description": "Whether to use the DAG planner and dependency-aware task scheduler instead of the original flat supervisor parallelism."
            }
        }
    )
    enable_coverage_planner: bool = Field(
        default=True,
        metadata={
            "x_oap_ui_config": {
                "type": "boolean",
                "default": True,
                "description": "Whether DAG mode should generate coverage items before task planning."
            }
        }
    )
    max_coverage_items: int = Field(
        default=8,
        metadata={
            "x_oap_ui_config": {
                "type": "slider",
                "default": 8,
                "min": 3,
                "max": 12,
                "step": 1,
                "description": "Maximum number of coverage items generated from the research brief."
            }
        }
    )
    enable_coverage_checker: bool = Field(
        default=True,
        metadata={
            "x_oap_ui_config": {
                "type": "boolean",
                "default": True,
                "description": "Whether DAG mode should compute coverage status before final report generation."
            }
        }
    )
    enable_retrieval_broker: bool = Field(
        default=True,
        metadata={
            "x_oap_ui_config": {
                "type": "boolean",
                "default": True,
                "description": "Whether DAG mode should route task retrieval through the source-aware retrieval broker."
            }
        }
    )
    max_results_per_source_family: int = Field(
        default=5,
        metadata={
            "x_oap_ui_config": {
                "type": "slider",
                "default": 5,
                "min": 1,
                "max": 10,
                "step": 1,
                "description": "Maximum retrieval results requested per source family."
            }
        }
    )
    retrieval_source_families: list[str] = Field(
        default_factory=list,
        metadata={
            "x_oap_ui_config": {
                "type": "text",
                "default": "",
                "description": "Optional comma-separated allow-list of source families used by the retrieval broker for source-family ablations."
            }
        }
    )
    enable_memory_recall: bool = Field(
        default=False,
        metadata={
            "x_oap_ui_config": {
                "type": "boolean",
                "default": False,
                "description": "Whether the retrieval broker should recall relevant evidence memory before external retrieval. Same-run recall has been retired; cross-run memory is a future feature."
            }
        }
    )
    enable_cross_run_memory: bool = Field(
        default=False,
        metadata={
            "x_oap_ui_config": {
                "type": "boolean",
                "default": False,
                "description": "Whether memory recall can use evidence from previous runs stored in the configured evidence database."
            }
        }
    )
    memory_recall_top_k: int = Field(
        default=5,
        metadata={
            "x_oap_ui_config": {
                "type": "number",
                "default": 5,
                "description": "Maximum number of evidence memory rows recalled per DAG task."
            }
        }
    )
    memory_stale_after_days: int = Field(
        default=365,
        metadata={
            "x_oap_ui_config": {
                "type": "number",
                "default": 365,
                "description": "Evidence older than this many days is filtered out of memory recall. Set to 0 to disable stale filtering."
            }
        }
    )
    enable_gap_repair: bool = Field(
        default=True,
        metadata={
            "x_oap_ui_config": {
                "type": "boolean",
                "default": True,
                "description": "Whether high-priority weak or missing coverage items should trigger one bounded repair pass before writing."
            }
        }
    )
    enable_synthesis_engine: bool = Field(
        default=True,
        metadata={
            "x_oap_ui_config": {
                "type": "boolean",
                "default": True,
                "description": "Whether DAG mode should create coverage-level synthesis findings before writing."
            }
        }
    )
    enable_coverage_aware_writer: bool = Field(
        default=True,
        metadata={
            "x_oap_ui_config": {
                "type": "boolean",
                "default": True,
                "description": "Whether final report generation should consume coverage trace and synthesis findings."
            }
        }
    )
    enable_provider_reliability_policy: bool = Field(
        default=True,
        metadata={
            "x_oap_ui_config": {
                "type": "boolean",
                "default": True,
                "description": "Whether DAG mode should write provider health, error, and fallback traces derived from retrieval broker routing."
            }
        }
    )
    enable_run_manifest: bool = Field(
        default=True,
        metadata={
            "x_oap_ui_config": {
                "type": "boolean",
                "default": True,
                "description": "Whether DAG mode should write a unified run manifest summarizing generated artifacts and configuration."
            }
        }
    )
    max_gap_repair_rounds: int = Field(
        default=1,
        metadata={
            "x_oap_ui_config": {
                "type": "number",
                "default": 1,
                "description": "Maximum retrieval rounds for each coverage gap repair task."
            }
        }
    )
    max_gap_repair_items: int = Field(
        default=3,
        metadata={
            "x_oap_ui_config": {
                "type": "number",
                "default": 3,
                "description": "Maximum number of high-priority coverage gaps repaired in one run."
            }
        }
    )
    gap_repair_source_families: list[str] = Field(
        default_factory=lambda: ["memory", "web"],
        metadata={
            "x_oap_ui_config": {
                "type": "text",
                "default": "memory,web",
                "description": "Comma-separated source families used for research-level gap repair."
            }
        }
    )
    max_dag_concurrency: int = Field(
        default=3,
        metadata={
            "x_oap_ui_config": {
                "type": "slider",
                "default": 3,
                "min": 1,
                "max": 10,
                "step": 1,
                "description": "Maximum number of DAG tasks to execute concurrently."
            }
        }
    )
    max_dag_tasks: int = Field(
        default=8,
        metadata={
            "x_oap_ui_config": {
                "type": "slider",
                "default": 8,
                "min": 1,
                "max": 12,
                "step": 1,
                "description": "Maximum number of tasks allowed in a planned research DAG."
            }
        }
    )
    max_task_retries: int = Field(
        default=2,
        metadata={
            "x_oap_ui_config": {
                "type": "slider",
                "default": 2,
                "min": 0,
                "max": 5,
                "step": 1,
                "description": "Maximum retries for a DAG task before degrading it."
            }
        }
    )
    dag_global_timeout: int = Field(
        default=600,
        metadata={
            "x_oap_ui_config": {
                "type": "number",
                "default": 600,
                "description": "Global timeout in seconds for DAG execution before forced synthesis."
            }
        }
    )
    enable_adaptive_task_search: bool = Field(
        default=True,
        metadata={
            "x_oap_ui_config": {
                "type": "boolean",
                "default": True,
                "description": "Whether each DAG task may run multiple search rounds with LLM-driven query refinement."
            }
        }
    )
    max_task_search_rounds: int = Field(
        default=3,
        metadata={
            "x_oap_ui_config": {
                "type": "slider",
                "default": 3,
                "min": 1,
                "max": 8,
                "step": 1,
                "description": "Maximum search rounds per DAG task when adaptive task search is enabled. 1 = current single-round behavior."
            }
        }
    )
    task_search_model: str | None = Field(
        default=None,
        optional=True,
        metadata={
            "x_oap_ui_config": {
                "type": "text",
                "description": "Model used for adaptive search evaluation decisions. Defaults to research_model when unset."
            }
        }
    )
    enable_fallback_dag_tasks: bool = Field(
        default=True,
        metadata={
            "x_oap_ui_config": {
                "type": "boolean",
                "default": True,
                "description": "Whether the DAG planner may include fallback tasks that execute when coverage gaps remain."
            }
        }
    )
    enable_dynamic_research_dag: bool = Field(
        default=True,
        metadata={
            "x_oap_ui_config": {
                "type": "boolean",
                "default": True,
                "description": "Whether DAG mode should run bounded DynamicResearchDAG revisions after the initial DAG execution."
            }
        }
    )
    max_dynamic_revisions: int = Field(
        default=3,
        metadata={
            "x_oap_ui_config": {
                "type": "number",
                "default": 3,
                "description": "Maximum accepted DynamicResearchDAG revisions per run."
            }
        }
    )
    max_total_dynamic_tasks: int = Field(
        default=10,
        metadata={
            "x_oap_ui_config": {
                "type": "number",
                "default": 10,
                "description": "Maximum number of dynamic T_GAP tasks created in one run."
            }
        }
    )
    max_total_tasks: int = Field(
        default=30,
        metadata={
            "x_oap_ui_config": {
                "type": "number",
                "default": 30,
                "description": "Maximum combined initial and dynamic DAG tasks in one run."
            }
        }
    )
    max_queries_per_coverage: int = Field(
        default=5,
        metadata={
            "x_oap_ui_config": {
                "type": "number",
                "default": 5,
                "description": "Maximum dynamic repair queries per coverage item."
            }
        }
    )
    max_new_evidence_per_coverage: int = Field(
        default=5,
        metadata={
            "x_oap_ui_config": {
                "type": "number",
                "default": 5,
                "description": "Maximum new dynamic evidence rows allowed per coverage item."
            }
        }
    )
    min_coverage_improvement: float = Field(
        default=0.5,
        metadata={
            "x_oap_ui_config": {
                "type": "number",
                "default": 0.5,
                "description": "Minimum coverage depth improvement required to keep repairing the same item."
            }
        }
    )
    enable_targeted_repair: bool = Field(
        default=True,
        metadata={
            "x_oap_ui_config": {
                "type": "boolean",
                "default": True,
                "description": "Whether DynamicResearchDAG may create targeted T_GAP repair tasks."
            }
        }
    )
    enable_full_replan: bool = Field(
        default=False,
        metadata={
            "x_oap_ui_config": {
                "type": "boolean",
                "default": False,
                "description": "Whether DynamicResearchDAG may request full replanning. P0 keeps this disabled."
            }
        }
    )
    dynamic_repair_high_priority_only: bool = Field(
        default=True,
        metadata={
            "x_oap_ui_config": {
                "type": "boolean",
                "default": True,
                "description": "Whether dynamic repair should only target high-priority coverage items."
            }
        }
    )
    dynamic_repair_require_budget: bool = Field(
        default=True,
        metadata={
            "x_oap_ui_config": {
                "type": "boolean",
                "default": True,
                "description": "Whether dynamic repair must pass budget checks before creating tasks."
            }
        }
    )
    dynamic_repair_stop_after_failed_attempts: int = Field(
        default=2,
        metadata={
            "x_oap_ui_config": {
                "type": "number",
                "default": 2,
                "description": "Failed dynamic repair attempts per coverage before writing gap notes."
            }
        }
    )
    dag_trace_dir: str = Field(
        default="data/traces",
        metadata={
            "x_oap_ui_config": {
                "type": "text",
                "default": "data/traces",
                "description": "Directory where DAG plans, traces, issues, and execution summaries are persisted."
            }
        }
    )
    save_results: bool = Field(
        default=False,
        metadata={
            "x_oap_ui_config": {
                "type": "boolean",
                "default": False,
                "description": "Whether to save successful research outputs to local report files."
            }
        }
    )
    results_output_dir: str = Field(
        default="data/reports",
        metadata={
            "x_oap_ui_config": {
                "type": "text",
                "default": "data/reports",
                "description": "Directory where successful research outputs will be saved when result saving is enabled."
            }
        }
    )
    red_blue_enabled: bool = Field(
        default=False,
        metadata={
            "x_oap_ui_config": {
                "type": "boolean",
                "default": False,
                "description": "Whether to run the Red-Blue verifier after final report generation."
            }
        }
    )
    red_blue_mode: str = Field(
        default="standard",
        metadata={
            "x_oap_ui_config": {
                "type": "text",
                "default": "standard",
                "description": "Verifier mode. Supported values are off, lite, standard, and full. Lite skips active search, standard runs one retrieval round, and full is an experimental iterative mode."
            }
        }
    )
    red_blue_pipeline_version: str = Field(
        default="v1_lite_claim_verifier",
        metadata={
            "x_oap_ui_config": {
                "type": "text",
                "default": "v1_lite_claim_verifier",
                "description": "Pipeline version written into Red-Blue audit artifacts."
            }
        }
    )
    red_blue_audit_schema_version: str = Field(
        default="red_blue_audit_v1",
        metadata={
            "x_oap_ui_config": {
                "type": "text",
                "default": "red_blue_audit_v1",
                "description": "Audit schema version written into Red-Blue audit artifacts."
            }
        }
    )
    red_blue_max_claims: int = Field(
        default=50,
        metadata={
            "x_oap_ui_config": {
                "type": "number",
                "default": 50,
                "description": "Maximum number of claims extracted from the final report."
            }
        }
    )
    red_blue_max_claims_to_verify: int = Field(
        default=12,
        metadata={
            "x_oap_ui_config": {
                "type": "number",
                "default": 12,
                "description": "Maximum number of risky claims sent to the Red verifier."
            }
        }
    )
    red_blue_max_claims_to_revise: int = Field(
        default=6,
        metadata={
            "x_oap_ui_config": {
                "type": "number",
                "default": 6,
                "description": "Maximum number of claims revised by the Blue agent."
            }
        }
    )
    red_blue_verify_only_risky_claims: bool = Field(
        default=True,
        metadata={
            "x_oap_ui_config": {
                "type": "boolean",
                "default": True,
                "description": "Whether to send only risky claims to the Red verifier."
            }
        }
    )
    red_blue_enable_active_search: bool = Field(
        default=False,
        metadata={
            "x_oap_ui_config": {
                "type": "boolean",
                "default": False,
                "description": "Optional override for enabling active search. Standard/full presets enable it automatically."
            }
        }
    )
    red_blue_max_active_search_claims: int = Field(
        default=3,
        metadata={
            "x_oap_ui_config": {
                "type": "number",
                "default": 3,
                "description": "Maximum number of risky claims that standard mode may actively search for."
            }
        }
    )
    red_blue_active_search_top_k: int = Field(
        default=5,
        metadata={
            "x_oap_ui_config": {
                "type": "number",
                "default": 5,
                "description": "Maximum number of search results retrieved for each active-search claim."
            }
        }
    )
    red_blue_active_search_timeout: int = Field(
        default=120,
        metadata={
            "x_oap_ui_config": {
                "type": "number",
                "default": 120,
                "description": "Timeout in seconds for each active-search claim retrieval."
            }
        }
    )
    red_blue_active_search_write_back: bool = Field(
        default=True,
        metadata={
            "x_oap_ui_config": {
                "type": "boolean",
                "default": True,
                "description": "Whether standard mode writes newly found active-search evidence back to Evidence Memory."
            }
        }
    )
    red_blue_active_search_source_stage: str = Field(
        default="red_blue_active_search",
        metadata={
            "x_oap_ui_config": {
                "type": "text",
                "default": "red_blue_active_search",
                "description": "Source-stage tag written into metadata for active-search evidence."
            }
        }
    )
    red_blue_enable_iterative_retrieval: bool = Field(
        default=False,
        metadata={
            "x_oap_ui_config": {
                "type": "boolean",
                "default": False,
                "description": "Optional override for experimental iterative retrieval. Full preset enables it automatically."
            }
        }
    )
    red_blue_max_full_claims: int = Field(
        default=3,
        metadata={
            "x_oap_ui_config": {
                "type": "number",
                "default": 3,
                "description": "Maximum number of risky claims retried per round when full iterative retrieval is enabled."
            }
        }
    )
    red_blue_max_retrieval_rounds: int = Field(
        default=3,
        metadata={
            "x_oap_ui_config": {
                "type": "number",
                "default": 3,
                "description": "Maximum retrieval rounds for experimental full verifier mode."
            }
        }
    )
    red_blue_min_confidence_to_stop: float = Field(
        default=0.75,
        metadata={
            "x_oap_ui_config": {
                "type": "number",
                "default": 0.75,
                "description": "Confidence threshold that lets full iterative retrieval stop early once searched claims are sufficiently supported."
            }
        }
    )
    red_blue_max_total_llm_calls: int = Field(
        default=30,
        metadata={
            "x_oap_ui_config": {
                "type": "number",
                "default": 30,
                "description": "Maximum LLM calls allowed across the verifier pipeline, including experimental iterative retrieval."
            }
        }
    )
    red_blue_timeout_seconds: int = Field(
        default=600,
        metadata={
            "x_oap_ui_config": {
                "type": "number",
                "default": 600,
                "description": "Timeout in seconds for the Red-Blue verifier."
            }
        }
    )
    red_blue_max_claim_chars: int = Field(
        default=2000,
        metadata={
            "x_oap_ui_config": {
                "type": "number",
                "default": 2000,
                "description": "Soft maximum verifier claim length kept after heuristic normalization.",
            }
        },
    )
    red_blue_max_claim_sentences: int = Field(
        default=3,
        metadata={
            "x_oap_ui_config": {
                "type": "number",
                "default": 3,
                "description": "Maximum leading sentences retained when trimming long verifier claims.",
            }
        },
    )
    red_blue_mark_source_style_claims: bool = Field(
        default=True,
        metadata={
            "x_oap_ui_config": {
                "type": "boolean",
                "default": True,
                "description": "Whether verifier claim normalization should mark source-style long claims in metadata.",
            }
        },
    )
    red_blue_enable_verification_query_builder: bool = Field(
        default=True,
        metadata={
            "x_oap_ui_config": {
                "type": "boolean",
                "default": True,
                "description": "Whether claim verifier binding should normalize long claims into short dense/FTS queries.",
            }
        },
    )
    red_blue_claim_dense_query_max_chars: int = Field(
        default=1200,
        metadata={
            "x_oap_ui_config": {
                "type": "number",
                "default": 1200,
                "description": "Maximum dense query length used for verifier claim binding retrieval.",
            }
        },
    )
    red_blue_claim_query_max_sentences: int = Field(
        default=2,
        metadata={
            "x_oap_ui_config": {
                "type": "number",
                "default": 2,
                "description": "Maximum leading sentences used to build verifier dense queries.",
            }
        },
    )
    red_blue_claim_fts_query_max_terms: int = Field(
        default=24,
        metadata={
            "x_oap_ui_config": {
                "type": "number",
                "default": 24,
                "description": "Maximum lexical terms used for verifier FTS fallback queries.",
            }
        },
    )
    red_blue_claim_binding_top_k: int = Field(
        default=5,
        metadata={
            "x_oap_ui_config": {
                "type": "number",
                "default": 5,
                "description": "Maximum chunk count returned for one verifier claim binding retrieval.",
            }
        },
    )
    red_blue_claim_binding_ranking_profile: str = Field(
        default="claim_fts_then_dense_rerank",
        metadata={
            "x_oap_ui_config": {
                "type": "text",
                "default": "claim_fts_then_dense_rerank",
                "description": "Ranking profile used for verifier claim binding. claim_fts_then_dense_rerank scopes dense reranking to FTS candidates instead of all chunks.",
            }
        },
    )
    red_blue_claim_binding_candidate_pool_size: int = Field(
        default=40,
        metadata={
            "x_oap_ui_config": {
                "type": "number",
                "default": 40,
                "description": "Maximum FTS candidate pool size before optional verifier dense reranking.",
            }
        },
    )
    red_blue_claim_binding_dense_rerank_enabled: bool = Field(
        default=True,
        metadata={
            "x_oap_ui_config": {
                "type": "boolean",
                "default": True,
                "description": "Whether verifier claim binding may dense-rerank the bounded FTS candidate pool.",
            }
        },
    )
    red_blue_claim_binding_max_chunk_chars: int = Field(
        default=12000,
        metadata={
            "x_oap_ui_config": {
                "type": "number",
                "default": 12000,
                "description": "Maximum chunk characters considered by verifier dense reranking.",
            }
        },
    )
    red_blue_enable_claim_binding_error_isolation: bool = Field(
        default=True,
        metadata={
            "x_oap_ui_config": {
                "type": "boolean",
                "default": True,
                "description": "Whether one claim binding failure should be isolated instead of aborting the whole verifier pipeline.",
            }
        },
    )
    red_blue_enable_claim_binding_fts_fallback: bool = Field(
        default=True,
        metadata={
            "x_oap_ui_config": {
                "type": "boolean",
                "default": True,
                "description": "Whether verifier claim binding may explicitly retry with FTS-only when dense retrieval input is invalid.",
            }
        },
    )
    red_blue_fallback_retrieve_when_marker_invalid: bool = Field(
        default=True,
        metadata={
            "x_oap_ui_config": {
                "type": "boolean",
                "default": True,
                "description": "Whether verifier claim binding may fall back to retrieval when marker binding is invalid or incomplete.",
            }
        },
    )
    red_blue_persist_claims_before_binding: bool = Field(
        default=True,
        metadata={
            "x_oap_ui_config": {
                "type": "boolean",
                "default": True,
                "description": "Whether extracted claims should be persisted before evidence binding so verifier failures do not drop claim records.",
            }
        },
    )
    red_blue_max_bound_evidence_per_claim: int = Field(
        default=3,
        metadata={
            "x_oap_ui_config": {
                "type": "number",
                "default": 3,
                "description": "Maximum number of bound evidence snippets passed to one red-review claim prompt.",
            }
        },
    )
    red_blue_max_evidence_chars_per_chunk: int = Field(
        default=1200,
        metadata={
            "x_oap_ui_config": {
                "type": "number",
                "default": 1200,
                "description": "Maximum characters kept from one bound evidence chunk in red-review prompts.",
            }
        },
    )
    # Research Configuration
    search_api: SearchAPI = Field(
        default=SearchAPI.SERPER,
        metadata={
            "x_oap_ui_config": {
                "type": "select",
                "default": "serper",
                "description": "Search API to use for research. NOTE: Make sure your Researcher Model supports the selected search API.",
                "options": [
                    {"label": "Serper (Google)", "value": SearchAPI.SERPER.value},
                    {"label": "DuckDuckGo", "value": SearchAPI.DUCKDUCKGO.value},
                    {"label": "Tavily", "value": SearchAPI.TAVILY.value},
                    {"label": "OpenAI Native Web Search", "value": SearchAPI.OPENAI.value},
                    {"label": "Anthropic Native Web Search", "value": SearchAPI.ANTHROPIC.value},
                    {"label": "None", "value": SearchAPI.NONE.value}
                ]
            }
        }
    )
    max_researcher_iterations: int = Field(
        default=6,
        metadata={
            "x_oap_ui_config": {
                "type": "slider",
                "default": 6,
                "min": 1,
                "max": 10,
                "step": 1,
                "description": "Maximum number of research iterations for the Research Supervisor. This is the number of times the Research Supervisor will reflect on the research and ask follow-up questions."
            }
        }
    )
    max_react_tool_calls: int = Field(
        default=10,
        metadata={
            "x_oap_ui_config": {
                "type": "slider",
                "default": 10,
                "min": 1,
                "max": 30,
                "step": 1,
                "description": "Maximum number of tool calling iterations to make in a single researcher step."
            }
        }
    )
    search_provider_chain: list[str] = Field(
        default_factory=lambda: ["serper", "tavily", "duckduckgo"],
        metadata={
            "x_oap_ui_config": {
                "type": "text",
                "default": "serper,tavily,duckduckgo",
                "description": "Ordered provider chain for search. Each provider retries with backoff on timeout/network errors. Rate-limit/quota skip to next provider. Auth errors raise immediately."
            }
        }
    )
    provider_retry_attempts: int = Field(
        default=2,
        metadata={
            "x_oap_ui_config": {
                "type": "number",
                "default": 2,
                "description": "Maximum attempts per provider before falling back to the next provider."
            }
        }
    )
    provider_timeout_seconds: int = Field(
        default=30,
        metadata={
            "x_oap_ui_config": {
                "type": "number",
                "default": 30,
                "description": "Timeout in seconds for each provider retrieval attempt."
            }
        }
    )
    max_search_results: int = Field(
        default=5,
        metadata={
            "x_oap_ui_config": {
                "type": "slider",
                "default": 5,
                "min": 1,
                "max": 10,
                "step": 1,
                "description": "Maximum number of search results to request per provider."
            }
        }
    )
    min_effective_sources: int = Field(
        default=2,
        metadata={
            "x_oap_ui_config": {
                "type": "slider",
                "default": 2,
                "min": 1,
                "max": 5,
                "step": 1,
                "description": "Minimum effective sources required for a successful retrieval."
            }
        }
    )
    evidence_store_path: str = Field(
        default="data/evidence/evidence.db",
        metadata={
            "x_oap_ui_config": {
                "type": "text",
                "default": "data/evidence/evidence.db",
                "description": "SQLite path for persisted evidence memory."
            }
        }
    )
    embedding_provider: str = Field(
        default="openai_compatible",
        metadata={
            "x_oap_ui_config": {
                "type": "text",
                "default": "openai_compatible",
                "description": "Embedding provider for evidence compression. Supports mock and openai_compatible."
            }
        }
    )
    embedding_model: str = Field(
        default="text-embedding-v4",
        metadata={
            "x_oap_ui_config": {
                "type": "text",
                "default": "text-embedding-v4",
                "description": "Embedding model name used by the configured embedding provider."
            }
        }
    )
    embedding_base_url: str | None = Field(
        default="https://dashscope.aliyuncs.com/compatible-mode/v1",
        optional=True,
        metadata={
            "x_oap_ui_config": {
                "type": "text",
                "default": "https://dashscope.aliyuncs.com/compatible-mode/v1",
                "description": "Optional OpenAI-compatible base URL for embedding requests."
            }
        }
    )
    embedding_api_key: str | None = Field(
        default=None,
        optional=True,
        metadata={
            "x_oap_ui_config": {
                "type": "text",
                "description": "Optional API key for the configured embedding provider."
            }
        }
    )
    embedding_batch_size: int = Field(
        default=10,
        metadata={
            "x_oap_ui_config": {
                "type": "number",
                "default": 10,
                "description": "Maximum batch size for embedding requests."
            }
        }
    )
    embedding_timeout: int = Field(
        default=30,
        metadata={
            "x_oap_ui_config": {
                "type": "number",
                "default": 30,
                "description": "Timeout in seconds for embedding requests."
            }
        }
    )
    embedding_max_input_chars: int = Field(
        default=30000,
        metadata={
            "x_oap_ui_config": {
                "type": "number",
                "default": 30000,
                "description": "Maximum characters allowed for one embedding input before dense retrieval skips it.",
            }
        }
    )
    embedding_fallback_provider: str = Field(
        default="mock",
        metadata={
            "x_oap_ui_config": {
                "type": "text",
                "default": "mock",
                "description": "Fallback embedding provider when the primary embedding call fails."
            }
        }
    )
    compression_l1_top_k: int = Field(
        default=90,
        metadata={
            "x_oap_ui_config": {
                "type": "number",
                "default": 90,
                "description": "Top-k evidence chunks kept after L1 similarity filtering."
            }
        }
    )
    compression_l2_top_k: int = Field(
        default=30,
        metadata={
            "x_oap_ui_config": {
                "type": "number",
                "default": 30,
                "description": "Top-k evidence chunks kept after L2 MMR reranking."
            }
        }
    )
    compression_l3_top_k: int = Field(
        default=15,
        metadata={
            "x_oap_ui_config": {
                "type": "number",
                "default": 15,
                "description": "Top-k original evidence chunks preserved for downstream writing."
            }
        }
    )
    # Model Configuration
    summarization_model: str = Field(
        default="deepseek:deepseek-v4-flash",
        metadata={
            "x_oap_ui_config": {
                "type": "text",
                "default": "deepseek:deepseek-v4-flash",
                "description": "Model for summarizing research results from search results when raw webpage content is available"
            }
        }
    )
    enable_pro_summarization: bool = Field(
        default=False,
        metadata={
            "x_oap_ui_config": {
                "type": "boolean",
                "default": False,
                "description": "Whether to intentionally use a pro-class summarization model for webpage summarization. Disabled by default so only the final writer is upgraded by the AgentX v2 controlled config."
            }
        }
    )
    summarization_model_max_tokens: int = Field(
        default=8192,
        metadata={
            "x_oap_ui_config": {
                "type": "number",
                "default": 8192,
                "description": "Maximum output tokens for summarization model"
            }
        }
    )
    summarization_timeout_seconds: int = Field(
        default=60,
        metadata={
            "x_oap_ui_config": {
                "type": "number",
                "default": 60,
                "description": "Timeout in seconds for each webpage summarization call"
            }
        }
    )
    max_content_length: int = Field(
        default=50000,
        metadata={
            "x_oap_ui_config": {
                "type": "number",
                "default": 50000,
                "min": 1000,
                "max": 200000,
                "description": "Maximum character length for webpage content before summarization"
            }
        }
    )
    research_model: str = Field(
        default="deepseek:deepseek-v4-flash",
        metadata={
            "x_oap_ui_config": {
                "type": "text",
                "default": "deepseek:deepseek-v4-flash",
                "description": "Model for conducting research. NOTE: Make sure your Researcher Model supports the selected search API."
            }
        }
    )
    research_model_max_tokens: int = Field(
        default=10000,
        metadata={
            "x_oap_ui_config": {
                "type": "number",
                "default": 10000,
                "description": "Maximum output tokens for research model"
            }
        }
    )
    compression_model: str = Field(
        default="deepseek:deepseek-v4-flash",
        metadata={
            "x_oap_ui_config": {
                "type": "text",
                "default": "deepseek:deepseek-v4-flash",
                "description": "Model for compressing research findings from sub-agents. NOTE: Make sure your Compression Model supports the selected search API."
            }
        }
    )
    compression_model_max_tokens: int = Field(
        default=8192,
        metadata={
            "x_oap_ui_config": {
                "type": "number",
                "default": 8192,
                "description": "Maximum output tokens for compression model"
            }
        }
    )
    final_report_model: str = Field(
        default="deepseek:deepseek-v4-flash",
        metadata={
            "x_oap_ui_config": {
                "type": "text",
                "default": "deepseek:deepseek-v4-flash",
                "description": "Model for writing the final report from all research findings"
            }
        }
    )
    enable_pro_final_writer: bool = Field(
        default=True,
        metadata={
            "x_oap_ui_config": {
                "type": "boolean",
                "default": True,
                "description": "Whether to use the configured pro-class model as the primary final report writer."
            }
        }
    )
    final_writer_fallback_model: str | None = Field(
        default=None,
        optional=True,
        metadata={
            "x_oap_ui_config": {
                "type": "text",
                "default": None,
                "description": "Fallback final writer model used if the primary final report model fails."
            }
        }
    )
    final_report_max_tokens: int = Field(
        default=12000,
        metadata={
            "x_oap_ui_config": {
                "type": "number",
                "default": 12000,
                "description": "Maximum output tokens for the final report writer. This is the preferred AgentX v2 field; final_report_model_max_tokens is kept as a compatibility alias."
            }
        }
    )
    final_report_model_max_tokens: int = Field(
        default=12000,
        metadata={
            "x_oap_ui_config": {
                "type": "number",
                "default": 12000,
                "description": "Maximum output tokens for final report model"
            }
        }
    )
    final_report_context_budget: int = Field(
        default=120000,
        metadata={
            "x_oap_ui_config": {
                "type": "number",
                "default": 120000,
                "description": "Maximum character budget from aggregated findings passed to the final writer before token-limit retry truncation."
            }
        }
    )
    final_report_timeout_seconds: float = Field(
        default=300.0,
        metadata={
            "x_oap_ui_config": {
                "type": "number",
                "default": 300.0,
                "description": "Timeout in seconds for the final report writer model call."
            }
        }
    )
    enable_insight_layer: bool = Field(
        default=True,
        metadata={
            "x_oap_ui_config": {
                "type": "boolean",
                "default": True,
                "description": "Whether to build lightweight Insight Plan/Cards between synthesis and final writing."
            }
        }
    )
    enable_insight_plan: bool = Field(
        default=True,
        metadata={
            "x_oap_ui_config": {
                "type": "boolean",
                "default": True,
                "description": "Whether to generate insight_plan.json for analysis-heavy report structure."
            }
        }
    )
    enable_insight_cards: bool = Field(
        default=True,
        metadata={
            "x_oap_ui_config": {
                "type": "boolean",
                "default": True,
                "description": "Whether to generate Insight Cards from coverage synthesis and evidence packs."
            }
        }
    )
    enable_insight_card_self_check: bool = Field(
        default=True,
        metadata={
            "x_oap_ui_config": {
                "type": "boolean",
                "default": True,
                "description": "Whether to deterministically check Insight Cards for required analysis fields."
            }
        }
    )
    enable_insight_preflight: bool = Field(
        default=True,
        metadata={
            "x_oap_ui_config": {
                "type": "boolean",
                "default": True,
                "description": "Whether to run a lightweight Insight rubric check before Red-Blue verification."
            }
        }
    )
    enable_insight_one_shot_revision: bool = Field(
        default=False,
        metadata={
            "x_oap_ui_config": {
                "type": "boolean",
                "default": False,
                "description": "Whether a weak Insight preflight may trigger one analysis-only writer revision."
            }
        }
    )
    max_insight_cards: int = Field(
        default=8,
        metadata={
            "x_oap_ui_config": {
                "type": "number",
                "default": 8,
                "description": "Maximum number of Insight Cards passed to the final writer."
            }
        }
    )
    max_card_refine_rounds: int = Field(
        default=0,
        metadata={
            "x_oap_ui_config": {
                "type": "number",
                "default": 0,
                "description": "Reserved card refinement budget. The first implementation keeps this at zero."
            }
        }
    )
    max_preflight_revision_rounds: int = Field(
        default=1,
        metadata={
            "x_oap_ui_config": {
                "type": "number",
                "default": 1,
                "description": "Maximum Insight writer revision rounds when one-shot revision is enabled."
            }
        }
    )
    # MCP server configuration
    mcp_config: MCPConfig | None = Field(
        default=None,
        optional=True,
        metadata={
            "x_oap_ui_config": {
                "type": "mcp",
                "description": "MCP server configuration"
            }
        }
    )
    mcp_prompt: str | None = Field(
        default=None,
        optional=True,
        metadata={
            "x_oap_ui_config": {
                "type": "text",
                "description": "Any additional instructions to pass along to the Agent regarding the MCP tools that are available to it."
            }
        }
    )


    @classmethod
    def from_runnable_config(
        cls, config: RunnableConfig | None = None
    ) -> "Configuration":
        """Create a Configuration instance from a RunnableConfig."""
        configurable = config.get("configurable", {}) if config else {}
        values: dict[str, Any] = {}
        for field_name, field_info in cls.model_fields.items():
            if (
                field_name in {"embedding_api_key", "llm_reranker_api_key"}
                and field_name in configurable
                and configurable[field_name] is None
            ):
                values[field_name] = ""
                continue
            env_keys = [field_name.upper(), *ENV_KEY_ALIASES.get(field_name, [])]
            annotation = field_info.annotation
            if _field_is_list(annotation):
                value = pick_list_config_value(
                    configurable,
                    field_name,
                    env_keys=env_keys,
                )
            elif _annotation_contains(annotation, bool):
                value = pick_bool_config_value(
                    configurable,
                    field_name,
                    env_keys=env_keys,
                )
            else:
                value = pick_config_value(
                    configurable,
                    field_name,
                    env_keys=env_keys,
                )
            if value is not None:
                values[field_name] = value
        profile = str(values.get("rag_profile") or "").strip()
        if profile:
            for key, value in RAG_PROFILE_OVERRIDES.get(profile, {}).items():
                if key not in values:
                    values[key] = value
        if (
            "final_report_max_tokens" in values
            and "final_report_model_max_tokens" not in values
        ):
            values["final_report_model_max_tokens"] = values[
                "final_report_max_tokens"
            ]
        if (
            "final_report_model_max_tokens" in values
            and "final_report_max_tokens" not in values
        ):
            values["final_report_max_tokens"] = values[
                "final_report_model_max_tokens"
            ]
        return cls(**{k: v for k, v in values.items() if v is not None})
