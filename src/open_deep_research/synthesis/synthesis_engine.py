"""Deterministic coverage-level synthesis engine."""

from __future__ import annotations

from typing import Any

from open_deep_research.coverage.schemas import CoverageTrace
from open_deep_research.synthesis.schemas import SynthesisFinding, SynthesisResult


def _confidence_for_status(status: str, evidence_quality: str) -> str:
    if status == "covered" and evidence_quality in {"high", "medium"}:
        return "high" if evidence_quality == "high" else "medium"
    if status == "weak":
        return "low"
    if status == "missing":
        return "none"
    if status == "contradicted":
        return "low"
    return "medium"


def build_synthesis_result(
    *,
    coverage_trace: CoverageTrace,
    task_outputs: dict[str, dict[str, Any]],
    gap_repair_summary: dict[str, Any] | None = None,
) -> SynthesisResult:
    """Build coverage-level synthesis findings from coverage trace and task outputs."""

    findings: list[SynthesisFinding] = []
    gap_records = {
        record.get("repair_task", {}).get("coverage_id"): record
        for record in (gap_repair_summary or {}).get("records", [])
    }
    for index, item in enumerate(coverage_trace.items, start=1):
        summaries = [
            str(task_outputs.get(task_id, {}).get("summary", "")).strip()
            for task_id in item.assigned_task_ids
            if task_outputs.get(task_id, {}).get("summary")
        ]
        statement = summaries[0] if summaries else item.description
        limitations: list[str] = []
        contradictions: list[str] = []
        if item.status == "weak":
            limitations.append(item.gap_reason or "Evidence is weak or limited.")
        if item.status == "missing":
            limitations.append(item.gap_reason or "No direct evidence was found.")
        if item.status == "contradicted":
            contradictions.append(item.gap_reason or "Evidence conflict detected.")
        repair_record = gap_records.get(item.coverage_id)
        if repair_record and repair_record.get("new_evidence_ids"):
            limitations.append(
                "Gap repair added evidence; treat the result as newly repaired context."
            )
        findings.append(
            SynthesisFinding(
                finding_id=f"FIND_{index:03d}",
                coverage_ids=[item.coverage_id],
                statement=statement,
                evidence_ids=list(item.evidence_ids),
                confidence=_confidence_for_status(item.status, item.evidence_quality),
                limitations=limitations,
                contradictions=contradictions,
                recommended_report_section=item.category.replace("_", " ").title(),
            )
        )

    trace = {
        "total_findings": len(findings),
        "coverage_items": coverage_trace.total_items,
        "high_priority_gaps": list(coverage_trace.high_priority_gaps),
        "gap_repair_new_evidence_count": (
            gap_repair_summary or {}
        ).get("new_evidence_count", 0),
    }
    return SynthesisResult(findings=findings, trace=trace)
