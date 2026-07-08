"""Coverage status computation after DAG execution."""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from open_deep_research.coverage.schemas import (
    CoveragePlan,
    CoveragePriority,
    CoverageStatus,
    CoverageTrace,
    CoverageTraceItem,
)

QUALITY_RANK = {"none": 0, "low": 1, "medium": 2, "high": 3}


def _best_quality(values: list[str]) -> str:
    if not values:
        return "none"
    return max(values, key=lambda value: QUALITY_RANK.get(value, 0))


def _evidence_id(value: Any) -> str:
    if value is None:
        return ""
    text = str(value)
    return text if text.startswith("E") else f"E{text}"


def _contradiction_reasons(evidence_rows: list[dict[str, Any]]) -> list[str]:
    """Extract contradiction signals from linked evidence metadata."""

    reasons: list[str] = []
    contradiction_groups: dict[str, list[str]] = defaultdict(list)
    for row in evidence_rows:
        metadata = row.get("metadata") or {}
        evidence_id = _evidence_id(row.get("id"))
        contradiction = (
            metadata.get("contradiction")
            or metadata.get("contradicts")
            or metadata.get("contradiction_reason")
        )
        if contradiction:
            reasons.append(
                f"{evidence_id or 'Evidence'} reports conflict: {contradiction}"
            )
        contradiction_group = metadata.get("contradiction_group")
        if contradiction_group:
            contradiction_groups[str(contradiction_group)].append(
                evidence_id or str(row.get("source_url") or row.get("title") or "evidence")
            )

    for group, evidence_ids in contradiction_groups.items():
        if len(evidence_ids) >= 2:
            reasons.append(
                f"Contradiction group '{group}' contains conflicting evidence: "
                + ", ".join(evidence_ids)
            )
    return reasons


def build_coverage_trace(
    *,
    coverage_plan: CoveragePlan,
    task_outputs: dict[str, dict[str, Any]],
    evidence_rows: list[dict[str, Any]],
) -> CoverageTrace:
    """Build a coverage trace from task outputs and selected evidence."""

    evidence_by_task: dict[str, list[dict[str, Any]]] = defaultdict(list)
    evidence_by_coverage: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in evidence_rows:
        evidence_by_task[str(row.get("task_id", ""))].append(row)
        metadata = row.get("metadata") or {}
        for coverage_id in metadata.get("coverage_ids", []):
            evidence_by_coverage[str(coverage_id)].append(row)

    items: list[CoverageTraceItem] = []
    for item in coverage_plan.coverage_items:
        assigned_task_ids = list(item.assigned_task_ids)
        output_rows = [
            task_outputs[task_id]
            for task_id in assigned_task_ids
            if task_id in task_outputs
        ]
        linked_evidence = [
            row
            for task_id in assigned_task_ids
            for row in evidence_by_task.get(task_id, [])
        ]
        seen_evidence_keys = {str(row.get("id") or id(row)) for row in linked_evidence}
        for row in evidence_by_coverage.get(item.coverage_id, []):
            evidence_key = str(row.get("id") or id(row))
            if evidence_key not in seen_evidence_keys:
                linked_evidence.append(row)
                seen_evidence_keys.add(evidence_key)
        evidence_ids = [
            _evidence_id(row.get("id"))
            for row in linked_evidence
            if row.get("id") is not None
        ]
        source_families = sorted(
            {
                str(
                    (row.get("metadata") or {}).get("source_family")
                    or row.get("source_family")
                    or row.get("search_provider")
                    or ""
                )
                for row in linked_evidence
                if (
                    (row.get("metadata") or {}).get("source_family")
                    or row.get("source_family")
                    or row.get("search_provider")
                )
            }
        )
        qualities = [
            str(row.get("evidence_quality", "none")) for row in linked_evidence
        ]
        qualities.extend(str(output.get("evidence_quality", "none")) for output in output_rows)
        best_quality = _best_quality(qualities)
        contradiction_reasons = _contradiction_reasons(linked_evidence)

        if contradiction_reasons:
            status = CoverageStatus.CONTRADICTED
            gap_reason = " ".join(contradiction_reasons)
        elif not evidence_ids:
            status = CoverageStatus.MISSING
            gap_reason = (
                "No DAG task output was produced for this coverage item."
                if not output_rows
                else "Assigned tasks produced no linked evidence."
            )
        elif best_quality in {"high", "medium"} and len(evidence_ids) >= 2:
            status = CoverageStatus.COVERED
            gap_reason = None
        else:
            status = CoverageStatus.WEAK
            gap_reason = (
                "Coverage has evidence, but evidence quality or diversity is limited."
            )

        recommended_action = None
        if item.priority == CoveragePriority.HIGH and status in {
            CoverageStatus.WEAK,
            CoverageStatus.MISSING,
            CoverageStatus.CONTRADICTED,
        }:
            recommended_action = "research_level_gap_retrieval"

        item.status = status
        item.evidence_ids = evidence_ids
        item.gap_reason = gap_reason

        items.append(
            CoverageTraceItem(
                coverage_id=item.coverage_id,
                description=item.description,
                category=item.category,
                priority=item.priority.value,
                status=status.value,
                assigned_task_ids=assigned_task_ids,
                evidence_ids=evidence_ids,
                source_families=source_families,
                evidence_quality=best_quality,
                gap_reason=gap_reason,
                recommended_action=recommended_action,
            )
        )

    high_priority_gaps = [
        item.coverage_id
        for item in items
        if item.priority == CoveragePriority.HIGH.value
        and item.status
        in {
            CoverageStatus.WEAK.value,
            CoverageStatus.MISSING.value,
            CoverageStatus.CONTRADICTED.value,
        }
    ]
    return CoverageTrace(
        plan_id=coverage_plan.plan_id,
        total_items=len(items),
        covered_items=len([item for item in items if item.status == "covered"]),
        weak_items=len([item for item in items if item.status == "weak"]),
        missing_items=len([item for item in items if item.status == "missing"]),
        contradicted_items=len(
            [item for item in items if item.status == "contradicted"]
        ),
        high_priority_gaps=high_priority_gaps,
        items=items,
    )
