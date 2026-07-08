"""Report path resolver for report_review context."""

from __future__ import annotations

import logging
from pathlib import Path

from open_deep_research_app.storage.paths import get_workspace_root

logger = logging.getLogger(__name__)


class ReportPathResolver:
    def __init__(self, db_path=None):
        self._db_path = db_path

    def resolve_report_file_path(self, report_version_id: str) -> Path | None:
        from open_deep_research_app.report_review.infrastructure.repositories import (
            ReportVersionArtifactRepository,
            ReportVersionRepository,
        )

        rv_repo = ReportVersionRepository(self._db_path)
        rv = rv_repo.get(report_version_id)
        if rv is None:
            return None

        artifact_repo = ReportVersionArtifactRepository(self._db_path)
        artifacts = artifact_repo.list_by_report_version(report_version_id)
        for a in artifacts:
            if a.file_path:
                return Path(a.file_path)

        workspace_root = get_workspace_root()
        return (
            workspace_root
            / "workspace"
            / rv.workspace_id
            / "reports"
            / f"{report_version_id}.md"
        )

    def resolve_evidence_index_path(
        self, report_version_id: str
    ) -> Path | None:
        from open_deep_research_app.report_review.infrastructure.repositories import (
            ReportVersionRepository,
        )

        rv_repo = ReportVersionRepository(self._db_path)
        rv = rv_repo.get(report_version_id)
        if rv is None:
            return None

        workspace_root = get_workspace_root()
        return (
            workspace_root
            / "workspace"
            / rv.workspace_id
            / "evidence"
            / f"{report_version_id}_index.json"
        )

    def resolve_coverage_path(
        self, report_version_id: str
    ) -> Path | None:
        from open_deep_research_app.report_review.infrastructure.repositories import (
            ReportVersionRepository,
        )

        rv_repo = ReportVersionRepository(self._db_path)
        rv = rv_repo.get(report_version_id)
        if rv is None:
            return None

        workspace_root = get_workspace_root()
        return (
            workspace_root
            / "workspace"
            / rv.workspace_id
            / "coverage"
            / f"{report_version_id}_composite.json"
        )
