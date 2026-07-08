"""Tests for Phase 5.1 research run repositories."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest

from open_deep_research_app.db.app_db import get_connection
from open_deep_research_app.db.migrations import run_migrations
from open_deep_research_app.research_runs.domain.enums import (
    ResearchArtifactType,
    ResearchAttemptStatus,
    ResearchRunEventType,
    ResearchRunStatus,
)
from open_deep_research_app.research_runs.domain.models import (
    ResearchRun,
    ResearchRunArtifact,
    ResearchRunAttempt,
    ResearchRunEvent,
)
from open_deep_research_app.research_runs.infrastructure.repositories import (
    ResearchArtifactRepository,
    ResearchAttemptRepository,
    ResearchEventRepository,
    ResearchRunRepository,
)


def _utc_now():
    return datetime.now(UTC)


def _utc_now_iso():
    return _utc_now().isoformat()


def _setup_db(tmp_path: Path) -> Path:
    db_path = tmp_path / "test.db"
    run_migrations(db_path)
    with get_connection(db_path) as conn:
        conn.execute(
            "INSERT INTO workspaces (workspace_id, slug, title, status, created_at, updated_at) "
            "VALUES ('w1', 'w1', 'Test WS', 'active', '2026-01-01T00:00:00', '2026-01-01T00:00:00')"
        )
        conn.execute(
            "INSERT INTO workspaces (workspace_id, slug, title, status, created_at, updated_at) "
            "VALUES ('w2', 'w2', 'WS B', 'active', '2026-01-01T00:00:00', '2026-01-01T00:00:00')"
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
            "VALUES ('snap-1', '1.0', 'v1', 'w1', 'rp-1', 'pv-1', 'abc', "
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
    idempotency_key=None,
    now=None,
) -> ResearchRun:
    t = now or _utc_now()
    return ResearchRun(
        research_run_id=run_id,
        workspace_id=workspace_id,
        snapshot_id=snapshot_id,
        status=status,
        idempotency_key=idempotency_key,
        created_at=t,
        updated_at=t,
    )


def _make_attempt(
    attempt_id="a1",
    research_run_id="r1",
    attempt_number=1,
    status=ResearchAttemptStatus.queued,
    now=None,
) -> ResearchRunAttempt:
    t = now or _utc_now()
    return ResearchRunAttempt(
        attempt_id=attempt_id,
        research_run_id=research_run_id,
        attempt_number=attempt_number,
        status=status,
        created_at=t,
    )


def _make_event(
    event_id="e1",
    research_run_id="r1",
    attempt_id="a1",
    event_type=ResearchRunEventType.run_queued,
    now=None,
) -> ResearchRunEvent:
    t = now or _utc_now()
    return ResearchRunEvent(
        event_id=event_id,
        research_run_id=research_run_id,
        attempt_id=attempt_id,
        sequence_number=0,
        event_type=event_type,
        created_at=t,
    )


def _make_artifact(
    artifact_id="art1",
    research_run_id="r1",
    attempt_id="a1",
    artifact_type=ResearchArtifactType.final_report,
    content_text="Test content.",
    now=None,
) -> ResearchRunArtifact:
    t = now or _utc_now()
    return ResearchRunArtifact(
        artifact_id=artifact_id,
        research_run_id=research_run_id,
        attempt_id=attempt_id,
        artifact_type=artifact_type,
        content_text=content_text,
        created_at=t,
    )


# --- Run Repository ---


class TestRunRepository:
    def test_create_run_and_attempt(self, tmp_path):
        db_path = _setup_db(tmp_path)
        run_repo = ResearchRunRepository(db_path)
        attempt_repo = ResearchAttemptRepository(db_path)

        run = _make_run()
        saved = run_repo.create(run)
        assert saved.research_run_id == "r1"
        assert saved.status == ResearchRunStatus.queued

        attempt = _make_attempt()
        saved_attempt = attempt_repo.create(attempt)
        assert saved_attempt.attempt_id == "a1"
        assert saved_attempt.research_run_id == "r1"
        assert saved_attempt.attempt_number == 1

    def test_list_runs_by_workspace(self, tmp_path):
        db_path = _setup_db(tmp_path)
        run_repo = ResearchRunRepository(db_path)

        run_repo.create(_make_run("r1", "w1"))
        run_repo.create(_make_run("r2", "w1"))
        run_repo.create(_make_run("r3", "w2"))

        runs_w1 = run_repo.list_by_workspace("w1")
        assert len(runs_w1) == 2
        run_ids = {r.research_run_id for r in runs_w1}
        assert run_ids == {"r1", "r2"}

        runs_w2 = run_repo.list_by_workspace("w2")
        assert len(runs_w2) == 1
        assert runs_w2[0].research_run_id == "r3"

    def test_get_nonexistent_run(self, tmp_path):
        db_path = _setup_db(tmp_path)
        run_repo = ResearchRunRepository(db_path)
        assert run_repo.get("nonexistent") is None

    def test_transition_status(self, tmp_path):
        db_path = _setup_db(tmp_path)
        run_repo = ResearchRunRepository(db_path)

        run_repo.create(_make_run("r1", status=ResearchRunStatus.queued))
        updated = run_repo.transition_status(
            "r1", ResearchRunStatus.queued, ResearchRunStatus.running
        )
        assert updated is not None
        assert updated.status == ResearchRunStatus.running

    def test_transition_status_invalid_rejected(self, tmp_path):
        db_path = _setup_db(tmp_path)
        run_repo = ResearchRunRepository(db_path)

        run_repo.create(_make_run("r1", status=ResearchRunStatus.queued))
        with pytest.raises(ValueError, match="INVALID_RUN_STATE_TRANSITION"):
            run_repo.transition_status(
                "r1", ResearchRunStatus.queued, ResearchRunStatus.completed
            )

    def test_transition_status_wrong_from_returns_none(self, tmp_path):
        db_path = _setup_db(tmp_path)
        run_repo = ResearchRunRepository(db_path)

        run_repo.create(_make_run("r1", status=ResearchRunStatus.queued))
        result = run_repo.transition_status(
            "r1", ResearchRunStatus.running, ResearchRunStatus.completed
        )
        assert result is None

    def test_update_after_completion(self, tmp_path):
        db_path = _setup_db(tmp_path)
        run_repo = ResearchRunRepository(db_path)

        run_repo.create(_make_run("r1", status=ResearchRunStatus.running))
        completed = run_repo.update_after_completion(
            "r1", "complete", _utc_now_iso(),
            final_report_artifact_id="art1",
        )
        assert completed.status == ResearchRunStatus.completed
        assert completed.outcome == "complete"
        assert completed.final_report_artifact_id == "art1"

    def test_mark_retry(self, tmp_path):
        db_path = _setup_db(tmp_path)
        run_repo = ResearchRunRepository(db_path)

        run_repo.create(_make_run("r1", status=ResearchRunStatus.failed))
        updated = run_repo.mark_retry("r1", "a2", 2)
        assert updated.status == ResearchRunStatus.queued
        assert updated.current_attempt_id == "a2"
        assert updated.current_attempt_number == 2

    def test_mark_cancel(self, tmp_path):
        db_path = _setup_db(tmp_path)
        run_repo = ResearchRunRepository(db_path)

        run_repo.create(_make_run("r1", status=ResearchRunStatus.queued))
        updated = run_repo.mark_cancel("r1")
        assert updated is not None
        assert updated.status == ResearchRunStatus.canceled

    def test_cancel_running_becomes_cancel_requested(self, tmp_path):
        db_path = _setup_db(tmp_path)
        run_repo = ResearchRunRepository(db_path)

        run_repo.create(_make_run("r1", status=ResearchRunStatus.running))
        updated = run_repo.mark_cancel("r1")
        assert updated is not None
        assert updated.status == ResearchRunStatus.cancel_requested

    def test_cancel_completed_noop(self, tmp_path):
        db_path = _setup_db(tmp_path)
        run_repo = ResearchRunRepository(db_path)

        run_repo.create(_make_run("r1", status=ResearchRunStatus.completed))
        result = run_repo.mark_cancel("r1")
        assert result is not None
        assert result.status == ResearchRunStatus.completed


# --- Attempt Repository ---


class TestAttemptRepository:
    def test_claim_queued_attempt(self, tmp_path):
        db_path = _setup_db(tmp_path)
        run_repo = ResearchRunRepository(db_path)
        attempt_repo = ResearchAttemptRepository(db_path)

        run_repo.create(_make_run())
        attempt_repo.create(_make_attempt(status=ResearchAttemptStatus.queued))

        claimed = attempt_repo.claim_queued("a1", "worker-1")
        assert claimed is not None
        assert claimed.status == ResearchAttemptStatus.running
        assert claimed.worker_id == "worker-1"

    def test_claim_already_running_returns_none(self, tmp_path):
        db_path = _setup_db(tmp_path)
        run_repo = ResearchRunRepository(db_path)
        attempt_repo = ResearchAttemptRepository(db_path)

        run_repo.create(_make_run())
        attempt_repo.create(_make_attempt(status=ResearchAttemptStatus.running))

        result = attempt_repo.claim_queued("a1", "worker-1")
        assert result is None

    def test_mark_attempt_completed(self, tmp_path):
        db_path = _setup_db(tmp_path)
        run_repo = ResearchRunRepository(db_path)
        attempt_repo = ResearchAttemptRepository(db_path)

        run_repo.create(_make_run())
        attempt_repo.create(_make_attempt(status=ResearchAttemptStatus.running))

        completed = attempt_repo.mark_completed("a1", metrics_json='{"items": 5}')
        assert completed.status == ResearchAttemptStatus.completed

    def test_mark_attempt_failed(self, tmp_path):
        db_path = _setup_db(tmp_path)
        run_repo = ResearchRunRepository(db_path)
        attempt_repo = ResearchAttemptRepository(db_path)

        run_repo.create(_make_run())
        attempt_repo.create(_make_attempt(status=ResearchAttemptStatus.running))

        failed = attempt_repo.mark_failed(
            "a1", error_code="ENGINE_ERROR", error_message="Something broke", failure_phase="dag_execution"
        )
        assert failed.status == ResearchAttemptStatus.failed
        assert failed.error_code == "ENGINE_ERROR"
        assert failed.error_message == "Something broke"
        assert failed.failure_phase == "dag_execution"

    def test_mark_attempt_interrupted(self, tmp_path):
        db_path = _setup_db(tmp_path)
        run_repo = ResearchRunRepository(db_path)
        attempt_repo = ResearchAttemptRepository(db_path)

        run_repo.create(_make_run())
        attempt_repo.create(_make_attempt(status=ResearchAttemptStatus.running))

        interrupted = attempt_repo.mark_interrupted("a1", error_code="WORKER_DIED")
        assert interrupted.status == ResearchAttemptStatus.interrupted
        assert interrupted.error_code == "WORKER_DIED"

    def test_list_by_run(self, tmp_path):
        db_path = _setup_db(tmp_path)
        run_repo = ResearchRunRepository(db_path)
        attempt_repo = ResearchAttemptRepository(db_path)

        run_repo.create(_make_run())
        attempt_repo.create(_make_attempt("a1", attempt_number=1))
        attempt_repo.create(_make_attempt("a2", attempt_number=2))

        attempts = attempt_repo.list_by_run("r1")
        assert len(attempts) == 2
        # Most recent first (DESC order)
        assert attempts[0].attempt_number == 2
        assert attempts[1].attempt_number == 1


# --- Event Repository ---


class TestEventRepository:
    def test_append_event(self, tmp_path):
        db_path = _setup_db(tmp_path)
        run_repo = ResearchRunRepository(db_path)
        attempt_repo = ResearchAttemptRepository(db_path)
        event_repo = ResearchEventRepository(db_path)

        run_repo.create(_make_run())
        attempt_repo.create(_make_attempt())

        event = _make_event()
        saved = event_repo.append(event)
        assert saved.event_id == "e1"
        assert saved.sequence_number == 0
        assert saved.event_type == ResearchRunEventType.run_queued

    def test_auto_sequence_number(self, tmp_path):
        db_path = _setup_db(tmp_path)
        run_repo = ResearchRunRepository(db_path)
        attempt_repo = ResearchAttemptRepository(db_path)
        event_repo = ResearchEventRepository(db_path)

        run_repo.create(_make_run())
        attempt_repo.create(_make_attempt())

        e1 = event_repo.append(_make_event("e1", event_type=ResearchRunEventType.run_queued))
        e2 = event_repo.append(_make_event("e2", event_type=ResearchRunEventType.attempt_started))
        e3 = event_repo.append(_make_event("e3", event_type=ResearchRunEventType.task_started))

        assert e1.sequence_number == 0
        assert e2.sequence_number == 1
        assert e3.sequence_number == 2

    def test_list_by_run(self, tmp_path):
        db_path = _setup_db(tmp_path)
        run_repo = ResearchRunRepository(db_path)
        attempt_repo = ResearchAttemptRepository(db_path)
        event_repo = ResearchEventRepository(db_path)

        run_repo.create(_make_run())
        attempt_repo.create(_make_attempt())

        event_repo.append(_make_event("e1", event_type=ResearchRunEventType.run_queued))
        event_repo.append(_make_event("e2", event_type=ResearchRunEventType.run_completed))

        events = event_repo.list_by_run("r1")
        assert len(events) == 2
        assert events[0].sequence_number <= events[1].sequence_number


# --- Artifact Repository ---


class TestArtifactRepository:
    def test_create_artifact(self, tmp_path):
        db_path = _setup_db(tmp_path)
        run_repo = ResearchRunRepository(db_path)
        attempt_repo = ResearchAttemptRepository(db_path)
        artifact_repo = ResearchArtifactRepository(db_path)

        run_repo.create(_make_run())
        attempt_repo.create(_make_attempt())

        artifact = _make_artifact()
        saved = artifact_repo.create(artifact)
        assert saved.artifact_id == "art1"
        assert saved.research_run_id == "r1"
        assert saved.artifact_type == ResearchArtifactType.final_report

    def test_artifact_get_by_run(self, tmp_path):
        db_path = _setup_db(tmp_path)
        run_repo = ResearchRunRepository(db_path)
        attempt_repo = ResearchAttemptRepository(db_path)
        artifact_repo = ResearchArtifactRepository(db_path)

        run_repo.create(_make_run())
        attempt_repo.create(_make_attempt())

        artifact_repo.create(_make_artifact("art1"))
        artifact_repo.create(_make_artifact("art2", content_text="More content."))

        artifacts = artifact_repo.list_by_run("r1")
        assert len(artifacts) == 2
        artifact_ids = {a.artifact_id for a in artifacts}
        assert artifact_ids == {"art1", "art2"}

    def test_get_nonexistent_artifact(self, tmp_path):
        db_path = _setup_db(tmp_path)
        artifact_repo = ResearchArtifactRepository(db_path)
        assert artifact_repo.get("nonexistent") is None


# --- Retry and Cancel Flows ---


class TestRetryAndCancelFlows:
    def test_retry_creates_new_attempt(self, tmp_path):
        db_path = _setup_db(tmp_path)
        run_repo = ResearchRunRepository(db_path)
        attempt_repo = ResearchAttemptRepository(db_path)

        run_repo.create(_make_run("r1", status=ResearchRunStatus.failed))
        attempt_repo.create(_make_attempt("a1", attempt_number=1, status=ResearchAttemptStatus.failed))

        # Retry: mark the run as queued with new attempt
        updated_run = run_repo.mark_retry("r1", "a2", 2)
        assert updated_run.status == ResearchRunStatus.queued
        assert updated_run.current_attempt_id == "a2"
        assert updated_run.current_attempt_number == 2

        new_attempt = _make_attempt("a2", attempt_number=2, status=ResearchAttemptStatus.queued)
        attempt_repo.create(new_attempt)

        all_attempts = attempt_repo.list_by_run("r1")
        assert len(all_attempts) == 2
        attempt_numbers = {a.attempt_number for a in all_attempts}
        assert attempt_numbers == {1, 2}

    def test_cancel_run(self, tmp_path):
        db_path = _setup_db(tmp_path)
        run_repo = ResearchRunRepository(db_path)
        attempt_repo = ResearchAttemptRepository(db_path)

        run_repo.create(_make_run("r1", status=ResearchRunStatus.queued))
        attempt_repo.create(_make_attempt("a1"))

        # Set the run to have current_attempt_id
        with get_connection(db_path) as conn:
            conn.execute(
                "UPDATE research_runs SET current_attempt_id = 'a1', current_attempt_number = 1 "
                "WHERE research_run_id = 'r1'"
            )
            conn.commit()

        updated = run_repo.mark_cancel("r1")
        assert updated is not None
        assert updated.status == ResearchRunStatus.canceled


# --- Workspace Isolation ---


class TestWorkspaceIsolation:
    def test_workspace_isolation(self, tmp_path):
        db_path = _setup_db(tmp_path)
        run_repo = ResearchRunRepository(db_path)

        run_repo.create(_make_run("r1", "w1"))
        run_repo.create(_make_run("r2", "w2"))

        runs_w1 = run_repo.list_by_workspace("w1")
        run_ids_w1 = {r.research_run_id for r in runs_w1}
        assert "r2" not in run_ids_w1

        runs_w2 = run_repo.list_by_workspace("w2")
        run_ids_w2 = {r.research_run_id for r in runs_w2}
        assert "r1" not in run_ids_w2

        # get() returns run regardless of workspace (no workspace scoping on get)
        assert run_repo.get("r1") is not None
        assert run_repo.get("r2") is not None
