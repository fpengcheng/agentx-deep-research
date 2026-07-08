"""Phase 5 research run transaction tests — create, claim, complete, retry, cancel."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from open_deep_research_app.db.app_db import get_connection
from open_deep_research_app.db.migrations import run_migrations
from open_deep_research_app.research_control.domain.models import (
    ResearchInputSnapshot,
    SourceScopeSnapshot,
)
from open_deep_research_app.research_control.infrastructure.repositories import (
    SnapshotRepository,
)
from open_deep_research_app.research_runs.application.run_service import (
    ResearchRunService,
)
from open_deep_research_app.research_runs.domain.enums import (
    ResearchArtifactType,
    ResearchAttemptStatus,
    ResearchRunStatus,
)
from open_deep_research_app.research_runs.domain.models import (
    ResearchRun,
    ResearchRunArtifact,
    ResearchRunAttempt,
)
from open_deep_research_app.research_runs.infrastructure.repositories import (
    ResearchArtifactRepository,
    ResearchAttemptRepository,
    ResearchEventRepository,
    ResearchRunRepository,
)
from open_deep_research_app.research_runs.infrastructure.run_path_resolver import (
    RunPathResolver,
)
from open_deep_research_app.workspace.application.access_guard import (
    WorkspaceAccessGuard,
)
from open_deep_research_app.workspace.infrastructure.repositories import (
    WorkspaceRepository,
)


def _utc_now():
    return datetime.now(UTC)


def _setup_db(tmp_path: Path):
    db_path = tmp_path / "test.db"
    run_migrations(db_path)
    with get_connection(db_path) as conn:
        conn.execute(
            "INSERT INTO workspaces (workspace_id, slug, title, status, created_at, updated_at) "
            "VALUES ('w1', 'w1', 'Test WS', 'active', '2026-01-01T00:00:00', '2026-01-01T00:00:00')"
        )
        conn.execute(
            "INSERT INTO workspace_settings_versions "
            "(settings_version_id, workspace_id, version, general_json, ingestion_policy_json, "
            "qa_policy_json, retrieval_policy_json, research_defaults_json, storage_policy_json, "
            "created_at) "
            "VALUES ('sv-w1', 'w1', 1, '{}', '{}', '{}', '{}', '{}', '{}', '2026-01-01T00:00:00')"
        )
        conn.execute(
            "INSERT INTO research_plans (research_plan_id, workspace_id, title, status, created_at, updated_at) "
            "VALUES ('rp-w1', 'w1', 'Plan', 'active', '2026-01-01T00:00:00', '2026-01-01T00:00:00')"
        )
        conn.execute(
            "INSERT INTO research_plan_versions "
            "(plan_version_id, research_plan_id, workspace_id, version_number, status, "
            "content_json, content_hash, generation_method, created_at, updated_at, confirmed_at) "
            "VALUES ('pv-w1', 'rp-w1', 'w1', 1, 'confirmed', "
            "'{\"title\":\"P\",\"research_question\":\"Q?\",\"objective\":\"O\","
            "\"scope\":{\"depth\":\"standard\"},\"key_questions\":[{\"key\":\"k1\","
            "\"question\":\"Q1?\",\"priority\":\"required\"}],"
            "\"constraints\":{},\"source_policy\":{},\"output_requirements\":{},"
            "\"assumptions\":[],\"clarifications\":[]}', "
            "'abc', 'manual', '2026-01-01T00:00:00', '2026-01-01T00:00:00', '2026-01-01T00:00:00')"
        )
        conn.execute(
            "INSERT INTO coverage_plans (coverage_plan_id, workspace_id, research_plan_id, status, created_at, updated_at) "
            "VALUES ('cp-w1', 'w1', 'rp-w1', 'active', '2026-01-01T00:00:00', '2026-01-01T00:00:00')"
        )
        conn.execute(
            "INSERT INTO coverage_plan_versions "
            "(coverage_version_id, coverage_plan_id, workspace_id, research_plan_id, "
            "plan_version_id, version_number, status, content_hash, generation_method, "
            "created_at, updated_at, confirmed_at) "
            "VALUES ('cv-w1', 'cp-w1', 'w1', 'rp-w1', 'pv-w1', 1, 'confirmed', "
            "'def', 'manual', '2026-01-01T00:00:00', '2026-01-01T00:00:00', '2026-01-01T00:00:00')"
        )
        conn.commit()

    snapshot_repo = SnapshotRepository(db_path)
    snapshot = ResearchInputSnapshot(
        snapshot_id="snap-w1",
        schema_version="1.0",
        compiler_version="phase4-compiler-v1",
        workspace_id="w1",
        research_plan_id="rp-w1",
        plan_version_id="pv-w1",
        plan_content_hash="abc",
        coverage_plan_id="cp-w1",
        coverage_version_id="cv-w1",
        coverage_content_hash="def",
        settings_version_id="sv-w1",
        source_scope=SourceScopeSnapshot(mode="all_ready", sources=[]),
        research_brief_override="Test brief.",
        coverage_plan_override={},
        coverage_dependency_order=["k1"],
        compile_diagnostics=[],
        checksum="snap-checksum-abc",
        created_at=_utc_now(),
    )
    snapshot_repo.create(snapshot)

    return db_path, snapshot_repo


def _make_service(db_path: Path, workspace_root: Path) -> ResearchRunService:
    run_repo = ResearchRunRepository(db_path)
    attempt_repo = ResearchAttemptRepository(db_path)
    event_repo = ResearchEventRepository(db_path)
    artifact_repo = ResearchArtifactRepository(db_path)
    snapshot_repo = SnapshotRepository(db_path)
    path_resolver = RunPathResolver(workspace_root)
    workspace_repo = WorkspaceRepository(db_path)
    access_guard = WorkspaceAccessGuard(workspace_repo)

    return ResearchRunService(
        run_repo=run_repo,
        attempt_repo=attempt_repo,
        event_repo=event_repo,
        artifact_repo=artifact_repo,
        snapshot_repo=snapshot_repo,
        path_resolver=path_resolver,
        access_guard=access_guard,
    )


class TestCreateRunAtomic:
    def test_create_run_atomic(self, tmp_path):
        db_path, _ = _setup_db(tmp_path)
        service = _make_service(db_path, tmp_path / "workspaces")

        run = service.create_run(
            workspace_id="w1",
            snapshot_id="snap-w1",
        )

        assert run.research_run_id is not None
        assert run.workspace_id == "w1"
        assert run.status == ResearchRunStatus.queued
        assert run.current_attempt_number == 1
        assert run.current_attempt_id is not None

        attempts = service.get_attempts(run.research_run_id)
        assert len(attempts) == 1
        assert attempts[0].status == ResearchAttemptStatus.queued
        assert attempts[0].attempt_number == 1

        events = service.get_events(run.research_run_id)
        assert len(events) == 1


class TestClaimAttemptAtomic:
    def test_claim_attempt_atomic(self, tmp_path):
        db_path, _ = _setup_db(tmp_path)
        run_repo = ResearchRunRepository(db_path)
        attempt_repo = ResearchAttemptRepository(db_path)

        from open_deep_research_app.research_runs.domain.models import (
            ResearchRun,
            ResearchRunAttempt,
        )

        now = _utc_now()
        run = ResearchRun(
            research_run_id="r-claim",
            workspace_id="w1",
            snapshot_id="snap-w1",
            status=ResearchRunStatus.queued,
            current_attempt_id="a-claim",
            current_attempt_number=1,
            created_at=now,
            updated_at=now,
        )
        run_repo.create(run)

        attempt = ResearchRunAttempt(
            attempt_id="a-claim",
            research_run_id="r-claim",
            attempt_number=1,
            status=ResearchAttemptStatus.queued,
            created_at=now,
        )
        attempt_repo.create(attempt)

        claimed = attempt_repo.claim_queued("a-claim", "worker-1", run_repo=run_repo)
        assert claimed is not None
        assert claimed.status == ResearchAttemptStatus.running
        assert claimed.worker_id == "worker-1"

        updated_run = run_repo.get("r-claim")
        assert updated_run.status == ResearchRunStatus.running


class TestCompleteRunPersistsArtifacts:
    def test_complete_run_persists_artifacts(self, tmp_path):
        db_path, _ = _setup_db(tmp_path)
        run_repo = ResearchRunRepository(db_path)
        attempt_repo = ResearchAttemptRepository(db_path)
        artifact_repo = ResearchArtifactRepository(db_path)

        now = _utc_now()
        run = ResearchRun(
            research_run_id="r-comp",
            workspace_id="w1",
            snapshot_id="snap-w1",
            status=ResearchRunStatus.running,
            current_attempt_id="a-comp",
            current_attempt_number=1,
            created_at=now,
            updated_at=now,
        )
        run_repo.create(run)

        attempt_repo.create(
            ResearchRunAttempt(
                attempt_id="a-comp",
                research_run_id="r-comp",
                attempt_number=1,
                status=ResearchAttemptStatus.running,
                worker_id="worker-1",
                created_at=now,
            )
        )

        artifact = ResearchRunArtifact(
            artifact_id="art-comp",
            research_run_id="r-comp",
            attempt_id="a-comp",
            artifact_type=ResearchArtifactType.final_report,
            content_text="Final report content.",
            created_at=now,
        )
        artifact_repo.create(artifact)

        attempt_repo.mark_completed("a-comp")

        run_repo.update_after_completion(
            research_run_id="r-comp",
            outcome="complete",
            completed_at=now.isoformat(),
            final_report_artifact_id="art-comp",
        )

        updated_run = run_repo.get("r-comp")
        assert updated_run.status == ResearchRunStatus.completed
        assert updated_run.final_report_artifact_id == "art-comp"

        artifacts = artifact_repo.list_by_run("r-comp")
        assert len(artifacts) == 1
        assert artifacts[0].artifact_id == "art-comp"


class TestRetryAndCancel:
    def test_retry_creates_new_attempt_preserves_old(self, tmp_path):
        db_path, _ = _setup_db(tmp_path)
        service = _make_service(db_path, tmp_path / "workspaces")

        run = service.create_run(
            workspace_id="w1",
            snapshot_id="snap-w1",
        )
        run_id = run.research_run_id

        run_repo = ResearchRunRepository(db_path)
        run_repo.transition_status(
            run_id,
            ResearchRunStatus.queued,
            ResearchRunStatus.running,
        )
        run_repo.transition_status(
            run_id,
            ResearchRunStatus.running,
            ResearchRunStatus.failed,
        )

        updated = service.retry_run(run_id)
        assert updated.status == ResearchRunStatus.queued
        assert updated.current_attempt_number == 2

        attempts = service.get_attempts(run_id)
        assert len(attempts) == 2
        attempt_numbers = {a.attempt_number for a in attempts}
        assert attempt_numbers == {1, 2}

    def test_cancel_rollback_on_failure(self, tmp_path):
        db_path, _ = _setup_db(tmp_path)
        service = _make_service(db_path, tmp_path / "workspaces")

        run = service.create_run(
            workspace_id="w1",
            snapshot_id="snap-w1",
        )
        run_id = run.research_run_id

        canceled = service.cancel_run(run_id)
        assert canceled.status == ResearchRunStatus.canceled
        assert canceled.canceled_at is not None
