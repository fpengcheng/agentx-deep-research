"""PDF position normalization for parser blocks and evidence chunks.

Adapted from the vendored DeepDoc runtime. See vendor NOTICE for attribution.
Modifications: adapted to AgentX DocumentBlock/EvidenceChunkRecord metadata.
"""

from __future__ import annotations

from typing import Any

from open_deep_research.ingestion.document_blocks import Position

_POSITION_TAG_RE = r"@@(\d+(?:-\d+)?)\t([0-9.]+)\t([0-9.]+)\t([0-9.]+)\t([0-9.]+)##"


def extract_pdf_positions(payload: dict[str, Any]) -> list[Position]:
    """Extract parser-style PDF positions from heterogeneous parser metadata."""

    positions: list[Position] = []
    raw_positions = (
        payload.get("_pdf_positions")
        or payload.get("positions")
        or payload.get("position_int")
        or []
    )
    if isinstance(raw_positions, list):
        for raw in raw_positions:
            position = _coerce_position(raw)
            if position is not None:
                positions.append(position)

    if positions:
        return merge_pdf_positions(positions)

    tagged_text = payload.get("position_tag") or payload.get("text") or payload.get("content")
    if isinstance(tagged_text, str) and "@@" in tagged_text:
        import re

        for match in re.finditer(_POSITION_TAG_RE, tagged_text):
            page_part = match.group(1)
            page = page_part.split("-")[0]
            position = _coerce_position(
                [
                    page,
                    match.group(2),
                    match.group(3),
                    match.group(4),
                    match.group(5),
                ]
            )
            if position is not None:
                positions.append(position)
        if positions:
            return merge_pdf_positions(positions)

    page = payload.get("page_number") or payload.get("page_num") or payload.get("page")
    if page is not None and all(key in payload for key in ("x0", "x1", "top", "bottom")):
        position = _coerce_position(
            [
                page,
                payload.get("x0"),
                payload.get("x1"),
                payload.get("top"),
                payload.get("bottom"),
            ]
        )
        return [position] if position is not None else []

    bbox = payload.get("bbox")
    if page is not None and isinstance(bbox, list) and len(bbox) >= 4:
        position = _coerce_position([page, bbox[0], bbox[2], bbox[1], bbox[3]])
        return [position] if position is not None else []

    return []


def normalize_pdf_item_metadata(item: dict[str, Any]) -> dict[str, Any]:
    """Return a copy of a parser item with normalized `_pdf_positions` metadata."""

    normalized = dict(item)
    positions = extract_pdf_positions(normalized)
    if positions:
        normalized["_pdf_positions"] = [position.to_list() for position in positions]
        normalized["positions"] = [position.to_list() for position in positions]
        normalized["page_number"] = positions[0].page_num
    return normalized


def merge_pdf_positions(positions: list[Position]) -> list[Position]:
    """Merge duplicate position tuples while preserving page/order stability."""

    seen: set[tuple[int, float, float, float, float]] = set()
    merged: list[Position] = []
    for position in sorted(
        positions,
        key=lambda item: (item.page_num, item.top, item.x0, item.bottom, item.x1),
    ):
        key = (
            int(position.page_num),
            round(float(position.x0), 3),
            round(float(position.x1), 3),
            round(float(position.top), 3),
            round(float(position.bottom), 3),
        )
        if key in seen:
            continue
        seen.add(key)
        merged.append(position)
    return merged


def build_pdf_position_fields(positions: list[Position]) -> dict[str, Any]:
    """Build chunk-facing PDF position fields compatible with parser traces."""

    normalized = merge_pdf_positions(positions)
    if not normalized:
        return {}
    page_nums = [position.page_num for position in normalized]
    return {
        "positions": [position.to_list() for position in normalized],
        "position_int": [position.to_list() for position in normalized],
        "page_num_int": sorted(set(page_nums)),
        "page_range": [min(page_nums), max(page_nums)],
        "top_int": [position.top for position in normalized],
    }


def finalize_pdf_chunk_metadata(metadata: dict[str, Any]) -> dict[str, Any]:
    """Normalize PDF position fields already present in chunk metadata."""

    finalized = dict(metadata or {})
    positions = extract_pdf_positions(finalized)
    if positions:
        finalized.update(build_pdf_position_fields(positions))
    return finalized


def _coerce_position(raw: Any) -> Position | None:
    if isinstance(raw, Position):
        return raw
    if isinstance(raw, dict):
        raw = [
            raw.get("page") or raw.get("page_num") or raw.get("page_number"),
            raw.get("x0") or raw.get("left"),
            raw.get("x1") or raw.get("right"),
            raw.get("top"),
            raw.get("bottom"),
        ]
    if not isinstance(raw, list | tuple) or len(raw) < 5:
        return None
    try:
        return Position(
            page_num=max(1, int(float(raw[0]))),
            x0=float(raw[1]),
            x1=float(raw[2]),
            top=float(raw[3]),
            bottom=float(raw[4]),
        )
    except (TypeError, ValueError):
        return None
