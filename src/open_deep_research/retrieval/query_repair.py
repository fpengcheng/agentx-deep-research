"""Deterministic repair-query planning for evidence-centric task retrieval."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from open_deep_research.dag.task_schema import ResearchTask
from open_deep_research.evidence.sufficiency import SufficiencyResult
from open_deep_research.retrieval.query_constraints import (
    requires_peer_reviewed_journal_sources,
)


@dataclass
class QueryRepairPlan:
    """One bounded query repair decision."""

    should_repair: bool
    query: str | None
    reason: str
    source_hints: list[str] = field(default_factory=list)
    gap_label: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class QueryRepairPlanner:
    """Create low-cost follow-up queries when task evidence is weak or missing."""

    def plan(
        self,
        *,
        task: ResearchTask,
        current_query: str,
        sufficiency: SufficiencyResult,
        attempted_queries: list[str],
        task_source_text: str = "",
    ) -> QueryRepairPlan:
        if sufficiency.label == "sufficient":
            return QueryRepairPlan(
                should_repair=False,
                query=None,
                reason="Evidence is sufficient; no repair query needed.",
                gap_label=sufficiency.label,
            )

        source_hints = self._source_hints(task=task, task_source_text=task_source_text)
        components = [
            task.objective,
            task.query,
            " ".join(task.coverage_ids),
            sufficiency.reason,
            *source_hints,
            "independent full text evidence",
        ]
        query = _normalize_query(" ".join(part for part in components if part))
        attempted = {_normalize_query(query) for query in attempted_queries if query}
        if query in attempted:
            query = _normalize_query(
                " ".join(
                    part
                    for part in [
                        current_query,
                        sufficiency.label,
                        "additional independent source",
                        *source_hints,
                    ]
                    if part
                )
            )
        if query in attempted:
            return QueryRepairPlan(
                should_repair=False,
                query=None,
                reason="Repair query would duplicate an earlier retrieval round.",
                source_hints=source_hints,
                gap_label=sufficiency.label,
            )
        return QueryRepairPlan(
            should_repair=True,
            query=query,
            reason=(
                f"Evidence sufficiency is {sufficiency.label}: "
                f"{sufficiency.reason}"
            ),
            source_hints=source_hints,
            gap_label=sufficiency.label,
        )

    def _source_hints(
        self,
        *,
        task: ResearchTask,
        task_source_text: str,
    ) -> list[str]:
        hints: list[str] = []
        preferred = {family.strip().lower() for family in task.preferred_source_families}
        if requires_peer_reviewed_journal_sources(task_source_text):
            hints.extend(["peer-reviewed journal article", "DOI"])
        if "official_doc" in preferred:
            hints.append("official report primary source")
        if "code" in preferred:
            hints.append("repository source code")
        return hints


def _normalize_query(value: str, *, max_chars: int = 320) -> str:
    normalized = " ".join((value or "").split())
    if len(normalized) <= max_chars:
        return normalized
    return normalized[:max_chars].rsplit(" ", 1)[0].strip() or normalized[:max_chars]
