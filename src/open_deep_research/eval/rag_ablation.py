"""Ablation comparison helpers for RAG evidence metrics."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Literal

Direction = Literal["higher_is_better", "lower_is_better", "neutral"]


@dataclass(frozen=True)
class RAGMetricDelta:
    """One comparable RAG metric delta between two runs."""

    metric: str
    group: str
    baseline_value: float
    candidate_value: float
    absolute_delta: float
    relative_delta: float | None
    direction: Direction
    status: str


@dataclass(frozen=True)
class RAGAblationReport:
    """Traceable baseline-vs-candidate RAG comparison."""

    baseline_name: str
    candidate_name: str
    baseline_run_id: str | None
    candidate_run_id: str | None
    deltas: list[RAGMetricDelta]
    group_summary: dict[str, dict[str, int]]
    regressions: list[dict[str, Any]]
    improvements: list[dict[str, Any]]

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["deltas"] = [asdict(delta) for delta in self.deltas]
        return payload


METRIC_GROUPS: dict[str, dict[str, Direction]] = {
    "retrieval": {
        "retrieval_event_count": "neutral",
        "raw_candidate_count": "neutral",
        "eligible_candidate_count": "higher_is_better",
        "source_gate_recall_loss_estimate": "lower_is_better",
    },
    "evidence": {
        "full_text_evidence_ratio": "higher_is_better",
        "writer_selected_chunk_count": "higher_is_better",
        "unique_document_count_in_writer": "higher_is_better",
        "unique_domain_count_in_writer": "higher_is_better",
        "task_evidence_precision": "higher_is_better",
    },
    "citation": {
        "citation_validity_rate": "higher_is_better",
        "source_compliance_rate": "higher_is_better",
        "valid_citation_marker_count": "higher_is_better",
        "invalid_citation_marker_count": "lower_is_better",
    },
    "claim_support": {
        "claim_support_rate": "higher_is_better",
        "unsupported_claim_rate": "lower_is_better",
        "supported_claim_count": "higher_is_better",
        "unsupported_claim_count": "lower_is_better",
        "claims_without_binding": "lower_is_better",
    },
    "repair": {
        "unsupported_after_repair": "lower_is_better",
        "claims_repaired_with_new_evidence": "higher_is_better",
        "gap_repair_success_rate": "higher_is_better",
    },
    "cost": {
        "total_runtime_seconds": "lower_is_better",
        "search_call_count": "lower_is_better",
        "embedding_call_count": "lower_is_better",
        "llm_call_count": "lower_is_better",
    },
}


def build_rag_ablation_report(
    *,
    baseline_metrics: dict[str, Any],
    candidate_metrics: dict[str, Any],
    baseline_name: str = "baseline",
    candidate_name: str = "candidate",
    regression_threshold: float = 0.02,
    improvement_threshold: float = 0.02,
) -> RAGAblationReport:
    """Compare two RAG metric payloads and classify meaningful deltas."""

    baseline_metrics = normalize_rag_metric_payload(baseline_metrics)
    candidate_metrics = normalize_rag_metric_payload(candidate_metrics)
    deltas: list[RAGMetricDelta] = []
    for group, metrics in METRIC_GROUPS.items():
        for metric, direction in metrics.items():
            if metric not in baseline_metrics and metric not in candidate_metrics:
                continue
            baseline_value = _to_float(baseline_metrics.get(metric))
            candidate_value = _to_float(candidate_metrics.get(metric))
            absolute_delta = candidate_value - baseline_value
            relative_delta = (
                absolute_delta / abs(baseline_value)
                if baseline_value not in {0.0, -0.0}
                else None
            )
            deltas.append(
                RAGMetricDelta(
                    metric=metric,
                    group=group,
                    baseline_value=baseline_value,
                    candidate_value=candidate_value,
                    absolute_delta=absolute_delta,
                    relative_delta=relative_delta,
                    direction=direction,
                    status=_delta_status(
                        absolute_delta=absolute_delta,
                        direction=direction,
                        regression_threshold=regression_threshold,
                        improvement_threshold=improvement_threshold,
                    ),
                )
            )
    regressions = [
        _delta_issue(delta)
        for delta in deltas
        if delta.status == "regression"
    ]
    improvements = [
        _delta_issue(delta)
        for delta in deltas
        if delta.status == "improvement"
    ]
    return RAGAblationReport(
        baseline_name=baseline_name,
        candidate_name=candidate_name,
        baseline_run_id=_optional_str(baseline_metrics.get("run_id")),
        candidate_run_id=_optional_str(candidate_metrics.get("run_id")),
        deltas=deltas,
        group_summary=_group_summary(deltas),
        regressions=regressions,
        improvements=improvements,
    )


def normalize_rag_metric_payload(payload: dict[str, Any]) -> dict[str, Any]:
    """Normalize rag_metrics.json, eval_summary.json, or ablation CSV-like payloads."""

    normalized: dict[str, Any] = {}
    source = payload.get("rag_macro_metrics") if isinstance(payload.get("rag_macro_metrics"), dict) else payload
    for key, value in source.items():
        metric_name = str(key)
        for prefix in ["macro_rag_", "rag_"]:
            if metric_name.startswith(prefix):
                metric_name = metric_name.removeprefix(prefix)
                break
        normalized[metric_name] = value
    normalized.setdefault(
        "run_id",
        payload.get("run_id") or payload.get("experiment_name") or payload.get("baseline_run_id"),
    )
    return normalized


def write_rag_ablation_report(
    *,
    report: RAGAblationReport,
    output_path: str | Path,
) -> Path:
    """Write a JSON ablation report artifact."""

    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(report.to_dict(), ensure_ascii=False, indent=2, sort_keys=True),
        encoding="utf-8",
    )
    return path


def render_rag_ablation_markdown(report: RAGAblationReport) -> str:
    """Render a compact human-readable ablation report."""

    lines = [
        f"# RAG Ablation: {report.baseline_name} -> {report.candidate_name}",
        "",
        f"- Baseline run: {report.baseline_run_id or '(unknown)'}",
        f"- Candidate run: {report.candidate_run_id or '(unknown)'}",
        f"- Regressions: {len(report.regressions)}",
        f"- Improvements: {len(report.improvements)}",
        "",
        "## Group Summary",
    ]
    for group, summary in sorted(report.group_summary.items()):
        lines.append(
            f"- {group}: improvement={summary.get('improvement', 0)}, "
            f"regression={summary.get('regression', 0)}, neutral={summary.get('neutral', 0)}"
        )
    lines.extend(["", "## Metric Deltas", "| metric | group | baseline | candidate | delta | status |", "|---|---:|---:|---:|---:|---|"])
    for delta in report.deltas:
        lines.append(
            f"| {delta.metric} | {delta.group} | {delta.baseline_value:.4g} | "
            f"{delta.candidate_value:.4g} | {delta.absolute_delta:+.4g} | {delta.status} |"
        )
    return "\n".join(lines)


def _delta_status(
    *,
    absolute_delta: float,
    direction: Direction,
    regression_threshold: float,
    improvement_threshold: float,
) -> str:
    if direction == "neutral":
        return "neutral"
    if abs(absolute_delta) < min(regression_threshold, improvement_threshold):
        return "neutral"
    signed_delta = absolute_delta if direction == "higher_is_better" else -absolute_delta
    if signed_delta >= improvement_threshold:
        return "improvement"
    if signed_delta <= -regression_threshold:
        return "regression"
    return "neutral"


def _group_summary(deltas: list[RAGMetricDelta]) -> dict[str, dict[str, int]]:
    summary: dict[str, dict[str, int]] = {}
    for delta in deltas:
        group_summary = summary.setdefault(
            delta.group,
            {"improvement": 0, "regression": 0, "neutral": 0},
        )
        group_summary[delta.status] = group_summary.get(delta.status, 0) + 1
    return summary


def _delta_issue(delta: RAGMetricDelta) -> dict[str, Any]:
    return {
        "metric": delta.metric,
        "group": delta.group,
        "baseline_value": delta.baseline_value,
        "candidate_value": delta.candidate_value,
        "absolute_delta": delta.absolute_delta,
        "relative_delta": delta.relative_delta,
        "direction": delta.direction,
    }


def _to_float(value: Any) -> float:
    if isinstance(value, bool):
        return 1.0 if value else 0.0
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def _optional_str(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None
