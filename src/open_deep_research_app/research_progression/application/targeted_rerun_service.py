"""Targeted rerun service for coverage and task reruns."""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime

from open_deep_research_app.core.errors import AppError
from open_deep_research_app.db.app_db import get_connection
from open_deep_research_app.research_progression.application.child_snapshot_compiler import (
    ChildSnapshotCompiler,
)
from open_deep_research_app.research_progression.domain.enums import (
    ResearchRunRelationType,
    SnapshotDerivationType,
)
from open_deep_research_app.research_progression.domain.errors import (
    RESEARCH_RUN_NOT_FOUND,
    TARGETED_COVERAGE_INVALID,
    TARGETED_TASK_INVALID,
)
from open_deep_research_app.research_progression.domain.models import (
    TargetedCoverageRequest,
    TargetedTaskRequest,
)
from open_deep_research_app.research_progression.infrastructure.repositories import (
    ResearchRunRelationRepository,
    SnapshotDerivationRepository,
)
from open_deep_research_app.research_runs.domain.enums import (
    ResearchAttemptStatus,
    ResearchRunEventType,
    ResearchRunStatus,
)
from open_deep_research_app.research_runs.infrastructure.repositories import (
    ResearchAttemptRepository,
    ResearchEventRepository,
    ResearchRunRepository,
)
from open_deep_research_app.workspace.infrastructure.ids import uuid7_str

logger = logging.getLogger(__name__)


class TargetedRerunService:
    def __init__(
        self,
        run_repo: ResearchRunRepository,
        relation_repo: ResearchRunRelationRepository,
        derivation_repo: SnapshotDerivationRepository,
        attempt_repo: ResearchAttemptRepository,
        event_repo: ResearchEventRepository,
        snapshot_compiler: ChildSnapshotCompiler,
    ):
        self._run_repo = run_repo
        self._relation_repo = relation_repo
        self._derivation_repo = derivation_repo
        self._attempt_repo = attempt_repo
        self._event_repo = event_repo
        self._snapshot_compiler = snapshot_compiler

    def create_coverage_rerun(
        self, request: TargetedCoverageRequest
    ) -> dict:
        run = self._run_repo.get(request.research_run_id)
        if run is None:
            raise AppError(
                code=RESEARCH_RUN_NOT_FOUND,
                message="Research run not found.",
                status_code=404,
            )

        if not request.target_coverage_ids:
            raise AppError(
                code=TARGETED_COVERAGE_INVALID,
                message="At least one target coverage ID is required.",
                status_code=400,
            )

        parent_rel = self._relation_repo.get_parent(request.research_run_id)
        root_run_id = parent_rel.root_run_id if parent_rel else request.research_run_id

        now = datetime.now(UTC)
        now_iso = now.isoformat()
        child_run_id = uuid7_str()
        child_snapshot_id = uuid7_str()
        child_attempt_id = uuid7_str()
        derivation_id = uuid7_str()
        event_id = uuid7_str()

        snapshot_row = self._snapshot_compiler.build_child_snapshot_row(
            parent_run_id=request.research_run_id,
            child_snapshot_id=child_snapshot_id,
            target_coverage_ids=request.target_coverage_ids,
        )

        target_coverage_ids_json = json.dumps(
            request.target_coverage_ids, sort_keys=True
        )

        with get_connection() as conn:
            conn.execute(
                """INSERT INTO research_input_snapshots
                   (snapshot_id, schema_version, compiler_version, workspace_id,
                    research_plan_id, plan_version_id, plan_content_hash,
                    coverage_plan_id, coverage_version_id, coverage_content_hash,
                    settings_version_id, source_scope_json,
                    research_brief_override, coverage_plan_override_json,
                    coverage_dependency_order_json, compile_diagnostics_json,
                    checksum, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    snapshot_row["snapshot_id"],
                    snapshot_row["schema_version"],
                    snapshot_row["compiler_version"],
                    snapshot_row["workspace_id"],
                    snapshot_row["research_plan_id"],
                    snapshot_row["plan_version_id"],
                    snapshot_row["plan_content_hash"],
                    snapshot_row["coverage_plan_id"],
                    snapshot_row["coverage_version_id"],
                    snapshot_row["coverage_content_hash"],
                    snapshot_row["settings_version_id"],
                    json.dumps(snapshot_row["source_scope"], sort_keys=True),
                    snapshot_row["research_brief_override"],
                    json.dumps(snapshot_row["coverage_plan_override"], sort_keys=True),
                    json.dumps(snapshot_row["coverage_dependency_order"], sort_keys=True),
                    json.dumps(snapshot_row["compile_diagnostics"], sort_keys=True),
                    snapshot_row["checksum"],
                    snapshot_row["created_at"],
                ),
            )

            conn.execute(
                """INSERT INTO research_snapshot_derivations
                   (derivation_id, source_run_id, parent_snapshot_id,
                    child_snapshot_id, derivation_type, target_coverage_ids_json,
                    included_coverage_ids_json, dependency_closure_json,
                    source_task_ids_json, task_seed_json,
                    parent_state_summary_json, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    derivation_id,
                    request.research_run_id,
                    run.snapshot_id,
                    child_snapshot_id,
                    SnapshotDerivationType.targeted_coverage.value,
                    target_coverage_ids_json,
                    target_coverage_ids_json,
                    "[]",
                    "[]",
                    "{}",
                    "{}",
                    now_iso,
                ),
            )

            conn.execute(
                """INSERT INTO research_runs
                   (research_run_id, workspace_id, snapshot_id, conversation_id,
                    trigger_message_id, result_message_id, status, outcome,
                    current_attempt_id, current_attempt_number, idempotency_key,
                    final_report_artifact_id, latest_error_code, latest_error_message,
                    created_at, updated_at, started_at, completed_at, canceled_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    child_run_id,
                    run.workspace_id,
                    child_snapshot_id,
                    None,
                    None,
                    None,
                    ResearchRunStatus.queued.value,
                    None,
                    child_attempt_id,
                    1,
                    None,
                    None,
                    None,
                    None,
                    now_iso,
                    now_iso,
                    None,
                    None,
                    None,
                ),
            )

            conn.execute(
                """INSERT INTO research_attempts
                   (attempt_id, research_run_id, attempt_number, status,
                    worker_id, heartbeat_at, snapshot_checksum,
                    snapshot_schema_version, compiler_version, engine_version,
                    evidence_store_path, trace_dir, artifact_dir,
                    error_code, error_message, failure_phase, metrics_json,
                    created_at, started_at, finished_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    child_attempt_id,
                    child_run_id,
                    1,
                    ResearchAttemptStatus.queued.value,
                    None,
                    None,
                    snapshot_row["checksum"],
                    snapshot_row["schema_version"],
                    snapshot_row["compiler_version"],
                    None,
                    None,
                    None,
                    None,
                    None,
                    None,
                    None,
                    None,
                    now_iso,
                    None,
                    None,
                ),
            )

            conn.execute(
                """INSERT INTO research_run_relations
                   (root_run_id, parent_run_id, child_run_id, relation_type,
                    target_coverage_ids_json, source_task_ids_json, rerun_reason,
                    created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    root_run_id,
                    request.research_run_id,
                    child_run_id,
                    ResearchRunRelationType.coverage_rerun.value,
                    target_coverage_ids_json,
                    "[]",
                    request.reason,
                    now_iso,
                ),
            )

            conn.execute(
                """INSERT INTO research_run_events
                   (event_id, research_run_id, attempt_id, sequence_number,
                    event_type, phase, payload_json, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    event_id,
                    child_run_id,
                    child_attempt_id,
                    0,
                    ResearchRunEventType.run_queued.value,
                    None,
                    None,
                    now_iso,
                ),
            )

            conn.commit()

        logger.info(
            "coverage_rerun_created",
            extra={
                "parent_run_id": request.research_run_id,
                "child_run_id": child_run_id,
                "child_snapshot_id": child_snapshot_id,
                "child_attempt_id": child_attempt_id,
                "derivation_id": derivation_id,
                "target_coverage_ids": request.target_coverage_ids,
            },
        )

        return {
            "child_run_id": child_run_id,
            "child_snapshot_id": child_snapshot_id,
            "child_attempt_id": child_attempt_id,
            "derivation_id": derivation_id,
            "target_coverage_ids": request.target_coverage_ids,
        }

    def create_task_rerun(
        self, request: TargetedTaskRequest
    ) -> dict:
        run = self._run_repo.get(request.research_run_id)
        if run is None:
            raise AppError(
                code=RESEARCH_RUN_NOT_FOUND,
                message="Research run not found.",
                status_code=404,
            )

        if not request.source_task_ids:
            raise AppError(
                code=TARGETED_TASK_INVALID,
                message="At least one target task ID is required.",
                status_code=400,
            )

        parent_rel = self._relation_repo.get_parent(request.research_run_id)
        root_run_id = parent_rel.root_run_id if parent_rel else request.research_run_id

        now = datetime.now(UTC)
        now_iso = now.isoformat()
        child_run_id = uuid7_str()
        child_snapshot_id = uuid7_str()
        child_attempt_id = uuid7_str()
        derivation_id = uuid7_str()
        event_id = uuid7_str()

        snapshot_row = self._snapshot_compiler.build_child_snapshot_row(
            parent_run_id=request.research_run_id,
            child_snapshot_id=child_snapshot_id,
            source_task_ids=request.source_task_ids,
        )

        source_task_ids_json = json.dumps(
            request.source_task_ids, sort_keys=True
        )

        with get_connection() as conn:
            conn.execute(
                """INSERT INTO research_input_snapshots
                   (snapshot_id, schema_version, compiler_version, workspace_id,
                    research_plan_id, plan_version_id, plan_content_hash,
                    coverage_plan_id, coverage_version_id, coverage_content_hash,
                    settings_version_id, source_scope_json,
                    research_brief_override, coverage_plan_override_json,
                    coverage_dependency_order_json, compile_diagnostics_json,
                    checksum, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    snapshot_row["snapshot_id"],
                    snapshot_row["schema_version"],
                    snapshot_row["compiler_version"],
                    snapshot_row["workspace_id"],
                    snapshot_row["research_plan_id"],
                    snapshot_row["plan_version_id"],
                    snapshot_row["plan_content_hash"],
                    snapshot_row["coverage_plan_id"],
                    snapshot_row["coverage_version_id"],
                    snapshot_row["coverage_content_hash"],
                    snapshot_row["settings_version_id"],
                    json.dumps(snapshot_row["source_scope"], sort_keys=True),
                    snapshot_row["research_brief_override"],
                    json.dumps(snapshot_row["coverage_plan_override"], sort_keys=True),
                    json.dumps(snapshot_row["coverage_dependency_order"], sort_keys=True),
                    json.dumps(snapshot_row["compile_diagnostics"], sort_keys=True),
                    snapshot_row["checksum"],
                    snapshot_row["created_at"],
                ),
            )

            conn.execute(
                """INSERT INTO research_snapshot_derivations
                   (derivation_id, source_run_id, parent_snapshot_id,
                    child_snapshot_id, derivation_type, target_coverage_ids_json,
                    included_coverage_ids_json, dependency_closure_json,
                    source_task_ids_json, task_seed_json,
                    parent_state_summary_json, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    derivation_id,
                    request.research_run_id,
                    run.snapshot_id,
                    child_snapshot_id,
                    SnapshotDerivationType.targeted_task.value,
                    "[]",
                    "[]",
                    "[]",
                    source_task_ids_json,
                    "{}",
                    "{}",
                    now_iso,
                ),
            )

            conn.execute(
                """INSERT INTO research_runs
                   (research_run_id, workspace_id, snapshot_id, conversation_id,
                    trigger_message_id, result_message_id, status, outcome,
                    current_attempt_id, current_attempt_number, idempotency_key,
                    final_report_artifact_id, latest_error_code, latest_error_message,
                    created_at, updated_at, started_at, completed_at, canceled_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    child_run_id,
                    run.workspace_id,
                    child_snapshot_id,
                    None,
                    None,
                    None,
                    ResearchRunStatus.queued.value,
                    None,
                    child_attempt_id,
                    1,
                    None,
                    None,
                    None,
                    None,
                    now_iso,
                    now_iso,
                    None,
                    None,
                    None,
                ),
            )

            conn.execute(
                """INSERT INTO research_attempts
                   (attempt_id, research_run_id, attempt_number, status,
                    worker_id, heartbeat_at, snapshot_checksum,
                    snapshot_schema_version, compiler_version, engine_version,
                    evidence_store_path, trace_dir, artifact_dir,
                    error_code, error_message, failure_phase, metrics_json,
                    created_at, started_at, finished_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    child_attempt_id,
                    child_run_id,
                    1,
                    ResearchAttemptStatus.queued.value,
                    None,
                    None,
                    snapshot_row["checksum"],
                    snapshot_row["schema_version"],
                    snapshot_row["compiler_version"],
                    None,
                    None,
                    None,
                    None,
                    None,
                    None,
                    None,
                    None,
                    now_iso,
                    None,
                    None,
                ),
            )

            conn.execute(
                """INSERT INTO research_run_relations
                   (root_run_id, parent_run_id, child_run_id, relation_type,
                    target_coverage_ids_json, source_task_ids_json, rerun_reason,
                    created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    root_run_id,
                    request.research_run_id,
                    child_run_id,
                    ResearchRunRelationType.task_rerun.value,
                    "[]",
                    source_task_ids_json,
                    request.reason,
                    now_iso,
                ),
            )

            conn.execute(
                """INSERT INTO research_run_events
                   (event_id, research_run_id, attempt_id, sequence_number,
                    event_type, phase, payload_json, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    event_id,
                    child_run_id,
                    child_attempt_id,
                    0,
                    ResearchRunEventType.run_queued.value,
                    None,
                    None,
                    now_iso,
                ),
            )

            conn.commit()

        logger.info(
            "task_rerun_created",
            extra={
                "parent_run_id": request.research_run_id,
                "child_run_id": child_run_id,
                "child_snapshot_id": child_snapshot_id,
                "child_attempt_id": child_attempt_id,
                "derivation_id": derivation_id,
                "source_task_ids": request.source_task_ids,
            },
        )

        return {
            "child_run_id": child_run_id,
            "child_snapshot_id": child_snapshot_id,
            "child_attempt_id": child_attempt_id,
            "derivation_id": derivation_id,
            "source_task_ids": request.source_task_ids,
        }
