"""Phase 5 worker tests — claim, complete, fail, cancel, and interrupted detection."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

from open_deep_research_app.db.app_db import get_connection
from open_deep_research_app.db.migrations import run_migrations
from open_deep_research_app.research_runs.domain.enums import (
    ResearchAttemptStatus,
    ResearchRunStatus,
)
from open_deep_research_app.research_runs.domain.models import (
    ResearchRun,
    ResearchRunAttempt,
)
from open_deep_research_app.research_runs.infrastructure.repositories import (
    ResearchAttemptRepository,
    ResearchRunRepository,
)


def _utc_now():
    return datetime.now(UTC)


def _utc_now_iso():
    return _utc_now().isoformat()


def _setup_db(tmp_path: Path):
    db_path = tmp_path / "test.db"
    run_migrations(db_path)
    with get_connection(db_path) as conn:
        conn.execute(
            "INSERT INTO workspaces (workspace_id, slug, title, status, created_at, updated_at) "
            "VALUES ('w1', 'w1', 'Test WS', 'active', '2026-01-01T00:00:00', '2026-01-01T00:00:00')"
        )
        conn.execute(
            "INSERT INTO research_plans (research_plan_id, workspace_id, title, status, created_at, updated_at) "
            "VALUES ('rp-1', 'w1', 'Plan', 'active', '2026-01-01T00:00:00', '2026-01-01T00:00:00')"
        )
        conn.execute(
            "INSERT INTO research_plan_versions "
            "(plan_version_id, research_plan_id, workspace_id, version_number, status, "
            "content_json, content_hash, generation_method, created_at, updated_at) "
            "VALUES ('pv-1', 'rp-1', 'w1', 1, 'confirmed', "
            "'{\"title\":\"P\",\"research_question\":\"Q?\",\"objective\":\"O\","
            "\"scope\":{\"depth\":\"standard\"},\"key_questions\":[{\"key\":\"k1\","
            "\"question\":\"Q1?\",\"priority\":\"required\"}],"
            "\"constraints\":{},\"source_policy\":{},\"output_requirements\":{},"
            "\"assumptions\":[],\"clarifications\":[]}', "
            "'abc', 'manual', '2026-01-01T00:00:00', '2026-01-01T00:00:00')"
        )
        conn.execute(
            "INSERT INTO coverage_plans (coverage_plan_id, workspace_id, research_plan_id, status, created_at, updated_at) "
            "VALUES ('cp-1', 'w1', 'rp-1', 'active', '2026-01-01T00:00:00', '2026-01-01T00:00:00')"
        )
        conn.execute(
            "INSERT INTO coverage_plan_versions "
            "(coverage_version_id, coverage_plan_id, workspace_id, research_plan_id, "
            "plan_version_id, version_number, status, content_hash, generation_method, "
            "created_at, updated_at) "
            "VALUES ('cv-1', 'cp-1', 'w1', 'rp-1', 'pv-1', 1, 'confirmed', "
            "'def', 'manual', '2026-01-01T00:00:00', '2026-01-01T00:00:00')"
        )
        conn.execute(
            "INSERT INTO research_input_snapshots "
            "(snapshot_id, schema_version, compiler_version, workspace_id, "
            "research_plan_id, plan_version_id, plan_content_hash, "
            "coverage_plan_id, coverage_version_id, coverage_content_hash, "
            "settings_version_id, source_scope_json, research_brief_override, "
            "coverage_plan_override_json, coverage_dependency_order_json, "
            "compile_diagnostics_json, checksum, created_at) "
            "VALUES ('snap-1', '1.0', 'phase4-compiler-v1', 'w1', 'rp-1', 'pv-1', 'abc', "
            "'cp-1', 'cv-1', 'def', 'sv-1', "
            "'{\"mode\":\"all_ready\",\"sources\":[]}', "
            "'brief', '{}', '[]', '[]', 'checksum', '2026-01-01T00:00:00')"
        )
        conn.commit()
    return db_path


def _make_run(
    run_id="r1",
    workspace_id="w1",
    snapshot_id="snap-1",
    status=ResearchRunStatus.queued,
    current_attempt_id=None,
    current_attempt_number=0,
) -> ResearchRun:
    t = _utc_now()
    return ResearchRun(
        research_run_id=run_id,
        workspace_id=workspace_id,
        snapshot_id=snapshot_id,
        status=status,
        current_attempt_id=current_attempt_id,
        current_attempt_number=current_attempt_number,
        created_at=t,
        updated_at=t,
    )


def _make_attempt(
    attempt_id="a1",
    research_run_id="r1",
    attempt_number=1,
    status=ResearchAttemptStatus.queued,
    worker_id=None,
    heartbeat_at=None,
) -> ResearchRunAttempt:
    t = _utc_now()
    return ResearchRunAttempt(
        attempt_id=attempt_id,
        research_run_id=research_run_id,
        attempt_number=attempt_number,
        status=status,
        worker_id=worker_id,
        heartbeat_at=heartbeat_at,
        created_at=t,
    )


class TestWorkerClaimAttempt:
    def test_worker_claims_queued_attempt(self, tmp_path):
        db_path = _setup_db(tmp_path)
        run_repo = ResearchRunRepository(db_path)
        attempt_repo = ResearchAttemptRepository(db_path)

        run_repo.create(_make_run())
        attempt_repo.create(_make_attempt(status=ResearchAttemptStatus.queued))

        claimed = attempt_repo.claim_queued("a1", "worker-1", run_repo=run_repo)
        assert claimed is not None
        assert claimed.status == ResearchAttemptStatus.running
        assert claimed.worker_id == "worker-1"
        assert claimed.started_at is not None

        run = run_repo.get("r1")
        assert run.status == ResearchRunStatus.running

    def test_double_claim_blocked(self, tmp_path):
        db_path = _setup_db(tmp_path)
        run_repo = ResearchRunRepository(db_path)
        attempt_repo = ResearchAttemptRepository(db_path)

        run_repo.create(_make_run())
        attempt_repo.create(_make_attempt(status=ResearchAttemptStatus.queued))

        claimed = attempt_repo.claim_queued("a1", "worker-1", run_repo=run_repo)
        assert claimed is not None

        second_claim = attempt_repo.claim_queued("a1", "worker-2")
        assert second_claim is None

        attempt = attempt_repo.get("a1")
        assert attempt.worker_id == "worker-1"


class TestWorkerCompleteAttempt:
    def test_worker_completes_attempt(self, tmp_path):
        db_path = _setup_db(tmp_path)
        run_repo = ResearchRunRepository(db_path)
        attempt_repo = ResearchAttemptRepository(db_path)

        run_repo.create(_make_run(status=ResearchRunStatus.running))
        attempt_repo.create(_make_attempt(status=ResearchAttemptStatus.running, worker_id="worker-1"))

        completed = attempt_repo.mark_completed("a1", metrics_json='{"elapsed_seconds": 42}')
        assert completed.status == ResearchAttemptStatus.completed
        assert completed.finished_at is not None

    def test_worker_failed_attempt(self, tmp_path):
        db_path = _setup_db(tmp_path)
        run_repo = ResearchRunRepository(db_path)
        attempt_repo = ResearchAttemptRepository(db_path)

        run_repo.create(_make_run(status=ResearchRunStatus.running))
        attempt_repo.create(_make_attempt(status=ResearchAttemptStatus.running, worker_id="worker-1"))

        failed = attempt_repo.mark_failed(
            "a1", error_code="ENGINE_ERROR", error_message="Something went wrong", failure_phase="dag_execution"
        )
        assert failed.status == ResearchAttemptStatus.failed
        assert failed.error_code == "ENGINE_ERROR"
        assert failed.error_message == "Something went wrong"
        assert failed.failure_phase == "dag_execution"
        assert failed.finished_at is not None


class TestCancelAttempt:
    def test_cancel_queued_attempt(self, tmp_path):
        db_path = _setup_db(tmp_path)
        run_repo = ResearchRunRepository(db_path)
        attempt_repo = ResearchAttemptRepository(db_path)

        run_repo.create(_make_run(status=ResearchRunStatus.queued, current_attempt_id="a1", current_attempt_number=1))
        attempt_repo.create(_make_attempt(status=ResearchAttemptStatus.queued))

        canceled_run = run_repo.mark_cancel("r1")
        assert canceled_run is not None
        assert canceled_run.status == ResearchRunStatus.canceled
        assert canceled_run.canceled_at is not None

    def test_interrupted_worker_detectable(self, tmp_path):
        db_path = _setup_db(tmp_path)
        run_repo = ResearchRunRepository(db_path)
        attempt_repo = ResearchAttemptRepository(db_path)

        run_repo.create(_make_run(status=ResearchRunStatus.running))
        old_heartbeat = _utc_now() - timedelta(minutes=30)
        attempt_repo.create(
            _make_attempt(status=ResearchAttemptStatus.running, worker_id="worker-dead", heartbeat_at=old_heartbeat)
        )

        attempt = attempt_repo.get("a1")
        assert attempt.status == ResearchAttemptStatus.running
        assert attempt.worker_id == "worker-dead"

        interrupted = attempt_repo.mark_interrupted("a1", error_code="WORKER_DIED", error_message="Worker timed out")
        assert interrupted.status == ResearchAttemptStatus.interrupted
        assert interrupted.error_code == "WORKER_DIED"
        assert interrupted.finished_at is not None
