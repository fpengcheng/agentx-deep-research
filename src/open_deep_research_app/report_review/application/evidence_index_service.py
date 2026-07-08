"""Evidence index service for report_review context."""

from __future__ import annotations

import logging
from typing import Any

from open_deep_research_app.core.errors import AppError
from open_deep_research_app.report_review.domain.errors import (
    REPORT_VERSION_NOT_FOUND,
)
from open_deep_research_app.report_review.domain.models import (
    CompositeEvidenceEntry,
    CompositeEvidenceIndex,
)
from open_deep_research_app.report_review.infrastructure.repositories import (
    ReportVersionRepository,
    ReportVersionSourceRepository,
)
from open_deep_research_app.research_runs.infrastructure.repositories import (
    ResearchAttemptRepository,
    ResearchRunRepository,
)

logger = logging.getLogger(__name__)


class EvidenceIndexService:
    def __init__(
        self,
        rv_repo: ReportVersionRepository,
        rv_source_repo: ReportVersionSourceRepository,
        run_repo: ResearchRunRepository,
        attempt_repo: ResearchAttemptRepository,
    ):
        self._rv_repo = rv_repo
        self._rv_source_repo = rv_source_repo
        self._run_repo = run_repo
        self._attempt_repo = attempt_repo

    def build_evidence_index(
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

        return CompositeEvidenceIndex(
            root_run_id=rv.root_run_id,
            report_version_id=report_version_id,
            evidence_index_artifact_id=rv.evidence_index_artifact_id,
            entries=entries,
            canonical_id_map=canonical_id_map,
        )

    def lookup_evidence_ref(
        self,
        report_version_id: str,
        evidence_ref: str,
    ) -> dict[str, Any] | None:
        idx = self.build_evidence_index(report_version_id)
        for entry in idx.entries:
            if entry.evidence_id == evidence_ref:
                return {
                    "evidence_id": entry.evidence_id,
                    "source_run_id": entry.source_run_id,
                    "attempt_id": entry.attempt_id,
                    "chunk_id": entry.chunk_id,
                    "document_id": entry.document_id,
                    "text_snapshot": entry.text_snapshot,
                    "score": entry.score,
                    "citation_index": entry.citation_index,
                }
        return None
