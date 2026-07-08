"""Text normalization before block cleaning."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import replace

from open_deep_research.ingestion.document_blocks import DocumentBlock


class TextNormalizer:
    """Normalize Unicode whitespace and mark obvious OCR/parser text defects."""

    def normalize_block(self, block: DocumentBlock) -> tuple[DocumentBlock, dict]:
        text, warnings = normalize_block_text(block.text)
        metadata = {
            **block.metadata,
            "normalization.text.normalized": text != block.text,
            "normalization.text.warning_codes": warnings,
        }
        is_garbled = block.is_garbled or "garbled_text" in warnings
        return replace(block, text=text, is_garbled=is_garbled, metadata=metadata), {
            "status": "normalized",
            "changed": text != block.text,
            "warnings": warnings,
        }


def normalize_block_text(text: str) -> tuple[str, list[str]]:
    warnings: list[str] = []
    normalized = unicodedata.normalize("NFKC", text or "")
    normalized = normalized.replace("\u00a0", " ").replace("\u200b", "")
    normalized = "\n".join(re.sub(r"[ \t]+", " ", line).strip() for line in normalized.splitlines())
    normalized = re.sub(r"\n{3,}", "\n\n", normalized).strip()
    if "\ufffd" in normalized or re.search(r"[\ue000-\uf8ff]", normalized):
        warnings.append("garbled_text")
    if re.search(r"\(cid:\d+\)", normalized, flags=re.IGNORECASE):
        warnings.append("cid_encoded_text")
    return normalized, warnings
