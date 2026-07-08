"""Child snapshot compiler for research progression derivations."""

from __future__ import annotations

import hashlib
import json
import logging
from datetime import UTC, datetime
from typing import Any

from open_deep_research_app.core.errors import AppError
from open_deep_research_app.research_control.domain.canonical import canonical_json
from open_deep_research_app.research_control.infrastructure.repositories import (
    SnapshotRepository,
)
from open_deep_research_app.research_progression.domain.enums import (
    SnapshotDerivationType,
)
from open_deep_research_app.research_progression.domain.errors import (
    DERIVATION_TARGET_INVALID,
    RESEARCH_RUN_NOT_FOUND,
    SNAPSHOT_DERIVATION_NOT_FOUND,
)
from open_deep_research_app.research_progression.infrastructure.repositories import (
    SnapshotDerivationRepository,
)
from open_deep_research_app.research_runs.infrastructure.repositories import (
    ResearchRunRepository,
)

logger = logging.getLogger(__name__)


class ChildSnapshotCompiler:
    def __init__(
        self,
        run_repo: ResearchRunRepository,
        snapshot_repo: SnapshotRepository,
        derivation_repo: SnapshotDerivationRepository,
    ):
        self._run_repo = run_repo
        self._snapshot_repo = snapshot_repo
        self._derivation_repo = derivation_repo

    def compile_child_snapshot(
        self, derivation_id: str
    ) -> dict[str, Any]:
        derivation = self._derivation_repo.get(derivation_id)
        if derivation is None:
            raise AppError(
                code=SNAPSHOT_DERIVATION_NOT_FOUND,
                message="Snapshot derivation not found.",
                status_code=404,
            )

        source_run = self._run_repo.get(derivation.source_run_id)
        if source_run is None:
            raise AppError(
                code=RESEARCH_RUN_NOT_FOUND,
                message="Source research run not found.",
                status_code=404,
            )

        parent_snapshot = self._snapshot_repo.get(
            source_run.workspace_id, derivation.parent_snapshot_id
        )

        overrides: dict[str, Any] = {}

        if derivation.derivation_type == SnapshotDerivationType.targeted_coverage:
            target_ids = json.loads(derivation.target_coverage_ids_json)
            if not target_ids:
                raise AppError(
                    code=DERIVATION_TARGET_INVALID,
                    message="No target coverage IDs in derivation.",
                    status_code=400,
                )
            overrides["target_coverage_ids"] = target_ids
            overrides["derivation_type"] = "targeted_coverage"
        else:
            task_ids = json.loads(derivation.source_task_ids_json)
            if not task_ids:
                raise AppError(
                    code=DERIVATION_TARGET_INVALID,
                    message="No source task IDs in derivation.",
                    status_code=400,
                )
            overrides["source_task_ids"] = task_ids
            overrides["derivation_type"] = "targeted_task"

        return {
            "child_snapshot_id": derivation.child_snapshot_id,
            "derivation_id": derivation.derivation_id,
            "derivation_type": derivation.derivation_type.value,
            "source_run_id": derivation.source_run_id,
            "workspace_id": source_run.workspace_id,
            "parent_snapshot_ref": {
                "snapshot_id": derivation.parent_snapshot_id,
            },
            "overrides": overrides if parent_snapshot else {"error": "parent_snapshot_not_found"},
        }

    def build_child_snapshot_row(
        self,
        parent_run_id: str,
        child_snapshot_id: str,
        target_coverage_ids: list[str] | None = None,
        source_task_ids: list[str] | None = None,
    ) -> dict[str, Any]:
        source_run = self._run_repo.get(parent_run_id)
        if source_run is None:
            raise AppError(
                code=RESEARCH_RUN_NOT_FOUND,
                message="Source research run not found.",
                status_code=404,
            )

        parent_snapshot = self._snapshot_repo.get(
            source_run.workspace_id, source_run.snapshot_id
        )
        if parent_snapshot is None:
            raise AppError(
                code=RESEARCH_RUN_NOT_FOUND,
                message="Parent snapshot not found.",
                status_code=404,
            )

        now = datetime.now(UTC)

        if target_coverage_ids:
            dep_order = [
                cid for cid in parent_snapshot.coverage_dependency_order
                if cid in target_coverage_ids
            ]
            coverage_plan_override = dict(parent_snapshot.coverage_plan_override)
            coverage_plan_override["target_coverage_ids"] = target_coverage_ids
            coverage_plan_override["derivation_type"] = "targeted_coverage"
        else:
            dep_order = list(parent_snapshot.coverage_dependency_order)
            coverage_plan_override = dict(parent_snapshot.coverage_plan_override)
            coverage_plan_override["source_task_ids"] = source_task_ids or []
            coverage_plan_override["derivation_type"] = "targeted_task"

        compile_diagnostics = [
            d.model_dump(mode="json") for d in parent_snapshot.compile_diagnostics
        ]
        source_scope = parent_snapshot.source_scope.model_dump(mode="json")

        checksum_payload = {
            "schema_version": parent_snapshot.schema_version,
            "compiler_version": parent_snapshot.compiler_version,
            "parent_run_id": parent_run_id,
            "child_snapshot_id": child_snapshot_id,
            "workspace_id": parent_snapshot.workspace_id,
            "plan_version_id": parent_snapshot.plan_version_id,
            "plan_content_hash": parent_snapshot.plan_content_hash,
            "coverage_version_id": parent_snapshot.coverage_version_id,
            "coverage_content_hash": parent_snapshot.coverage_content_hash,
            "settings_version_id": parent_snapshot.settings_version_id,
            "source_scope": source_scope,
            "research_brief_override": parent_snapshot.research_brief_override,
            "coverage_plan_override": coverage_plan_override,
            "coverage_dependency_order": dep_order,
            "coverage_id_map": coverage_plan_override.get("coverage_id_map", {}),
        }
        checksum = hashlib.sha256(
            canonical_json(checksum_payload).encode("utf-8")
        ).hexdigest()

        return {
            "snapshot_id": child_snapshot_id,
            "schema_version": parent_snapshot.schema_version,
            "compiler_version": parent_snapshot.compiler_version,
            "workspace_id": parent_snapshot.workspace_id,
            "research_plan_id": parent_snapshot.research_plan_id,
            "plan_version_id": parent_snapshot.plan_version_id,
            "plan_content_hash": parent_snapshot.plan_content_hash,
            "coverage_plan_id": parent_snapshot.coverage_plan_id,
            "coverage_version_id": parent_snapshot.coverage_version_id,
            "coverage_content_hash": parent_snapshot.coverage_content_hash,
            "settings_version_id": parent_snapshot.settings_version_id,
            "source_scope": source_scope,
            "research_brief_override": parent_snapshot.research_brief_override,
            "coverage_plan_override": coverage_plan_override,
            "coverage_dependency_order": dep_order,
            "compile_diagnostics": compile_diagnostics,
            "checksum": checksum,
            "created_at": now.isoformat(),
        }
