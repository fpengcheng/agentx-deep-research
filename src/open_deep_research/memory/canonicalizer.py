"""Evidence canonicalization helpers for duplicate evidence memory."""

from __future__ import annotations

import re
from collections import defaultdict
from typing import Any

from open_deep_research.evidence.evidence_store import EvidenceStore


def _normalize_text(value: str) -> str:
    return " ".join(re.findall(r"[\w\u4e00-\u9fff]+", value.lower()))


def _canonical_key(row: dict[str, Any]) -> str:
    url = str(row.get("source_url") or "").strip().lower()
    if url:
        return re.sub(r"[#?].*$", "", url).rstrip("/")
    return _normalize_text(
        f"{row.get('title', '')} {row.get('summary', '')}"
    )[:240]


def canonicalize_evidence_rows(
    evidence_rows: list[dict[str, Any]],
    *,
    evidence_store_path: str | None = None,
) -> list[dict[str, Any]]:
    """Group duplicate evidence rows and mark duplicate shadows in metadata."""

    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in evidence_rows:
        key = _canonical_key(row)
        if key:
            groups[key].append(row)

    store = EvidenceStore(evidence_store_path) if evidence_store_path else None
    trace_rows: list[dict[str, Any]] = []
    for key, rows in sorted(groups.items()):
        sorted_rows = sorted(
            rows,
            key=lambda row: (
                0 if row.get("selected_for_writer") else 1,
                -float(row.get("score") or 0.0),
                int(row.get("id") or 0),
            ),
        )
        canonical = sorted_rows[0]
        canonical_id = int(canonical.get("id") or 0)
        duplicate_ids = [
            int(row.get("id") or 0)
            for row in sorted_rows[1:]
            if row.get("id") is not None
        ]
        if store and canonical_id:
            store.update_evidence_metadata(
                canonical_id,
                {
                    "canonical_evidence_id": canonical_id,
                    "canonical_key": key,
                },
            )
            for duplicate_id in duplicate_ids:
                store.update_evidence_metadata(
                    duplicate_id,
                    {
                        "canonical_evidence_id": canonical_id,
                        "duplicate_of": canonical_id,
                        "canonical_key": key,
                    },
                )
        trace_rows.append(
            {
                "canonical_key": key,
                "canonical_evidence_id": canonical_id,
                "duplicate_evidence_ids": duplicate_ids,
                "group_size": len(sorted_rows),
                "action": (
                    "merged_duplicate_group"
                    if duplicate_ids
                    else "single_canonical_record"
                ),
            }
        )
    return trace_rows
