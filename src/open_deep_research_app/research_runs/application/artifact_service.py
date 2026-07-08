"""ResearchArtifactService — persist artifacts with checksums."""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from open_deep_research_app.research_runs.domain.canonical import (
    calculate_artifact_checksum,
    json_dump,
)
from open_deep_research_app.research_runs.domain.enums import ResearchArtifactType
from open_deep_research_app.research_runs.domain.models import ResearchRunArtifact
from open_deep_research_app.research_runs.infrastructure.repositories import (
    ResearchArtifactRepository,
)
from open_deep_research_app.workspace.infrastructure.ids import uuid7_str

logger = logging.getLogger(__name__)


class ResearchArtifactService:
    def __init__(
        self,
        artifact_repo: ResearchArtifactRepository,
    ) -> None:
        self._artifact_repo = artifact_repo

    def save_artifact(
        self,
        *,
        run_id: str,
        attempt_id: str,
        artifact_type: ResearchArtifactType,
        content_json: dict[str, Any] | None = None,
        content_text: str | None = None,
        file_path: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> ResearchRunArtifact:
        content_json_str = json_dump(content_json) if content_json else None
        content_text_str = content_text or ""

        checksum_payload = content_text_str
        if content_json_str:
            checksum_payload = f"{checksum_payload}|{content_json_str}"
        checksum = calculate_artifact_checksum(checksum_payload)

        now = datetime.now(UTC)

        artifact = ResearchRunArtifact(
            artifact_id=uuid7_str(),
            research_run_id=run_id,
            attempt_id=attempt_id,
            artifact_type=artifact_type,
            schema_version="1.0",
            content_json=content_json_str,
            content_text=content_text_str or None,
            file_path=file_path,
            checksum=checksum,
            metadata_json=json_dump(metadata) if metadata else None,
            created_at=now,
        )

        saved = self._artifact_repo.create(artifact)

        logger.info(
            "artifact_saved",
            extra={
                "artifact_id": saved.artifact_id,
                "artifact_type": saved.artifact_type.value,
                "research_run_id": run_id,
                "attempt_id": attempt_id,
            },
        )
        return saved

    def save_final_report(
        self,
        *,
        run_id: str,
        attempt_id: str,
        report_text: str,
        artifact_dir: Path | str,
    ) -> ResearchRunArtifact:
        artifact_path = Path(artifact_dir) / "final_report.md"
        artifact_path.parent.mkdir(parents=True, exist_ok=True)
        artifact_path.write_text(report_text, encoding="utf-8")

        artifact = self.save_artifact(
            run_id=run_id,
            attempt_id=attempt_id,
            artifact_type=ResearchArtifactType.final_report,
            content_text=report_text,
            file_path=str(artifact_path),
            metadata={"format": "markdown", "size_bytes": len(report_text.encode("utf-8"))},
        )

        logger.info(
            "final_report_saved",
            extra={
                "artifact_id": artifact.artifact_id,
                "research_run_id": run_id,
                "file_path": str(artifact_path),
            },
        )
        return artifact

    def save_engine_result(
        self,
        *,
        run_id: str,
        attempt_id: str,
        engine_result: dict[str, Any],
        artifact_dir: Path | str,
    ) -> ResearchRunArtifact:
        artifact_path = Path(artifact_dir) / "engine_result.json"
        artifact_path.parent.mkdir(parents=True, exist_ok=True)
        serialized = json.dumps(
            engine_result, ensure_ascii=False, indent=2, default=str
        )
        artifact_path.write_text(serialized, encoding="utf-8")

        artifact = self.save_artifact(
            run_id=run_id,
            attempt_id=attempt_id,
            artifact_type=ResearchArtifactType.engine_result,
            content_json=engine_result,
            content_text=serialized,
            file_path=str(artifact_path),
            metadata={
                "format": "json",
                "size_bytes": len(serialized.encode("utf-8")),
            },
        )

        logger.info(
            "engine_result_saved",
            extra={
                "artifact_id": artifact.artifact_id,
                "research_run_id": run_id,
                "file_path": str(artifact_path),
            },
        )
        return artifact

    def save_dag_plan(
        self,
        *,
        run_id: str,
        attempt_id: str,
        dag_plan: dict[str, Any],
        artifact_dir: Path | str,
    ) -> ResearchRunArtifact:
        artifact_path = Path(artifact_dir) / "dag_plan.json"
        artifact_path.parent.mkdir(parents=True, exist_ok=True)
        serialized = json.dumps(dag_plan, ensure_ascii=False, indent=2, default=str)
        artifact_path.write_text(serialized, encoding="utf-8")

        return self.save_artifact(
            run_id=run_id,
            attempt_id=attempt_id,
            artifact_type=ResearchArtifactType.dag_plan,
            content_json=dag_plan,
            content_text=serialized,
            file_path=str(artifact_path),
        )

    def save_coverage_trace(
        self,
        *,
        run_id: str,
        attempt_id: str,
        coverage_trace: dict[str, Any],
        artifact_dir: Path | str,
    ) -> ResearchRunArtifact:
        artifact_path = Path(artifact_dir) / "coverage_trace.json"
        artifact_path.parent.mkdir(parents=True, exist_ok=True)
        serialized = json.dumps(
            coverage_trace, ensure_ascii=False, indent=2, default=str
        )
        artifact_path.write_text(serialized, encoding="utf-8")

        return self.save_artifact(
            run_id=run_id,
            attempt_id=attempt_id,
            artifact_type=ResearchArtifactType.coverage_trace,
            content_json=coverage_trace,
            content_text=serialized,
            file_path=str(artifact_path),
        )

    def save_dag_execution_trace(
        self,
        *,
        run_id: str,
        attempt_id: str,
        execution_trace: dict[str, Any],
        artifact_dir: Path | str,
    ) -> ResearchRunArtifact:
        artifact_path = Path(artifact_dir) / "dag_execution_trace.json"
        artifact_path.parent.mkdir(parents=True, exist_ok=True)
        serialized = json.dumps(
            execution_trace, ensure_ascii=False, indent=2, default=str
        )
        artifact_path.write_text(serialized, encoding="utf-8")

        return self.save_artifact(
            run_id=run_id,
            attempt_id=attempt_id,
            artifact_type=ResearchArtifactType.dag_execution_trace,
            content_json=execution_trace,
            content_text=serialized,
            file_path=str(artifact_path),
        )

    def save_run_manifest(
        self,
        *,
        run_id: str,
        attempt_id: str,
        manifest: dict[str, Any],
        artifact_dir: Path | str,
    ) -> ResearchRunArtifact:
        artifact_path = Path(artifact_dir) / "run_manifest.json"
        artifact_path.parent.mkdir(parents=True, exist_ok=True)
        serialized = json.dumps(
            manifest, ensure_ascii=False, indent=2, default=str
        )
        artifact_path.write_text(serialized, encoding="utf-8")

        return self.save_artifact(
            run_id=run_id,
            attempt_id=attempt_id,
            artifact_type=ResearchArtifactType.run_manifest,
            content_json=manifest,
            content_text=serialized,
            file_path=str(artifact_path),
        )

    def save_failure_diagnostic(
        self,
        *,
        run_id: str,
        attempt_id: str,
        error_code: str,
        error_message: str,
        failure_phase: str,
        artifact_dir: Path | str,
    ) -> ResearchRunArtifact:
        diagnostic = {
            "error_code": error_code,
            "error_message": error_message,
            "failure_phase": failure_phase,
        }
        artifact_path = Path(artifact_dir) / "failure_diagnostic.json"
        artifact_path.parent.mkdir(parents=True, exist_ok=True)
        serialized = json.dumps(diagnostic, ensure_ascii=False, indent=2)
        artifact_path.write_text(serialized, encoding="utf-8")

        return self.save_artifact(
            run_id=run_id,
            attempt_id=attempt_id,
            artifact_type=ResearchArtifactType.failure_diagnostic,
            content_json=diagnostic,
            content_text=serialized,
            file_path=str(artifact_path),
        )
