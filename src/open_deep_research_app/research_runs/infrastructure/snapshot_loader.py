"""SnapshotLoader — load and validate a snapshot for execution."""

from __future__ import annotations

import hashlib
import logging
from typing import Any

from open_deep_research.coverage.schemas import CoveragePlan
from open_deep_research_app.core.errors import AppError
from open_deep_research_app.research_control.domain.canonical import canonical_json
from open_deep_research_app.research_control.infrastructure.repositories import (
    SnapshotRepository,
)
from open_deep_research_app.research_runs.domain.models import (
    FrozenSourceReference,
    ResearchExecutionInput,
)

logger = logging.getLogger(__name__)

VALID_SCHEMA_VERSION = "1.0"
VALID_COMPILER_VERSIONS = {"phase4-compiler-v1"}


class SnapshotLoader:
    def __init__(
        self,
        snapshot_repo: SnapshotRepository,
    ):
        self._snapshot_repo = snapshot_repo

    def load_for_execution(
        self,
        *,
        workspace_id: str,
        snapshot_id: str,
        research_run_id: str,
        attempt_id: str,
        evidence_store_path: str = "",
        trace_dir: str = "",
        artifact_dir: str = "",
    ) -> ResearchExecutionInput:
        snapshot = self._snapshot_repo.get(workspace_id, snapshot_id)
        if snapshot is None:
            raise AppError(
                code="SNAPSHOT_NOT_FOUND",
                message=f"Snapshot {snapshot_id} not found in workspace {workspace_id}.",
                status_code=404,
            )

        if snapshot.schema_version != VALID_SCHEMA_VERSION:
            raise AppError(
                code="SNAPSHOT_SCHEMA_VERSION_MISMATCH",
                message=(
                    f"Snapshot schema version {snapshot.schema_version} is not "
                    f"supported. Expected {VALID_SCHEMA_VERSION}."
                ),
                status_code=400,
            )

        if snapshot.compiler_version not in VALID_COMPILER_VERSIONS:
            raise AppError(
                code="SNAPSHOT_COMPILER_VERSION_MISMATCH",
                message=(
                    f"Snapshot compiler version {snapshot.compiler_version} is not "
                    f"supported. Expected one of {VALID_COMPILER_VERSIONS}."
                ),
                status_code=400,
            )

        checksum_payload: dict[str, Any] = {
            "schema_version": snapshot.schema_version,
            "compiler_version": snapshot.compiler_version,
            "workspace_id": snapshot.workspace_id,
            "plan_version_id": snapshot.plan_version_id,
            "plan_content_hash": snapshot.plan_content_hash,
            "coverage_version_id": snapshot.coverage_version_id,
            "coverage_content_hash": snapshot.coverage_content_hash,
            "settings_version_id": snapshot.settings_version_id,
            "source_scope": snapshot.source_scope.model_dump(mode="json"),
            "research_brief_override": snapshot.research_brief_override,
            "coverage_plan_override": snapshot.coverage_plan_override,
            "coverage_dependency_order": snapshot.coverage_dependency_order,
            "coverage_id_map": snapshot.coverage_plan_override.get("coverage_id_map", {}),
        }
        recomputed_checksum = hashlib.sha256(
            canonical_json(checksum_payload).encode("utf-8")
        ).hexdigest()

        # Backward compat: try with source_policy added
        if recomputed_checksum != snapshot.checksum:
            checksum_payload_with_sp = dict(checksum_payload)
            checksum_payload_with_sp["source_policy"] = snapshot.source_policy.model_dump(mode="json")
            recomputed_checksum_sp = hashlib.sha256(
                canonical_json(checksum_payload_with_sp).encode("utf-8")
            ).hexdigest()
            if recomputed_checksum_sp != snapshot.checksum:
                raise AppError(
                    code="SNAPSHOT_CHECKSUM_MISMATCH",
                    message="Snapshot checksum verification failed. The snapshot may have been tampered with.",
                    status_code=400,
                )
            recomputed_checksum = recomputed_checksum_sp

        coverage_plan_override = snapshot.coverage_plan_override
        coverage_plan_raw = dict(coverage_plan_override)
        coverage_id_map = coverage_plan_raw.pop("coverage_id_map", {})
        if not isinstance(coverage_id_map, dict):
            raise AppError(
                code="SNAPSHOT_INVALID_COVERAGE_ID_MAP",
                message="Snapshot coverage_id_map is missing or invalid.",
                status_code=400,
            )

        coverage_plan_raw.setdefault(
            "research_brief", snapshot.research_brief_override
        )

        try:
            CoveragePlan(**coverage_plan_raw)
        except Exception as exc:
            raise AppError(
                code="SNAPSHOT_INVALID_COVERAGE_PLAN",
                message=f"Snapshot coverage_plan_override is not a valid CoveragePlan: {exc}",
                status_code=400,
            ) from exc

        frozen_sources = [
            FrozenSourceReference(
                workspace_source_id=src.workspace_source_id,
                document_id=src.document_id,
                source_type=src.source_type,
                source_title=src.source_title,
            )
            for src in snapshot.source_scope.sources
        ]

        source_policy = snapshot.source_policy
        retrieval_mode = source_policy.retrieval_mode
        allow_external_search = source_policy.allow_external_search

        if retrieval_mode == "workspace_only":
            allow_external_search = False
        elif retrieval_mode in {"external_allowed", "web_for_gaps"}:
            allow_external_search = True

        frozen_document_ids = [
            src.document_id for src in frozen_sources if src.document_id
        ]

        return ResearchExecutionInput(
            research_run_id=research_run_id,
            attempt_id=attempt_id,
            workspace_id=workspace_id,
            snapshot_id=snapshot_id,
            settings_version_id=snapshot.settings_version_id,
            snapshot_checksum=snapshot.checksum,
            snapshot_schema_version=snapshot.schema_version,
            compiler_version=snapshot.compiler_version,
            research_brief=snapshot.research_brief_override,
            coverage_plan=coverage_plan_raw,
            coverage_id_map=coverage_id_map,
            coverage_dependency_order=snapshot.coverage_dependency_order,
            frozen_sources=frozen_sources,
            allow_external_search=allow_external_search,
            source_policy=source_policy,
            frozen_document_ids=frozen_document_ids,
            evidence_store_path=evidence_store_path,
            trace_dir=trace_dir,
            artifact_dir=artifact_dir,
        )
