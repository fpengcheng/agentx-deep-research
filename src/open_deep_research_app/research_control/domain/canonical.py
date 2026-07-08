"""Canonical JSON serialization and content hashing."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from open_deep_research_app.research_control.domain.models import (
    CoverageItem,
    ResearchPlanContent,
)


def canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def calculate_plan_content_hash(content: ResearchPlanContent) -> str:
    payload = content.model_dump(mode="json")
    return hashlib.sha256(
        canonical_json(payload).encode("utf-8")
    ).hexdigest()


def coverage_item_for_hash(item: CoverageItem) -> dict[str, Any]:
    data = item.model_dump(mode="json")
    data.pop("coverage_item_id", None)
    data.pop("workspace_source_id", None)
    return data


def calculate_coverage_content_hash(items: list[CoverageItem]) -> str:
    sorted_items = sorted(
        items,
        key=lambda i: (i.display_order, i.item_key),
    )
    payload = [coverage_item_for_hash(item) for item in sorted_items]
    return hashlib.sha256(
        canonical_json(payload).encode("utf-8")
    ).hexdigest()
