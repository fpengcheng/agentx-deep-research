"""Dynamic event detection from DAG execution artifacts."""

from __future__ import annotations

from typing import Any

from open_deep_research.dag.task_schema import ResearchTask, TaskState
from open_deep_research.dynamic_dag.schemas import DynamicEvent, DynamicEventType

QUALITY_RANK = {"none": 0, "low": 1, "medium": 2, "high": 3}


def build_coverage_depth_trace(
    *,
    coverage_trace: dict[str, Any],
    evidence_rows: list[dict[str, Any]],
) -> dict[str, Any]:
    """Compute a lightweight depth score from evidence count, quality, and diversity."""

    evidence_by_coverage: dict[str, list[dict[str, Any]]] = {}
    for row in evidence_rows:
        metadata = row.get("metadata") or {}
        for coverage_id in metadata.get("coverage_ids", []):
            evidence_by_coverage.setdefault(str(coverage_id), []).append(row)

    items: list[dict[str, Any]] = []
    for item in coverage_trace.get("items", []):
        coverage_id = str(item.get("coverage_id") or "")
        linked_rows = evidence_by_coverage.get(coverage_id, [])
        evidence_ids = set(item.get("evidence_ids", []))
        source_families = {
            str((row.get("metadata") or {}).get("source_family") or row.get("search_provider") or "")
            for row in linked_rows
            if (row.get("metadata") or {}).get("source_family") or row.get("search_provider")
        }
        best_quality_rank = max(
            [QUALITY_RANK.get(str(row.get("evidence_quality", "none")), 0) for row in linked_rows],
            default=0,
        )
        evidence_score = min(len(evidence_ids), 3) / 3
        quality_score = best_quality_rank / 3
        diversity_score = min(len(source_families), 2) / 2
        depth_score = round((evidence_score + quality_score + diversity_score) / 3, 3)
        items.append(
            {
                "coverage_id": coverage_id,
                "status": item.get("status"),
                "priority": item.get("priority"),
                "evidence_count": len(evidence_ids),
                "source_family_count": len(source_families),
                "best_quality_rank": best_quality_rank,
                "depth_score": depth_score,
                "is_shallow": item.get("status") == "covered" and depth_score < 0.67,
            }
        )
    return {"schema_version": "coverage_depth_trace_v1", "items": items}


def detect_dynamic_events(
    *,
    coverage_trace: dict[str, Any],
    coverage_depth_trace: dict[str, Any],
    retrieval_trace: list[dict[str, Any]],
    retrieval_broker_trace: list[dict[str, Any]],
    tasks: list[ResearchTask],
) -> list[DynamicEvent]:
    """Detect bounded dynamic DAG events from existing trace payloads."""

    events: list[DynamicEvent] = []
    counter = 1

    def add_event(
        *,
        event_type: DynamicEventType,
        triggered_by: str,
        affected_task_ids: list[str],
        affected_coverage_ids: list[str],
        severity: str,
        reason: str,
        evidence_ids: list[str] | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        nonlocal counter
        events.append(
            DynamicEvent(
                event_id=f"DYN_EVT_{counter:03d}",
                event_type=event_type,
                triggered_by=triggered_by,
                affected_task_ids=list(dict.fromkeys(affected_task_ids)),
                affected_coverage_ids=list(dict.fromkeys(affected_coverage_ids)),
                severity=severity,
                reason=reason,
                evidence_ids=evidence_ids or [],
                metadata=metadata or {},
            )
        )
        counter += 1

    for item in coverage_trace.get("items", []):
        status = str(item.get("status") or "")
        priority = str(item.get("priority") or "")
        coverage_id = str(item.get("coverage_id") or "")
        task_ids = list(item.get("assigned_task_ids") or [])
        event_type = {
            "missing": DynamicEventType.COVERAGE_MISSING,
            "weak": DynamicEventType.COVERAGE_WEAK,
            "contradicted": DynamicEventType.COVERAGE_CONTRADICTED,
        }.get(status)
        if event_type:
            add_event(
                event_type=event_type,
                triggered_by="coverage_checker",
                affected_task_ids=task_ids,
                affected_coverage_ids=[coverage_id],
                severity="high" if priority == "high" else "medium",
                reason=str(item.get("gap_reason") or f"Coverage {coverage_id} is {status}."),
                evidence_ids=list(item.get("evidence_ids") or []),
                metadata={"coverage_status": status, "priority": priority},
            )

    for item in coverage_depth_trace.get("items", []):
        if not item.get("is_shallow"):
            continue
        coverage_id = str(item.get("coverage_id") or "")
        coverage_item = _coverage_item(coverage_trace, coverage_id)
        add_event(
            event_type=DynamicEventType.COVERAGE_SHALLOW,
            triggered_by="coverage_depth_scorer",
            affected_task_ids=list(coverage_item.get("assigned_task_ids") or []),
            affected_coverage_ids=[coverage_id],
            severity="high" if item.get("priority") == "high" else "medium",
            reason=f"Coverage {coverage_id} has shallow depth score {item.get('depth_score')}.",
            evidence_ids=list(coverage_item.get("evidence_ids") or []),
            metadata=item,
        )

    for row in retrieval_trace:
        if row.get("retrieval_status") != "failed":
            continue
        coverage_ids = list(row.get("coverage_ids") or [])
        add_event(
            event_type=DynamicEventType.RETRIEVAL_EMPTY,
            triggered_by="retrieval_trace",
            affected_task_ids=[str(row.get("task_id") or "")],
            affected_coverage_ids=coverage_ids,
            severity="high" if _any_high_priority(coverage_trace, coverage_ids) else "medium",
            reason=f"Task {row.get('task_id')} retrieval failed or returned no usable evidence.",
            metadata=row,
        )

    for row in retrieval_broker_trace:
        fallbacks = row.get("fallbacks") or []
        if not fallbacks and row.get("retrieval_status") != "failed":
            continue
        unavailable = [
            fallback
            for fallback in fallbacks
            if "not configured" in str(fallback.get("reason", ""))
            or "failed" in str(fallback.get("reason", ""))
        ]
        if not unavailable:
            continue
        coverage_ids = list(row.get("coverage_ids") or [])
        add_event(
            event_type=DynamicEventType.PROVIDER_UNAVAILABLE,
            triggered_by="retrieval_broker",
            affected_task_ids=[str(row.get("task_id") or "")],
            affected_coverage_ids=coverage_ids,
            severity="high" if _any_high_priority(coverage_trace, coverage_ids) else "medium",
            reason="One or more preferred source families were unavailable.",
            metadata=row,
        )

    for task in tasks:
        if task.state == TaskState.DEGRADED:
            add_event(
                event_type=DynamicEventType.TASK_DEGRADED,
                triggered_by="task_executor",
                affected_task_ids=[task.task_id],
                affected_coverage_ids=list(task.coverage_ids),
                severity="high" if _any_high_priority(coverage_trace, task.coverage_ids) else "medium",
                reason=task.error or f"Task {task.task_id} degraded after retries.",
                metadata={"task_id": task.task_id, "state": task.state.value},
            )
        if task.state == TaskState.FORCED_SYNTHESIS:
            add_event(
                event_type=DynamicEventType.TASK_TIMEOUT,
                triggered_by="task_executor",
                affected_task_ids=[task.task_id],
                affected_coverage_ids=list(task.coverage_ids),
                severity="high",
                reason=f"Task {task.task_id} reached forced synthesis due to timeout.",
                metadata={"task_id": task.task_id, "state": task.state.value},
            )

    return events


def _coverage_item(coverage_trace: dict[str, Any], coverage_id: str) -> dict[str, Any]:
    for item in coverage_trace.get("items", []):
        if item.get("coverage_id") == coverage_id:
            return item
    return {}


def _any_high_priority(coverage_trace: dict[str, Any], coverage_ids: list[str]) -> bool:
    coverage_id_set = set(coverage_ids)
    return any(
        item.get("coverage_id") in coverage_id_set and item.get("priority") == "high"
        for item in coverage_trace.get("items", [])
    )

