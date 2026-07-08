"""Tests for Phase 5.1 workspace isolation — research runs across workspaces."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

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


def _setup_db(tmp_path: Path):
    """Create two workspaces A and B with research runs, attempts, events, and artifacts."""

    db_path = tmp_path / "test.db"
    run_migrations(db_path)

    with get_connection(db_path) as conn:
        conn.execute(
            "INSERT INTO workspaces (workspace_id, slug, title, status, created_at, updated_at) "
            "VALUES ('ws-A', 'ws-A', 'Workspace A', 'active', '2026-01-01T00:00:00', '2026-01-01T00:00:00')"
        )
        conn.execute(
            "INSERT INTO workspaces (workspace_id, slug, title, status, created_at, updated_at) "
            "VALUES ('ws-B', 'ws-B', 'Workspace B', 'active', '2026-01-01T00:00:00', '2026-01-01T00:00:00')"
        )
        # Parent records for snapshots
        for ws_id in ("ws-A", "ws-B"):
            conn.execute(
                "INSERT INTO research_plans (research_plan_id, workspace_id, title, status, created_at, updated_at) "
                f"VALUES ('rp-{ws_id}', '{ws_id}', 'Plan', 'active', '2026-01-01T00:00:00', '2026-01-01T00:00:00')"
            )
            conn.execute(
                "INSERT INTO research_plan_versions "
                "(plan_version_id, research_plan_id, workspace_id, version_number, status, "
                "content_json, content_hash, generation_method, created_at, updated_at) "
                f"VALUES ('pv-{ws_id}', 'rp-{ws_id}', '{ws_id}', 1, 'confirmed', "
                "'{\"title\":\"P\",\"research_question\":\"Q?\",\"objective\":\"O\","
                "\"scope\":{\"depth\":\"standard\"},\"key_questions\":[{\"key\":\"k1\","
                "\"question\":\"Q1?\",\"priority\":\"required\"}],"
                "\"constraints\":{},\"source_policy\":{},\"output_requirements\":{},"
                "\"assumptions\":[],\"clarifications\":[]}', "
                f"'abc-{ws_id}', 'manual', '2026-01-01T00:00:00', '2026-01-01T00:00:00')"
            )
            conn.execute(
                "INSERT INTO coverage_plans (coverage_plan_id, workspace_id, research_plan_id, status, created_at, updated_at) "
                f"VALUES ('cp-{ws_id}', '{ws_id}', 'rp-{ws_id}', 'active', '2026-01-01T00:00:00', '2026-01-01T00:00:00')"
            )
            conn.execute(
                "INSERT INTO coverage_plan_versions "
                "(coverage_version_id, coverage_plan_id, workspace_id, research_plan_id, "
                "plan_version_id, version_number, status, content_hash, generation_method, "
                "created_at, updated_at) "
                f"VALUES ('cv-{ws_id}', 'cp-{ws_id}', '{ws_id}', 'rp-{ws_id}', 'pv-{ws_id}', "
                f"1, 'confirmed', 'def-{ws_id}', 'manual', '2026-01-01T00:00:00', '2026-01-01T00:00:00')"
            )
            conn.execute(
                "INSERT INTO research_input_snapshots "
                "(snapshot_id, schema_version, compiler_version, workspace_id, "
                "research_plan_id, plan_version_id, plan_content_hash, "
                "coverage_plan_id, coverage_version_id, coverage_content_hash, "
                "settings_version_id, source_scope_json, research_brief_override, "
                "coverage_plan_override_json, coverage_dependency_order_json, "
                "compile_diagnostics_json, checksum, created_at) "
                f"VALUES ('snap-{ws_id}', '1.0', 'v1', '{ws_id}', 'rp-{ws_id}', 'pv-{ws_id}', "
                f"'abc-{ws_id}', 'cp-{ws_id}', 'cv-{ws_id}', 'def-{ws_id}', 'sv-{ws_id}', "
                "'{\"mode\":\"all_ready\",\"sources\":[]}', "
                f"'brief', '{{}}', '[]', '[]', 'checksum-{ws_id}', '2026-01-01T00:00:00')"
            )
        conn.commit()

    run_repo = ResearchRunRepository(db_path)
    attempt_repo = ResearchAttemptRepository(db_path)
    event_repo = ResearchEventRepository(db_path)
    artifact_repo = ResearchArtifactRepository(db_path)

    now = _utc_now()

    # Workspace A: one run with attempt, event, artifact
    run_a = ResearchRun(
        research_run_id="run-A",
        workspace_id="ws-A",
        snapshot_id="snap-ws-A",
        status=ResearchRunStatus.queued,
        current_attempt_id="att-A",
        current_attempt_number=1,
        created_at=now,
        updated_at=now,
    )
    run_repo.create(run_a)

    attempt_a = ResearchRunAttempt(
        attempt_id="att-A",
        research_run_id="run-A",
        attempt_number=1,
        status=ResearchAttemptStatus.queued,
        created_at=now,
    )
    attempt_repo.create(attempt_a)

    event_a = ResearchRunEvent(
        event_id="evt-A",
        research_run_id="run-A",
        attempt_id="att-A",
        sequence_number=0,
        event_type=ResearchRunEventType.run_queued,
        created_at=now,
    )
    event_repo.append(event_a)

    artifact_a = ResearchRunArtifact(
        artifact_id="art-A",
        research_run_id="run-A",
        attempt_id="att-A",
        artifact_type=ResearchArtifactType.final_report,
        content_text="Report A",
        created_at=now,
    )
    artifact_repo.create(artifact_a)

    # Workspace B: one run with attempt, event, artifact
    run_b = ResearchRun(
        research_run_id="run-B",
        workspace_id="ws-B",
        snapshot_id="snap-ws-B",
        status=ResearchRunStatus.running,
        current_attempt_id="att-B",
        current_attempt_number=1,
        created_at=now,
        updated_at=now,
    )
    run_repo.create(run_b)

    attempt_b = ResearchRunAttempt(
        attempt_id="att-B",
        research_run_id="run-B",
        attempt_number=1,
        status=ResearchAttemptStatus.running,
        created_at=now,
    )
    attempt_repo.create(attempt_b)

    event_b = ResearchRunEvent(
        event_id="evt-B",
        research_run_id="run-B",
        attempt_id="att-B",
        sequence_number=0,
        event_type=ResearchRunEventType.run_queued,
        created_at=now,
    )
    event_repo.append(event_b)

    artifact_b = ResearchRunArtifact(
        artifact_id="art-B",
        research_run_id="run-B",
        attempt_id="att-B",
        artifact_type=ResearchArtifactType.dag_plan,
        content_json='{"dag": "B"}',
        created_at=now,
    )
    artifact_repo.create(artifact_b)

    return db_path, run_repo, attempt_repo, event_repo, artifact_repo


class TestRunIsolation:
    def test_list_runs_scoped_to_workspace(self, tmp_path):
        db_path, run_repo, _, _, _ = _setup_db(tmp_path)

        runs_a = run_repo.list_by_workspace("ws-A")
        assert len(runs_a) == 1
        assert runs_a[0].research_run_id == "run-A"

        runs_b = run_repo.list_by_workspace("ws-B")
        assert len(runs_b) == 1
        assert runs_b[0].research_run_id == "run-B"

    def test_list_runs_does_not_cross_pollinate(self, tmp_path):
        db_path, run_repo, _, _, _ = _setup_db(tmp_path)

        runs_a = run_repo.list_by_workspace("ws-A")
        run_ids_a = {r.research_run_id for r in runs_a}
        assert "run-B" not in run_ids_a

        runs_b = run_repo.list_by_workspace("ws-B")
        run_ids_b = {r.research_run_id for r in runs_b}
        assert "run-A" not in run_ids_b

    def test_empty_list_for_no_runs(self, tmp_path):
        db_path, run_repo, _, _, _ = _setup_db(tmp_path)
        runs = run_repo.list_by_workspace("nonexistent-ws")
        assert len(runs) == 0


class TestAttemptIsolation:
    def test_attempts_list_by_run_respect_different_runs(self, tmp_path):
        db_path, _, attempt_repo, _, _ = _setup_db(tmp_path)

        attempts_a = attempt_repo.list_by_run("run-A")
        assert len(attempts_a) == 1
        assert attempts_a[0].attempt_id == "att-A"
        assert attempts_a[0].research_run_id == "run-A"

        attempts_b = attempt_repo.list_by_run("run-B")
        assert len(attempts_b) == 1
        assert attempts_b[0].attempt_id == "att-B"
        assert attempts_b[0].research_run_id == "run-B"

    def test_attempts_from_a_not_visible_in_b(self, tmp_path):
        db_path, _, attempt_repo, _, _ = _setup_db(tmp_path)
        # listing attempts by run-A only returns attempt-A
        attempts = attempt_repo.list_by_run("run-A")
        ids = {a.attempt_id for a in attempts}
        assert "att-B" not in ids


class TestEventIsolation:
    def test_events_list_by_run_respect_different_runs(self, tmp_path):
        db_path, _, _, event_repo, _ = _setup_db(tmp_path)

        events_a = event_repo.list_by_run("run-A")
        assert len(events_a) == 1
        assert events_a[0].event_id == "evt-A"

        events_b = event_repo.list_by_run("run-B")
        assert len(events_b) == 1
        assert events_b[0].event_id == "evt-B"

    def test_events_from_a_not_visible_in_b(self, tmp_path):
        db_path, _, _, event_repo, _ = _setup_db(tmp_path)
        events = event_repo.list_by_run("run-A")
        ids = {e.event_id for e in events}
        assert "evt-B" not in ids


class TestArtifactIsolation:
    def test_artifacts_list_by_run_respect_different_runs(self, tmp_path):
        db_path, _, _, _, artifact_repo = _setup_db(tmp_path)

        artifacts_a = artifact_repo.list_by_run("run-A")
        assert len(artifacts_a) == 1
        assert artifacts_a[0].artifact_id == "art-A"

        artifacts_b = artifact_repo.list_by_run("run-B")
        assert len(artifacts_b) == 1
        assert artifacts_b[0].artifact_id == "art-B"

    def test_artifacts_from_a_not_visible_in_b(self, tmp_path):
        db_path, _, _, _, artifact_repo = _setup_db(tmp_path)
        artifacts = artifact_repo.list_by_run("run-A")
        ids = {a.artifact_id for a in artifacts}
        assert "art-B" not in ids


class TestCrossWorkspaceAccess:
    def test_each_workspace_data_is_fully_independent(self, tmp_path):
        db_path, run_repo, attempt_repo, event_repo, artifact_repo = _setup_db(tmp_path)

        # Runs are independent
        runs_a = run_repo.list_by_workspace("ws-A")
        runs_b = run_repo.list_by_workspace("ws-B")
        assert {r.research_run_id for r in runs_a} == {"run-A"}
        assert {r.research_run_id for r in runs_b} == {"run-B"}

        # Attempts track back to correct runs
        attempts_a = attempt_repo.list_by_run("run-A")
        attempts_b = attempt_repo.list_by_run("run-B")
        assert all(a.research_run_id == "run-A" for a in attempts_a)
        assert all(a.research_run_id == "run-B" for a in attempts_b)

        # Events track back to correct runs
        events_a = event_repo.list_by_run("run-A")
        events_b = event_repo.list_by_run("run-B")
        assert all(e.research_run_id == "run-A" for e in events_a)
        assert all(e.research_run_id == "run-B" for e in events_b)

        # Artifacts track back to correct runs
        artifacts_a = artifact_repo.list_by_run("run-A")
        artifacts_b = artifact_repo.list_by_run("run-B")
        assert all(a.research_run_id == "run-A" for a in artifacts_a)
        assert all(a.research_run_id == "run-B" for a in artifacts_b)
