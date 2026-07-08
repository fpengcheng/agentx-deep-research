"""Phase 6 repositories for research progression tables."""

from __future__ import annotations

import json
from datetime import UTC, datetime

from open_deep_research_app.db.app_db import get_connection
from open_deep_research_app.research_progression.domain.enums import (
    FindingSeverity,
    FollowupContextStatus,
    ReportVersionStatus,
    ResearchRunRelationType,
    SnapshotDerivationType,
    SourceRole,
    VerificationFindingType,
    VerificationRunStatus,
    VerifierMode,
)
from open_deep_research_app.research_progression.domain.models import (
    ReportFollowupContext,
    ReportVersion,
    ReportVersionArtifact,
    ReportVersionSource,
    ResearchRunRelation,
    SnapshotDerivation,
    VerificationFinding,
    VerificationRun,
)
from open_deep_research_app.research_progression.domain.transitions import (
    can_transition_fu,
    can_transition_rv,
    can_transition_vr,
)


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


def _utc_now_dt() -> datetime:
    return datetime.now(UTC)


def _json_dump(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True)


def _json_load(text: str):
    return json.loads(text) if text else {}


def _row_to_relation(row: dict) -> ResearchRunRelation:
    return ResearchRunRelation(
        root_run_id=row["root_run_id"],
        parent_run_id=row["parent_run_id"],
        child_run_id=row["child_run_id"],
        relation_type=ResearchRunRelationType(row["relation_type"]),
        target_coverage_ids_json=row["target_coverage_ids_json"],
        source_task_ids_json=row["source_task_ids_json"],
        rerun_reason=row["rerun_reason"],
        created_at=datetime.fromisoformat(row["created_at"]),
    )


def _row_to_derivation(row: dict) -> SnapshotDerivation:
    return SnapshotDerivation(
        derivation_id=row["derivation_id"],
        source_run_id=row["source_run_id"],
        parent_snapshot_id=row["parent_snapshot_id"],
        child_snapshot_id=row["child_snapshot_id"],
        derivation_type=SnapshotDerivationType(row["derivation_type"]),
        target_coverage_ids_json=row["target_coverage_ids_json"],
        included_coverage_ids_json=row["included_coverage_ids_json"],
        dependency_closure_json=row["dependency_closure_json"],
        source_task_ids_json=row["source_task_ids_json"],
        task_seed_json=row["task_seed_json"],
        parent_state_summary_json=row["parent_state_summary_json"],
        created_at=datetime.fromisoformat(row["created_at"]),
    )


def _row_to_report_version(row: dict) -> ReportVersion:
    return ReportVersion(
        report_version_id=row["report_version_id"],
        workspace_id=row["workspace_id"],
        root_run_id=row["root_run_id"],
        version_number=row["version_number"],
        parent_report_version_id=row["parent_report_version_id"],
        status=ReportVersionStatus(row["status"]),
        source_set_checksum=row["source_set_checksum"],
        report_checksum=row["report_checksum"],
        final_report_artifact_id=row["final_report_artifact_id"],
        composite_coverage_artifact_id=row["composite_coverage_artifact_id"],
        evidence_index_artifact_id=row["evidence_index_artifact_id"],
        citation_map_artifact_id=row["citation_map_artifact_id"],
        created_at=datetime.fromisoformat(row["created_at"]),
        updated_at=datetime.fromisoformat(row["updated_at"]),
        completed_at=(
            datetime.fromisoformat(row["completed_at"])
            if row["completed_at"]
            else None
        ),
    )


def _row_to_rv_source(row: dict) -> ReportVersionSource:
    return ReportVersionSource(
        report_version_source_id=row["report_version_source_id"],
        report_version_id=row["report_version_id"],
        research_run_id=row["research_run_id"],
        attempt_id=row["attempt_id"],
        source_role=SourceRole(row["source_role"]),
        selection_order=row["selection_order"],
        include_evidence=bool(row["include_evidence"]),
        include_trace=bool(row["include_trace"]),
        created_at=datetime.fromisoformat(row["created_at"]),
    )


def _row_to_rv_artifact(row: dict) -> ReportVersionArtifact:
    return ReportVersionArtifact(
        artifact_id=row["artifact_id"],
        report_version_id=row["report_version_id"],
        artifact_type=row["artifact_type"],
        schema_version=row["schema_version"],
        content_json=row["content_json"],
        content_text=row["content_text"],
        file_path=row["file_path"],
        checksum=row["checksum"],
        metadata_json=row["metadata_json"],
        created_at=datetime.fromisoformat(row["created_at"]),
    )


def _row_to_followup_context(row: dict) -> ReportFollowupContext:
    return ReportFollowupContext(
        followup_context_id=row["followup_context_id"],
        workspace_id=row["workspace_id"],
        conversation_id=row["conversation_id"],
        report_version_id=row["report_version_id"],
        scope_checksum=row["scope_checksum"],
        scope_mode=row.get("scope_mode", "strict_report"),
        scope_manifest_json=row.get("scope_manifest_json"),
        allow_workspace_latest=bool(row["allow_workspace_latest"]),
        allow_external_search=bool(row["allow_external_search"]),
        status=FollowupContextStatus(row["status"]),
        created_at=datetime.fromisoformat(row["created_at"]),
        updated_at=datetime.fromisoformat(row["updated_at"]),
    )


def _row_to_verification_run(row: dict) -> VerificationRun:
    return VerificationRun(
        verification_run_id=row["verification_run_id"],
        workspace_id=row["workspace_id"],
        report_version_id=row["report_version_id"],
        status=VerificationRunStatus(row["status"]),
        verifier_mode=VerifierMode(row["verifier_mode"]),
        verifier_version=row["verifier_version"],
        source_contract_version=row["source_contract_version"],
        input_checksum=row["input_checksum"],
        summary_json=row["summary_json"],
        created_at=datetime.fromisoformat(row["created_at"]),
        updated_at=datetime.fromisoformat(row["updated_at"]),
        started_at=(
            datetime.fromisoformat(row["started_at"])
            if row["started_at"]
            else None
        ),
        completed_at=(
            datetime.fromisoformat(row["completed_at"])
            if row["completed_at"]
            else None
        ),
    )


def _row_to_finding(row: dict) -> VerificationFinding:
    return VerificationFinding(
        finding_id=row["finding_id"],
        verification_run_id=row["verification_run_id"],
        finding_type=VerificationFindingType(row["finding_type"]),
        severity=FindingSeverity(row["severity"]),
        subject_type=row["subject_type"],
        subject_ref=row["subject_ref"],
        message=row["message"],
        confidence=row["confidence"],
        coverage_ids_json=row["coverage_ids_json"],
        citation_refs_json=row["citation_refs_json"],
        evidence_refs_json=row["evidence_refs_json"],
        suggested_action_json=row["suggested_action_json"],
        metadata_json=row["metadata_json"],
        created_at=datetime.fromisoformat(row["created_at"]),
    )


class ResearchRunRelationRepository:
    def __init__(self, db_path=None):
        self._db_path = db_path

    def create(self, relation: ResearchRunRelation) -> ResearchRunRelation:
        with get_connection(self._db_path) as conn:
            conn.execute(
                """INSERT INTO research_run_relations
                   (root_run_id, parent_run_id, child_run_id, relation_type,
                    target_coverage_ids_json, source_task_ids_json, rerun_reason,
                    created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    relation.root_run_id,
                    relation.parent_run_id,
                    relation.child_run_id,
                    relation.relation_type.value,
                    relation.target_coverage_ids_json,
                    relation.source_task_ids_json,
                    relation.rerun_reason,
                    relation.created_at.isoformat(),
                ),
            )
            conn.commit()
        return self.get(relation.child_run_id)

    def get(self, child_run_id: str) -> ResearchRunRelation | None:
        with get_connection(self._db_path) as conn:
            row = conn.execute(
                """SELECT * FROM research_run_relations
                   WHERE child_run_id = ?""",
                (child_run_id,),
            ).fetchone()
        return _row_to_relation(dict(row)) if row else None

    def get_by_root(self, root_run_id: str) -> list[ResearchRunRelation]:
        with get_connection(self._db_path) as conn:
            rows = conn.execute(
                """SELECT * FROM research_run_relations
                   WHERE root_run_id = ?
                   ORDER BY created_at ASC""",
                (root_run_id,),
            ).fetchall()
        return [_row_to_relation(dict(r)) for r in rows]

    def get_children(self, parent_run_id: str) -> list[ResearchRunRelation]:
        with get_connection(self._db_path) as conn:
            rows = conn.execute(
                """SELECT * FROM research_run_relations
                   WHERE parent_run_id = ?
                   ORDER BY created_at ASC""",
                (parent_run_id,),
            ).fetchall()
        return [_row_to_relation(dict(r)) for r in rows]

    def get_parent(self, child_run_id: str) -> ResearchRunRelation | None:
        with get_connection(self._db_path) as conn:
            row = conn.execute(
                """SELECT * FROM research_run_relations
                   WHERE child_run_id = ?""",
                (child_run_id,),
            ).fetchone()
        return _row_to_relation(dict(row)) if row else None


class SnapshotDerivationRepository:
    def __init__(self, db_path=None):
        self._db_path = db_path

    def create(self, derivation: SnapshotDerivation) -> SnapshotDerivation:
        with get_connection(self._db_path) as conn:
            conn.execute(
                """INSERT INTO research_snapshot_derivations
                   (derivation_id, source_run_id, parent_snapshot_id,
                    child_snapshot_id, derivation_type, target_coverage_ids_json,
                    included_coverage_ids_json, dependency_closure_json,
                    source_task_ids_json, task_seed_json,
                    parent_state_summary_json, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    derivation.derivation_id,
                    derivation.source_run_id,
                    derivation.parent_snapshot_id,
                    derivation.child_snapshot_id,
                    derivation.derivation_type.value,
                    derivation.target_coverage_ids_json,
                    derivation.included_coverage_ids_json,
                    derivation.dependency_closure_json,
                    derivation.source_task_ids_json,
                    derivation.task_seed_json,
                    derivation.parent_state_summary_json,
                    derivation.created_at.isoformat(),
                ),
            )
            conn.commit()
        return self.get(derivation.derivation_id)

    def get(self, derivation_id: str) -> SnapshotDerivation | None:
        with get_connection(self._db_path) as conn:
            row = conn.execute(
                """SELECT * FROM research_snapshot_derivations
                   WHERE derivation_id = ?""",
                (derivation_id,),
            ).fetchone()
        return _row_to_derivation(dict(row)) if row else None

    def get_by_child_snapshot(self, child_snapshot_id: str) -> SnapshotDerivation | None:
        with get_connection(self._db_path) as conn:
            row = conn.execute(
                """SELECT * FROM research_snapshot_derivations
                   WHERE child_snapshot_id = ?""",
                (child_snapshot_id,),
            ).fetchone()
        return _row_to_derivation(dict(row)) if row else None

    def list_by_source_run(self, source_run_id: str) -> list[SnapshotDerivation]:
        with get_connection(self._db_path) as conn:
            rows = conn.execute(
                """SELECT * FROM research_snapshot_derivations
                   WHERE source_run_id = ?
                   ORDER BY created_at DESC""",
                (source_run_id,),
            ).fetchall()
        return [_row_to_derivation(dict(r)) for r in rows]


class ReportVersionRepository:
    def __init__(self, db_path=None):
        self._db_path = db_path

    def create(self, rv: ReportVersion) -> ReportVersion:
        with get_connection(self._db_path) as conn:
            conn.execute(
                """INSERT INTO report_versions
                   (report_version_id, workspace_id, root_run_id, version_number,
                    parent_report_version_id, status, source_set_checksum,
                    report_checksum, final_report_artifact_id,
                    composite_coverage_artifact_id, evidence_index_artifact_id,
                    citation_map_artifact_id, created_at, updated_at, completed_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    rv.report_version_id,
                    rv.workspace_id,
                    rv.root_run_id,
                    rv.version_number,
                    rv.parent_report_version_id,
                    rv.status.value,
                    rv.source_set_checksum,
                    rv.report_checksum,
                    rv.final_report_artifact_id,
                    rv.composite_coverage_artifact_id,
                    rv.evidence_index_artifact_id,
                    rv.citation_map_artifact_id,
                    rv.created_at.isoformat(),
                    rv.updated_at.isoformat(),
                    rv.completed_at.isoformat() if rv.completed_at else None,
                ),
            )
            conn.commit()
        return self.get(rv.report_version_id)

    def get(self, report_version_id: str) -> ReportVersion | None:
        with get_connection(self._db_path) as conn:
            row = conn.execute(
                """SELECT * FROM report_versions
                   WHERE report_version_id = ?""",
                (report_version_id,),
            ).fetchone()
        return _row_to_report_version(dict(row)) if row else None

    def list_by_root_run(self, root_run_id: str) -> list[ReportVersion]:
        with get_connection(self._db_path) as conn:
            rows = conn.execute(
                """SELECT * FROM report_versions
                   WHERE root_run_id = ?
                   ORDER BY version_number DESC""",
                (root_run_id,),
            ).fetchall()
        return [_row_to_report_version(dict(r)) for r in rows]

    def get_latest(self, root_run_id: str) -> ReportVersion | None:
        with get_connection(self._db_path) as conn:
            row = conn.execute(
                """SELECT * FROM report_versions
                   WHERE root_run_id = ?
                   ORDER BY version_number DESC
                   LIMIT 1""",
                (root_run_id,),
            ).fetchone()
        return _row_to_report_version(dict(row)) if row else None

    def get_by_checksum(
        self, root_run_id: str, source_set_checksum: str
    ) -> ReportVersion | None:
        with get_connection(self._db_path) as conn:
            row = conn.execute(
                """SELECT * FROM report_versions
                   WHERE root_run_id = ? AND source_set_checksum = ?""",
                (root_run_id, source_set_checksum),
            ).fetchone()
        return _row_to_report_version(dict(row)) if row else None

    def transition_status(
        self,
        report_version_id: str,
        from_status: ReportVersionStatus | None,
        to_status: ReportVersionStatus,
    ) -> ReportVersion | None:
        if from_status is not None and not can_transition_rv(from_status, to_status):
            raise ValueError("INVALID_RV_STATE_TRANSITION")
        now = _utc_now()
        with get_connection(self._db_path) as conn:
            if from_status is not None:
                cur = conn.execute(
                    """UPDATE report_versions
                       SET status = ?, updated_at = ?
                       WHERE report_version_id = ? AND status = ?""",
                    (to_status.value, now, report_version_id, from_status.value),
                )
                if cur.rowcount == 0:
                    return None
            else:
                conn.execute(
                    """UPDATE report_versions
                       SET status = ?, updated_at = ?
                       WHERE report_version_id = ?""",
                    (to_status.value, now, report_version_id),
                )
            conn.commit()
        return self.get(report_version_id)

    def mark_completed(
        self,
        report_version_id: str,
        completed_at: str,
        report_checksum: str | None = None,
        final_report_artifact_id: str | None = None,
        composite_coverage_artifact_id: str | None = None,
        evidence_index_artifact_id: str | None = None,
        citation_map_artifact_id: str | None = None,
    ) -> ReportVersion:
        now = _utc_now()
        with get_connection(self._db_path) as conn:
            conn.execute(
                """UPDATE report_versions
                   SET status = ?, updated_at = ?, completed_at = ?,
                       report_checksum = COALESCE(?, report_checksum),
                       final_report_artifact_id = COALESCE(?, final_report_artifact_id),
                       composite_coverage_artifact_id = COALESCE(?, composite_coverage_artifact_id),
                       evidence_index_artifact_id = COALESCE(?, evidence_index_artifact_id),
                       citation_map_artifact_id = COALESCE(?, citation_map_artifact_id),
                       error_code = NULL,
                       error_message = NULL
                   WHERE report_version_id = ?""",
                (
                    ReportVersionStatus.completed.value,
                    now,
                    completed_at,
                    report_checksum,
                    final_report_artifact_id,
                    composite_coverage_artifact_id,
                    evidence_index_artifact_id,
                    citation_map_artifact_id,
                    report_version_id,
                ),
            )
            conn.commit()
        return self.get(report_version_id)


class ReportVersionSourceRepository:
    def __init__(self, db_path=None):
        self._db_path = db_path

    def create(self, source: ReportVersionSource) -> ReportVersionSource:
        with get_connection(self._db_path) as conn:
            conn.execute(
                """INSERT INTO report_version_sources
                   (report_version_source_id, report_version_id, research_run_id,
                    attempt_id, source_role, selection_order, include_evidence,
                    include_trace, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    source.report_version_source_id,
                    source.report_version_id,
                    source.research_run_id,
                    source.attempt_id,
                    source.source_role.value,
                    source.selection_order,
                    int(source.include_evidence),
                    int(source.include_trace),
                    source.created_at.isoformat(),
                ),
            )
            conn.commit()
        return self.get(source.report_version_source_id)

    def get(self, report_version_source_id: str) -> ReportVersionSource | None:
        with get_connection(self._db_path) as conn:
            row = conn.execute(
                """SELECT * FROM report_version_sources
                   WHERE report_version_source_id = ?""",
                (report_version_source_id,),
            ).fetchone()
        return _row_to_rv_source(dict(row)) if row else None

    def list_by_report_version(self, report_version_id: str) -> list[ReportVersionSource]:
        with get_connection(self._db_path) as conn:
            rows = conn.execute(
                """SELECT * FROM report_version_sources
                   WHERE report_version_id = ?
                   ORDER BY selection_order ASC""",
                (report_version_id,),
            ).fetchall()
        return [_row_to_rv_source(dict(r)) for r in rows]


class ReportVersionArtifactRepository:
    def __init__(self, db_path=None):
        self._db_path = db_path

    def create(self, artifact: ReportVersionArtifact) -> ReportVersionArtifact:
        with get_connection(self._db_path) as conn:
            conn.execute(
                """INSERT INTO report_version_artifacts
                   (artifact_id, report_version_id, artifact_type,
                    schema_version, content_json, content_text, file_path,
                    checksum, metadata_json, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    artifact.artifact_id,
                    artifact.report_version_id,
                    artifact.artifact_type,
                    artifact.schema_version,
                    artifact.content_json,
                    artifact.content_text,
                    artifact.file_path,
                    artifact.checksum,
                    artifact.metadata_json,
                    artifact.created_at.isoformat(),
                ),
            )
            conn.commit()
        return self.get(artifact.artifact_id)

    def get(self, artifact_id: str) -> ReportVersionArtifact | None:
        with get_connection(self._db_path) as conn:
            row = conn.execute(
                """SELECT * FROM report_version_artifacts
                   WHERE artifact_id = ?""",
                (artifact_id,),
            ).fetchone()
        return _row_to_rv_artifact(dict(row)) if row else None

    def list_by_report_version(
        self, report_version_id: str
    ) -> list[ReportVersionArtifact]:
        with get_connection(self._db_path) as conn:
            rows = conn.execute(
                """SELECT * FROM report_version_artifacts
                   WHERE report_version_id = ?
                   ORDER BY created_at DESC""",
                (report_version_id,),
            ).fetchall()
        return [_row_to_rv_artifact(dict(r)) for r in rows]


class ReportFollowupContextRepository:
    def __init__(self, db_path=None):
        self._db_path = db_path

    def create(self, ctx: ReportFollowupContext) -> ReportFollowupContext:
        with get_connection(self._db_path) as conn:
            conn.execute(
                """INSERT INTO report_followup_contexts
                   (followup_context_id, workspace_id, conversation_id,
                    report_version_id, scope_checksum, scope_mode,
                    scope_manifest_json, allow_workspace_latest,
                    allow_external_search, status, created_at, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    ctx.followup_context_id,
                    ctx.workspace_id,
                    ctx.conversation_id,
                    ctx.report_version_id,
                    ctx.scope_checksum,
                    ctx.scope_mode,
                    ctx.scope_manifest_json,
                    int(ctx.allow_workspace_latest),
                    int(ctx.allow_external_search),
                    ctx.status.value,
                    ctx.created_at.isoformat(),
                    ctx.updated_at.isoformat(),
                ),
            )
            conn.commit()
        return self.get(ctx.followup_context_id)

    def get(self, followup_context_id: str) -> ReportFollowupContext | None:
        with get_connection(self._db_path) as conn:
            row = conn.execute(
                """SELECT * FROM report_followup_contexts
                   WHERE followup_context_id = ?""",
                (followup_context_id,),
            ).fetchone()
        return _row_to_followup_context(dict(row)) if row else None

    def get_by_conversation(self, conversation_id: str) -> ReportFollowupContext | None:
        with get_connection(self._db_path) as conn:
            row = conn.execute(
                """SELECT * FROM report_followup_contexts
                   WHERE conversation_id = ?""",
                (conversation_id,),
            ).fetchone()
        return _row_to_followup_context(dict(row)) if row else None

    def transition_status(
        self,
        followup_context_id: str,
        to_status: FollowupContextStatus,
    ) -> ReportFollowupContext | None:
        now = _utc_now()
        with get_connection(self._db_path) as conn:
            row = conn.execute(
                """SELECT status FROM report_followup_contexts
                   WHERE followup_context_id = ?""",
                (followup_context_id,),
            ).fetchone()
            if row is None:
                return None
            current = FollowupContextStatus(row["status"])
            if not can_transition_fu(current, to_status):
                raise ValueError("INVALID_FU_STATE_TRANSITION")
            conn.execute(
                """UPDATE report_followup_contexts
                   SET status = ?, updated_at = ?
                   WHERE followup_context_id = ?""",
                (to_status.value, now, followup_context_id),
            )
            conn.commit()
        return self.get(followup_context_id)


class VerificationRunRepository:
    def __init__(self, db_path=None):
        self._db_path = db_path

    def create(self, vr: VerificationRun) -> VerificationRun:
        with get_connection(self._db_path) as conn:
            conn.execute(
                """INSERT INTO verification_runs
                   (verification_run_id, workspace_id, report_version_id,
                    status, verifier_mode, verifier_version,
                    source_contract_version, input_checksum, summary_json,
                    created_at, updated_at, started_at, completed_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    vr.verification_run_id,
                    vr.workspace_id,
                    vr.report_version_id,
                    vr.status.value,
                    vr.verifier_mode.value,
                    vr.verifier_version,
                    vr.source_contract_version,
                    vr.input_checksum,
                    vr.summary_json,
                    vr.created_at.isoformat(),
                    vr.updated_at.isoformat(),
                    vr.started_at.isoformat() if vr.started_at else None,
                    vr.completed_at.isoformat() if vr.completed_at else None,
                ),
            )
            conn.commit()
        return self.get(vr.verification_run_id)

    def get(self, verification_run_id: str) -> VerificationRun | None:
        with get_connection(self._db_path) as conn:
            row = conn.execute(
                """SELECT * FROM verification_runs
                   WHERE verification_run_id = ?""",
                (verification_run_id,),
            ).fetchone()
        return _row_to_verification_run(dict(row)) if row else None

    def list_by_report_version(
        self, report_version_id: str
    ) -> list[VerificationRun]:
        with get_connection(self._db_path) as conn:
            rows = conn.execute(
                """SELECT * FROM verification_runs
                   WHERE report_version_id = ?
                   ORDER BY created_at DESC""",
                (report_version_id,),
            ).fetchall()
        return [_row_to_verification_run(dict(r)) for r in rows]

    def get_by_unique(
        self,
        report_version_id: str,
        verifier_mode: str,
        verifier_version: str,
        input_checksum: str,
    ) -> VerificationRun | None:
        with get_connection(self._db_path) as conn:
            row = conn.execute(
                """SELECT * FROM verification_runs
                   WHERE report_version_id = ?
                     AND verifier_mode = ?
                     AND verifier_version = ?
                     AND input_checksum = ?""",
                (report_version_id, verifier_mode, verifier_version, input_checksum),
            ).fetchone()
        return _row_to_verification_run(dict(row)) if row else None

    def transition_status(
        self,
        verification_run_id: str,
        from_status: VerificationRunStatus | None,
        to_status: VerificationRunStatus,
    ) -> VerificationRun | None:
        if from_status is not None and not can_transition_vr(from_status, to_status):
            raise ValueError("INVALID_VR_STATE_TRANSITION")
        now = _utc_now()
        with get_connection(self._db_path) as conn:
            if from_status is not None:
                cur = conn.execute(
                    """UPDATE verification_runs
                       SET status = ?, updated_at = ?
                       WHERE verification_run_id = ? AND status = ?""",
                    (to_status.value, now, verification_run_id, from_status.value),
                )
                if cur.rowcount == 0:
                    return None
            else:
                conn.execute(
                    """UPDATE verification_runs
                       SET status = ?, updated_at = ?
                       WHERE verification_run_id = ?""",
                    (to_status.value, now, verification_run_id),
                )
            conn.commit()
        return self.get(verification_run_id)

    def mark_completed(
        self,
        verification_run_id: str,
        completed_at: str,
        summary_json: str | None = None,
    ) -> VerificationRun:
        now = _utc_now()
        with get_connection(self._db_path) as conn:
            conn.execute(
                """UPDATE verification_runs
                   SET status = ?, updated_at = ?, completed_at = ?,
                       summary_json = COALESCE(?, summary_json)
                   WHERE verification_run_id = ?""",
                (
                    VerificationRunStatus.completed.value,
                    now,
                    completed_at,
                    summary_json,
                    verification_run_id,
                ),
            )
            conn.commit()
        return self.get(verification_run_id)


class VerificationFindingRepository:
    def __init__(self, db_path=None):
        self._db_path = db_path

    def create(self, finding: VerificationFinding) -> VerificationFinding:
        with get_connection(self._db_path) as conn:
            conn.execute(
                """INSERT INTO verification_findings
                   (finding_id, verification_run_id, finding_type, severity,
                    subject_type, subject_ref, message, confidence,
                    coverage_ids_json, citation_refs_json, evidence_refs_json,
                    suggested_action_json, metadata_json, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    finding.finding_id,
                    finding.verification_run_id,
                    finding.finding_type.value,
                    finding.severity.value,
                    finding.subject_type,
                    finding.subject_ref,
                    finding.message,
                    finding.confidence,
                    finding.coverage_ids_json,
                    finding.citation_refs_json,
                    finding.evidence_refs_json,
                    finding.suggested_action_json,
                    finding.metadata_json,
                    finding.created_at.isoformat(),
                ),
            )
            conn.commit()
        return self.get(finding.finding_id)

    def get(self, finding_id: str) -> VerificationFinding | None:
        with get_connection(self._db_path) as conn:
            row = conn.execute(
                """SELECT * FROM verification_findings
                   WHERE finding_id = ?""",
                (finding_id,),
            ).fetchone()
        return _row_to_finding(dict(row)) if row else None

    def list_by_verification_run(
        self, verification_run_id: str
    ) -> list[VerificationFinding]:
        with get_connection(self._db_path) as conn:
            rows = conn.execute(
                """SELECT * FROM verification_findings
                   WHERE verification_run_id = ?
                   ORDER BY created_at ASC""",
                (verification_run_id,),
            ).fetchall()
        return [_row_to_finding(dict(r)) for r in rows]
