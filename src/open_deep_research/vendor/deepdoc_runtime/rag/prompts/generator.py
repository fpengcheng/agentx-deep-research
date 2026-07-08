"""Prompt shim for the vendored AgentX DeepDoc runtime.

Adapted from RAGFlow, Apache License 2.0.
Upstream source path: ragflow/rag/prompts/generator.py

The full RAGFlow generator module depends on RAGFlow's application runtime and
token utilities. AgentX only needs the visual description prompt imported by
`deepdoc.parser.pdf_parser`, so this local shim keeps the vendored DeepDoc
runtime self-contained.
"""


def vision_llm_describe_prompt(page=None) -> str:
    page_hint = "" if page is None else f" on page {page}"
    return (
        "Describe the main visual content, table structure, chart trends, "
        f"and OCR-relevant text{page_hint}. Preserve numbers and labels when visible."
    )
