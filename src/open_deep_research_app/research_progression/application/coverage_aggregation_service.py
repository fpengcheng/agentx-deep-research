"""Coverage aggregation service for composite report views."""

from __future__ import annotations

import logging
from typing import Any

from open_deep_research_app.core.errors import AppError
from open_deep_research_app.research_progression.domain.errors import (
    REPORT_VERSION_NOT_FOUND,
)
from open_deep_research_app.research_progression.domain.models import (
    CompositeCoverageItem,
    CompositeCoverageTrace,
    CompositeEvidenceEntry,
    CompositeEvidenceIndex,
)
from open_deep_research_app.research_progression.infrastructure.coverage_trace_reader import (
    CoverageTraceReader,
)
from open_deep_research_app.research_progression.infrastructure.repositories import (
    ReportVersionRepository,
    ReportVersionSourceRepository,
)
from open_deep_research_app.research_runs.infrastructure.repositories import (
    ResearchArtifactRepository,
    ResearchAttemptRepository,
    ResearchRunRepository,
)

logger = logging.getLogger(__name__)


class CoverageAggregationService:
    def __init__(
        self,
        run_repo: ResearchRunRepository,
        attempt_repo: ResearchAttemptRepository,
        artifact_repo: ResearchArtifactRepository,
        rv_repo: ReportVersionRepository,
        rv_source_repo: ReportVersionSourceRepository,
        coverage_trace_reader: CoverageTraceReader,
    ):
        self._run_repo = run_repo
        self._attempt_repo = attempt_repo
        self._artifact_repo = artifact_repo
        self._rv_repo = rv_repo
        self._rv_source_repo = rv_source_repo
        self._coverage_trace_reader = coverage_trace_reader

    def build_composite_coverage(
        self, report_version_id: str
    ) -> CompositeCoverageTrace:
        rv = self._rv_repo.get(report_version_id)
        if rv is None:
            raise AppError(
                code=REPORT_VERSION_NOT_FOUND,
                message="Report version not found.",
                status_code=404,
            )

        sources = self._rv_source_repo.list_by_report_version(report_version_id)

        all_items: dict[str, CompositeCoverageItem] = {}
        dependency_graph: dict[str, Any] = {}

        for src in sources:
            run = self._run_repo.get(src.research_run_id)
            if run is None:
                continue

            attempts = self._attempt_repo.list_by_run(src.research_run_id)
            for attempt in attempts:
                if attempt.attempt_id != src.attempt_id:
                    continue
                if not attempt.trace_dir:
                    continue

                trace = self._coverage_trace_reader.read_coverage_trace(
                    attempt.trace_dir
                )
                items = trace.get("items", []) if isinstance(trace, dict) else []

                for item in items:
                    if not isinstance(item, dict):
                        continue
                    key = item.get("item_key", "")
                    if not key:
                        continue

                    if key not in all_items:
                        all_items[key] = CompositeCoverageItem(
                            coverage_item_id=item.get("coverage_item_id", ""),
                            item_key=key,
                            title=item.get("title", ""),
                            description=item.get("description", ""),
                            category=item.get("category", ""),
                            priority=item.get("priority", ""),
                            status=item.get("status", "pending"),
                            evidence_count=item.get("evidence_count", 0),
                            source_run_ids=[src.research_run_id],
                            parent_item_keys=item.get("parent_item_keys", []),
                        )
                    else:
                        existing = all_items[key]
                        if src.research_run_id not in existing.source_run_ids:
                            existing.source_run_ids.append(src.research_run_id)
                        existing.evidence_count += item.get("evidence_count", 0)

                dg = trace.get("dependency_graph", {})
                if isinstance(dg, dict):
                    for k, v in dg.items():
                        if k not in dependency_graph:
                            dependency_graph[k] = v

        coverage_summary = {
            "total_items": len(all_items),
            "total_evidence": sum(item.evidence_count for item in all_items.values()),
            "source_run_count": len(sources),
            "status_distribution": self._status_distribution(all_items),
        }

        return CompositeCoverageTrace(
            root_run_id=rv.root_run_id,
            report_version_id=report_version_id,
            composite_coverage_artifact_id=rv.composite_coverage_artifact_id,
            items=list(all_items.values()),
            dependency_graph=dependency_graph,
            coverage_summary=coverage_summary,
        )

    def build_composite_evidence_index(
        self, report_version_id: str
    ) -> CompositeEvidenceIndex:
        rv = self._rv_repo.get(report_version_id)
        if rv is None:
            raise AppError(
                code=REPORT_VERSION_NOT_FOUND,
                message="Report version not found.",
                status_code=404,
            )

        sources = self._rv_source_repo.list_by_report_version(report_version_id)
        entries: list[CompositeEvidenceEntry] = []
        canonical_id_map: dict[str, str] = {}

        for src in sources:
            run = self._run_repo.get(src.research_run_id)
            if run is None:
                continue

            attempts = self._attempt_repo.list_by_run(src.research_run_id)
            for attempt in attempts:
                if attempt.attempt_id != src.attempt_id:
                    continue
                if not attempt.trace_dir:
                    continue

                pack = self._coverage_trace_reader.read_coverage_evidence_pack(
                    attempt.trace_dir
                )
                evidence_items = (
                    pack.get("evidence", [])
                    if isinstance(pack, dict)
                    else []
                )

                for ev in evidence_items:
                    if not isinstance(ev, dict):
                        continue
                    evidence_id = ev.get("evidence_id", "")
                    chunk_id = ev.get("chunk_id", "")
                    if not evidence_id or not chunk_id:
                        continue

                    entry = CompositeEvidenceEntry(
                        evidence_id=evidence_id,
                        source_run_id=src.research_run_id,
                        attempt_id=src.attempt_id,
                        chunk_id=chunk_id,
                        document_id=ev.get("document_id", ""),
                        text_snapshot=ev.get("text", ""),
                        score=ev.get("score", 0.0),
                        citation_index=ev.get("citation_index"),
                        coverage_item_keys=ev.get("coverage_item_keys", []),
                    )
                    entries.append(entry)

                    canonical_key = f"{src.research_run_id}:{evidence_id}"
                    canonical_id_map[canonical_key] = evidence_id

        return CompositeEvidenceIndex(
            root_run_id=rv.root_run_id,
            report_version_id=report_version_id,
            evidence_index_artifact_id=rv.evidence_index_artifact_id,
            entries=entries,
            canonical_id_map=canonical_id_map,
        )

    @staticmethod
    def _status_distribution(
        items: dict[str, CompositeCoverageItem],
    ) -> dict[str, int]:
        dist: dict[str, int] = {}
        for item in items.values():
            status = item.status
            dist[status] = dist.get(status, 0) + 1
        return dist
