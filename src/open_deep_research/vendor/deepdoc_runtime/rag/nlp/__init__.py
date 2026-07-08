"""Minimal vendored RAG NLP package required by AgentX DeepDoc.

Adapted from RAGFlow, Apache License 2.0.
Upstream source path: ragflow/rag/nlp/
"""

from . import rag_tokenizer


def find_codec(blob):
    """Detect a byte payload encoding for vendored parser utilities."""

    import chardet

    detected = chardet.detect(blob[:1024])
    encoding = detected.get("encoding")
    confidence = float(detected.get("confidence") or 0)
    if encoding and confidence > 0.5:
        return "utf-8" if encoding.lower() == "ascii" else encoding
    for codec in ("utf-8", "gb18030", "gbk", "big5", "latin-1"):
        try:
            blob[:1024].decode(codec)
            return codec
        except Exception:
            continue
    return "utf-8"


def concat_img(left, right):
    """Concatenate two PIL images vertically.

    Adapted from RAGFlow image utility usage, Apache License 2.0.
    """

    from PIL import Image

    width = max(left.width, right.width)
    height = left.height + right.height
    merged = Image.new("RGB", (width, height), "white")
    merged.paste(left, (0, 0))
    merged.paste(right, (0, left.height))
    return merged


__all__ = ["rag_tokenizer", "find_codec", "concat_img"]
