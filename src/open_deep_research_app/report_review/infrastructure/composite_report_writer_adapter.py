"""Composite report writer adapter for report_review context."""

from __future__ import annotations

import hashlib
import json
import logging
from datetime import UTC, datetime

from open_deep_research_app.report_review.domain.models import (
    ReportVersionArtifact,
)
from open_deep_research_app.report_review.infrastructure.repositories import (
    ReportVersionRepository,
)
from open_deep_research_app.workspace.infrastructure.ids import uuid7_str

logger = logging.getLogger(__name__)


class CompositeReportWriterAdapter:
    def __init__(self, db_path=None):
        self._db_path = db_path
        self._rv_repo = ReportVersionRepository(db_path)

    def write_report_artifact(
        self,
        report_version_id: str,
        content_text: str,
        file_path: str | None = None,
    ) -> ReportVersionArtifact:
        rv = self._rv_repo.get(report_version_id)
        if rv is None:
            raise ValueError("REPORT_VERSION_NOT_FOUND")

        content_hash = hashlib.sha256(
            content_text.encode("utf-8")
        ).hexdigest()

        metadata = {
            "report_version_id": report_version_id,
            "workspace_id": rv.workspace_id,
            "root_run_id": rv.root_run_id,
            "version_number": rv.version_number,
            "content_length": len(content_text),
        }

        artifact_id = f"ra_{uuid7_str()}"

        artifact = ReportVersionArtifact(
            artifact_id=artifact_id,
            report_version_id=report_version_id,
            artifact_type="final_report",
            schema_version="1.0",
            content_text=content_text,
            file_path=file_path,
            checksum=content_hash,
            metadata_json=json.dumps(metadata, ensure_ascii=False, sort_keys=True),
            created_at=datetime.now(UTC),
        )

        from open_deep_research_app.report_review.infrastructure.repositories import (
            ReportVersionArtifactRepository,
        )

        artifact_repo = ReportVersionArtifactRepository(self._db_path)
        saved = artifact_repo.create(artifact)

        return saved

    def save_artifact(
        self,
        report_version_id: str,
        artifact_type: str,
        content: dict | str,
        file_path: str | None = None,
    ) -> ReportVersionArtifact:
        rv = self._rv_repo.get(report_version_id)
        if rv is None:
            raise ValueError("REPORT_VERSION_NOT_FOUND")

        content_text: str | None = None
        content_json: str | None = None

        if isinstance(content, str):
            content_text = content
            content_hash = hashlib.sha256(
                content.encode("utf-8")
            ).hexdigest()
        else:
            content_json = json.dumps(content, ensure_ascii=False, sort_keys=True)
            content_hash = hashlib.sha256(
                content_json.encode("utf-8")
            ).hexdigest()

        metadata = {
            "report_version_id": report_version_id,
            "workspace_id": rv.workspace_id,
            "root_run_id": rv.root_run_id,
            "version_number": rv.version_number,
            "artifact_type": artifact_type,
        }

        artifact_id = f"ra_{uuid7_str()}"

        artifact = ReportVersionArtifact(
            artifact_id=artifact_id,
            report_version_id=report_version_id,
            artifact_type=artifact_type,
            schema_version="1.0",
            content_text=content_text,
            content_json=content_json,
            file_path=file_path,
            checksum=content_hash,
            metadata_json=json.dumps(metadata, ensure_ascii=False, sort_keys=True),
            created_at=datetime.now(UTC),
        )

        from open_deep_research_app.report_review.infrastructure.repositories import (
            ReportVersionArtifactRepository,
        )

        artifact_repo = ReportVersionArtifactRepository(self._db_path)
        return artifact_repo.create(artifact)

    def read_report_content(self, report_version_id: str) -> str | None:
        rv = self._rv_repo.get(report_version_id)
        if rv is None:
            return None

        if rv.final_report_artifact_id:
            from open_deep_research_app.report_review.infrastructure.repositories import (
                ReportVersionArtifactRepository,
            )

            artifact_repo = ReportVersionArtifactRepository(self._db_path)
            artifact = artifact_repo.get(rv.final_report_artifact_id)
            if artifact and artifact.content_text:
                return artifact.content_text

        from open_deep_research_app.report_review.infrastructure.repositories import (
            ReportVersionArtifactRepository,
        )

        artifact_repo = ReportVersionArtifactRepository(self._db_path)
        artifacts = artifact_repo.list_by_report_version(report_version_id)
        for a in artifacts:
            if a.artifact_type == "final_report" and a.content_text:
                return a.content_text

        return None
