"""Compact rendering for table, visual, and normalization evidence metadata."""

from __future__ import annotations

from typing import Any


def has_structured_evidence(metadata: dict[str, Any] | None) -> bool:
    """Return whether chunk metadata carries table/visual evidence worth surfacing."""

    metadata = metadata or {}
    return any(
        bool(metadata.get(key))
        for key in (
            "table_rows",
            "table_columns",
            "table_sources",
            "caption_texts",
            "caption_relations",
            "has_visual",
            "visual_kinds",
            "visual_payloads",
            "visible_text",
            "visual_data_points",
            "visual_axes_labels",
            "visual_legend_labels",
            "visual_units",
            "normalization_warnings",
            "normalization_qualities",
        )
    ) or int(metadata.get("table_count") or 0) > 0 or int(metadata.get("image_count") or 0) > 0


def build_structured_evidence_summary(
    metadata: dict[str, Any] | None,
    *,
    max_items: int = 6,
) -> dict[str, Any]:
    """Build a stable structured summary suitable for traces and writer inputs."""

    metadata = metadata or {}
    table_columns = _flatten_table_columns(metadata.get("table_columns"))[:max_items]
    table_rows = _flatten_table_rows(metadata.get("table_rows"))[:max_items]
    visual_payloads = [
        payload
        for payload in _as_list(metadata.get("visual_payloads"))
        if isinstance(payload, dict)
    ][:max_items]
    summary = {
        "kinds": _evidence_kinds(metadata),
        "table": {
            "columns": table_columns,
            "rows": table_rows,
            "sources": _string_list(metadata.get("table_sources"))[:max_items],
            "count": int(metadata.get("table_count") or 0),
        },
        "visual": {
            "kinds": _string_list(metadata.get("visual_kinds"))[:max_items],
            "payloads": visual_payloads,
            "visible_text": _string_list(metadata.get("visible_text"))[:max_items],
            "data_points": _string_list(metadata.get("visual_data_points"))[:max_items],
            "axes_labels": _string_list(metadata.get("visual_axes_labels"))[:max_items],
            "legend_labels": _string_list(metadata.get("visual_legend_labels"))[:max_items],
            "units": _string_list(metadata.get("visual_units"))[:max_items],
            "confidences": _string_list(metadata.get("visual_confidences"))[:max_items],
            "count": int(metadata.get("image_count") or 0),
        },
        "captions": {
            "texts": _string_list(metadata.get("caption_texts"))[:max_items],
            "relations": _string_list(metadata.get("caption_relations"))[:max_items],
        },
        "quality": {
            "warnings": _string_list(metadata.get("normalization_warnings"))[:max_items],
            "qualities": [
                item
                for item in _as_list(metadata.get("normalization_qualities"))
                if isinstance(item, dict)
            ][:max_items],
        },
    }
    return _drop_empty(summary)


def render_structured_evidence(
    metadata: dict[str, Any] | None,
    *,
    max_chars: int = 1400,
) -> str:
    """Render structured evidence metadata into a compact prompt block."""

    if not has_structured_evidence(metadata):
        return ""
    summary = build_structured_evidence_summary(metadata)
    lines = ["Structured Evidence:"]
    kinds = summary.get("kinds") or []
    if kinds:
        lines.append(f"├── Type: {', '.join(kinds)}")

    table = summary.get("table") or {}
    if table:
        lines.append("├── Table:")
        if table.get("columns"):
            lines.append(f"│   Columns: {_join(table['columns'])}")
        if table.get("rows"):
            for index, row in enumerate(table["rows"], start=1):
                lines.append(f"│   Row {index}: {_format_row(row)}")
        if table.get("sources"):
            lines.append(f"│   Source: {_join(table['sources'])}")

    visual = summary.get("visual") or {}
    if visual:
        lines.append("├── Visual:")
        if visual.get("kinds"):
            lines.append(f"│   Kind: {_join(visual['kinds'])}")
        if visual.get("visible_text"):
            lines.append(f"│   Visible text: {_join(visual['visible_text'])}")
        if visual.get("data_points"):
            lines.append(f"│   Data points: {_join(visual['data_points'])}")
        if visual.get("axes_labels"):
            lines.append(f"│   Axes: {_join(visual['axes_labels'])}")
        if visual.get("legend_labels"):
            lines.append(f"│   Legend: {_join(visual['legend_labels'])}")
        if visual.get("units"):
            lines.append(f"│   Units: {_join(visual['units'])}")
        if visual.get("confidences"):
            lines.append(f"│   Confidence: {_join(visual['confidences'])}")
        for payload in visual.get("payloads") or []:
            payload_line = _format_payload(payload)
            if payload_line:
                lines.append(f"│   Payload: {payload_line}")

    captions = summary.get("captions") or {}
    if captions:
        lines.append("├── Captions:")
        if captions.get("texts"):
            lines.append(f"│   Text: {_join(captions['texts'])}")
        if captions.get("relations"):
            lines.append(f"│   Relation: {_join(captions['relations'])}")

    quality = summary.get("quality") or {}
    if quality:
        lines.append("└── Quality:")
        if quality.get("warnings"):
            lines.append(f"    Warnings: {_join(quality['warnings'])}")
        if quality.get("qualities"):
            lines.append(f"    Metrics: {_join(_format_quality(q) for q in quality['qualities'])}")

    rendered = "\n".join(line for line in lines if line.strip())
    if len(rendered) <= max_chars:
        return rendered
    return rendered[: max(0, max_chars - 3)].rstrip() + "..."


def _evidence_kinds(metadata: dict[str, Any]) -> list[str]:
    kinds: list[str] = []
    if int(metadata.get("table_count") or 0) > 0 or metadata.get("table_rows") or metadata.get("table_columns"):
        kinds.append("table")
    if (
        metadata.get("has_visual")
        or int(metadata.get("image_count") or 0) > 0
        or metadata.get("visual_payloads")
        or metadata.get("visual_kinds")
    ):
        kinds.append("visual")
    if metadata.get("caption_texts") or metadata.get("caption_relations"):
        kinds.append("caption")
    if metadata.get("normalization_warnings") or metadata.get("normalization_qualities"):
        kinds.append("normalization")
    return kinds


def _drop_empty(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            key: dropped
            for key, item in value.items()
            if (dropped := _drop_empty(item)) not in ({}, [], "", None)
        }
    if isinstance(value, list):
        return [dropped for item in value if (dropped := _drop_empty(item)) not in ({}, [], "", None)]
    return value


def _as_list(value: Any) -> list[Any]:
    if value is None:
        return []
    if isinstance(value, list):
        return value
    if isinstance(value, tuple | set):
        return list(value)
    return [value]


def _string_list(value: Any) -> list[str]:
    values: list[str] = []
    seen: set[str] = set()
    for item in _as_list(value):
        if isinstance(item, list | tuple | set):
            candidates = item
        else:
            candidates = [item]
        for candidate in candidates:
            text = " ".join(str(candidate or "").split())
            if text and text not in seen:
                seen.add(text)
                values.append(text)
    return values


def _flatten_table_columns(value: Any) -> list[str]:
    columns: list[str] = []
    seen: set[str] = set()
    for group in _as_list(value):
        for column in _as_list(group):
            text = " ".join(str(column or "").split())
            if text and text not in seen:
                seen.add(text)
                columns.append(text)
    return columns


def _flatten_table_rows(value: Any) -> list[Any]:
    rows: list[Any] = []
    for group in _as_list(value):
        if isinstance(group, dict):
            rows.append(group)
            continue
        if not isinstance(group, list):
            continue
        if group and all(not isinstance(item, list | tuple | dict) for item in group):
            rows.append(group)
            continue
        for row in group:
            if row:
                rows.append(row)
    return rows


def _format_row(row: Any) -> str:
    if isinstance(row, dict):
        return "; ".join(f"{key}={value}" for key, value in row.items() if value not in ("", None))
    if isinstance(row, list | tuple):
        return " | ".join(str(item) for item in row if str(item).strip())
    return str(row)


def _format_payload(payload: dict[str, Any]) -> str:
    ordered_keys = (
        "visual_kind",
        "summary",
        "description",
        "visible_text",
        "data_points",
        "axes_labels",
        "legend_labels",
        "units",
        "visual_confidence",
    )
    parts: list[str] = []
    for key in ordered_keys:
        value = payload.get(key)
        if value in ("", None, [], {}):
            continue
        if isinstance(value, list):
            text = _join(_string_list(value))
        else:
            text = " ".join(str(value).split())
        if text:
            parts.append(f"{key}={text}")
    return "; ".join(parts[:6])


def _format_quality(quality: dict[str, Any]) -> str:
    return ", ".join(f"{key}={value}" for key, value in quality.items() if value not in ("", None, [], {}))


def _join(values: Any, *, limit: int = 8) -> str:
    return "; ".join(str(value) for value in list(values)[:limit] if str(value).strip())
