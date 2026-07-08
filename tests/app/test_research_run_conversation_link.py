"""Phase 5 conversation link service tests."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest

from open_deep_research_app.core.errors import AppError
from open_deep_research_app.db.app_db import get_connection
from open_deep_research_app.db.migrations import run_migrations
from open_deep_research_app.research_runs.application.conversation_link_service import (
    ConversationLinkService,
)
from open_deep_research_app.research_runs.domain.enums import (
    ResearchRunOutcome,
    ResearchRunStatus,
)
from open_deep_research_app.research_runs.domain.models import (
    ResearchRun,
)
from open_deep_research_app.research_runs.infrastructure.repositories import (
    ResearchRunRepository,
)
from open_deep_research_app.workspace.infrastructure.repositories import (
    ConversationRepository,
    MessageRepository,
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
            "VALUES ('w1', 'w1', 'Test', 'active', '2026-01-01T00:00:00', '2026-01-01T00:00:00')"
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
            "VALUES ('snap-1', '1.0', 'phase4-compiler-v1', 'w1', 'rp-1', 'pv-1', 'abc', "
            "'cp-1', 'cv-1', 'def', 'sv-1', "
            "'{\"mode\":\"all_ready\",\"sources\":[]}', "
            "'brief', '{}', '[]', '[]', 'checksum', '2026-01-01T00:00:00')"
        )
        conn.commit()
    return db_path


def _create_conversation_and_trigger(db_path: Path):
    conversation_repo = ConversationRepository(db_path)
    message_repo = MessageRepository(db_path)

    conv = conversation_repo.create(
        conversation_id="conv-1",
        workspace_id="w1",
        conversation_type="research",
        title="Test Conversation",
        run_id=None,
        report_id=None,
        parent_conversation_id=None,
        forked_from_message_id=None,
        status="active",
        created_at=_utc_now_iso(),
        updated_at=_utc_now_iso(),
    )

    trigger = message_repo.create(
        message_id="msg-1",
        conversation_id="conv-1",
        role="user",
        content="Research this topic.",
        citations=[],
        context_refs=[],
        model_metadata=None,
        created_at=_utc_now_iso(),
        updated_at=_utc_now_iso(),
    )

    return conv, trigger


class TestConversationLink:
    def test_creates_result_message_on_success(self, tmp_path):
        db_path = _setup_db(tmp_path)
        _create_conversation_and_trigger(db_path)

        run_repo = ResearchRunRepository(db_path)
        conversation_repo = ConversationRepository(db_path)
        message_repo = MessageRepository(db_path)

        run = ResearchRun(
            research_run_id="r1",
            workspace_id="w1",
            snapshot_id="snap-1",
            conversation_id="conv-1",
            trigger_message_id="msg-1",
            status=ResearchRunStatus.running,
            outcome=ResearchRunOutcome.complete,
            current_attempt_id="a1",
            current_attempt_number=1,
            created_at=_utc_now(),
            updated_at=_utc_now(),
        )
        run_repo.create(run)

        service = ConversationLinkService(
            conversation_repo=conversation_repo,
            message_repo=message_repo,
            run_repo=run_repo,
        )

        result = service.link_result(
            run=run,
            conversation_id="conv-1",
            trigger_message_id="msg-1",
            result_artifact_id="art-1",
            workspace_id="w1",
        )

        assert result is not None
        assert "message" in result
        assert result["research_run_id"] == "r1"
        assert result["result_artifact_id"] == "art-1"

    def test_updates_conversation_latest_pointers(self, tmp_path):
        db_path = _setup_db(tmp_path)
        _create_conversation_and_trigger(db_path)

        run_repo = ResearchRunRepository(db_path)
        conversation_repo = ConversationRepository(db_path)
        message_repo = MessageRepository(db_path)

        run = ResearchRun(
            research_run_id="r2",
            workspace_id="w1",
            snapshot_id="snap-1",
            conversation_id="conv-1",
            trigger_message_id="msg-1",
            status=ResearchRunStatus.running,
            outcome=ResearchRunOutcome.complete,
            current_attempt_id="a1",
            current_attempt_number=1,
            created_at=_utc_now(),
            updated_at=_utc_now(),
        )
        run_repo.create(run)

        service = ConversationLinkService(
            conversation_repo=conversation_repo,
            message_repo=message_repo,
            run_repo=run_repo,
        )

        service.link_result(
            run=run,
            conversation_id="conv-1",
            trigger_message_id="msg-1",
            result_artifact_id="art-2",
            workspace_id="w1",
        )

        conv = conversation_repo.get_by_id("conv-1")
        assert conv["run_id"] == "r2"
        assert conv["report_id"] == "art-2"

    def test_updates_run_result_message_id(self, tmp_path):
        db_path = _setup_db(tmp_path)
        conv, trigger = _create_conversation_and_trigger(db_path)

        run_repo = ResearchRunRepository(db_path)
        conversation_repo = ConversationRepository(db_path)
        message_repo = MessageRepository(db_path)

        run = ResearchRun(
            research_run_id="r3",
            workspace_id="w1",
            snapshot_id="snap-1",
            conversation_id="conv-1",
            trigger_message_id="msg-1",
            status=ResearchRunStatus.running,
            outcome=ResearchRunOutcome.complete,
            current_attempt_id="a1",
            current_attempt_number=1,
            created_at=_utc_now(),
            updated_at=_utc_now(),
        )
        run_repo.create(run)

        service = ConversationLinkService(
            conversation_repo=conversation_repo,
            message_repo=message_repo,
            run_repo=run_repo,
        )

        result = service.link_result(
            run=run,
            conversation_id="conv-1",
            trigger_message_id="msg-1",
            result_artifact_id="art-3",
            workspace_id="w1",
        )

        updated_run = run_repo.get("r3")
        assert updated_run.result_message_id is not None
        assert updated_run.result_message_id == result["message"]["message_id"]
        assert updated_run.status == ResearchRunStatus.completed

    def test_rejects_cross_workspace_conversation(self, tmp_path):
        db_path = _setup_db(tmp_path)
        _create_conversation_and_trigger(db_path)

        run_repo = ResearchRunRepository(db_path)
        conversation_repo = ConversationRepository(db_path)
        message_repo = MessageRepository(db_path)

        run = ResearchRun(
            research_run_id="r4",
            workspace_id="w1",
            snapshot_id="snap-1",
            conversation_id="conv-1",
            trigger_message_id="msg-1",
            status=ResearchRunStatus.running,
            outcome=ResearchRunOutcome.complete,
            current_attempt_id="a1",
            current_attempt_number=1,
            created_at=_utc_now(),
            updated_at=_utc_now(),
        )
        run_repo.create(run)

        service = ConversationLinkService(
            conversation_repo=conversation_repo,
            message_repo=message_repo,
            run_repo=run_repo,
        )

        with pytest.raises(AppError, match="does not belong"):
            service.link_result(
                run=run,
                conversation_id="conv-1",
                trigger_message_id="msg-1",
                result_artifact_id="art-4",
                workspace_id="w2",
            )

    def test_context_refs_contain_run_and_report(self, tmp_path):
        db_path = _setup_db(tmp_path)
        _create_conversation_and_trigger(db_path)

        run_repo = ResearchRunRepository(db_path)
        conversation_repo = ConversationRepository(db_path)
        message_repo = MessageRepository(db_path)

        run = ResearchRun(
            research_run_id="r5",
            workspace_id="w1",
            snapshot_id="snap-1",
            conversation_id="conv-1",
            trigger_message_id="msg-1",
            status=ResearchRunStatus.running,
            outcome=ResearchRunOutcome.complete,
            current_attempt_id="a1",
            current_attempt_number=1,
            created_at=_utc_now(),
            updated_at=_utc_now(),
        )
        run_repo.create(run)

        service = ConversationLinkService(
            conversation_repo=conversation_repo,
            message_repo=message_repo,
            run_repo=run_repo,
        )

        result = service.link_result(
            run=run,
            conversation_id="conv-1",
            trigger_message_id="msg-1",
            result_artifact_id="art-5",
            workspace_id="w1",
        )

        msg = result["message"]
        context_refs = msg["context_refs"]
        assert len(context_refs) == 2
        ref_types = {ref["resource_type"] for ref in context_refs}
        assert "research_run" in ref_types
        assert "research_artifact" in ref_types

    def test_failed_run_no_result_message(self, tmp_path):
        db_path = _setup_db(tmp_path)

        run_repo = ResearchRunRepository(db_path)
        conversation_repo = ConversationRepository(db_path)
        message_repo = MessageRepository(db_path)

        run = ResearchRun(
            research_run_id="r6",
            workspace_id="w1",
            snapshot_id="snap-1",
            conversation_id=None,
            trigger_message_id=None,
            status=ResearchRunStatus.failed,
            current_attempt_id="a1",
            current_attempt_number=1,
            created_at=_utc_now(),
            updated_at=_utc_now(),
        )
        run_repo.create(run)

        service = ConversationLinkService(
            conversation_repo=conversation_repo,
            message_repo=message_repo,
            run_repo=run_repo,
        )

        # When conversation_id doesn't exist on the run, verify
        # that calling link_result with a non-existent conversation raises an error
        with pytest.raises(AppError, match="not found"):
            service.link_result(
                run=run,
                conversation_id="nonexistent-conv",
                trigger_message_id="nonexistent-msg",
                result_artifact_id="art-6",
                workspace_id="w1",
            )
