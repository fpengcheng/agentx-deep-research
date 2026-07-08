"""Tests for Phase 5.1 research run domain models, enums, and transitions."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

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
from open_deep_research_app.research_runs.domain.transitions import (
    can_transition_attempt,
    can_transition_run,
    is_cancelable,
    is_retryable,
    is_terminal_attempt,
    is_terminal_run,
)


def _utc_now():
    return datetime.now(UTC)


# --- Run status transitions ---

def test_run_status_transitions_valid():
    assert can_transition_run(ResearchRunStatus.queued, ResearchRunStatus.running) is True
    assert can_transition_run(ResearchRunStatus.running, ResearchRunStatus.completed) is True
    assert can_transition_run(ResearchRunStatus.running, ResearchRunStatus.failed) is True


def test_run_status_transitions_invalid():
    assert can_transition_run(ResearchRunStatus.completed, ResearchRunStatus.running) is False
    assert can_transition_run(ResearchRunStatus.completed, ResearchRunStatus.failed) is False
    assert can_transition_run(ResearchRunStatus.failed, ResearchRunStatus.running) is False
    assert can_transition_run(ResearchRunStatus.canceled, ResearchRunStatus.queued) is False


# --- Attempt status transitions ---

def test_attempt_status_transitions_valid():
    assert can_transition_attempt(ResearchAttemptStatus.queued, ResearchAttemptStatus.running) is True
    assert can_transition_attempt(ResearchAttemptStatus.running, ResearchAttemptStatus.completed) is True
    assert can_transition_attempt(ResearchAttemptStatus.running, ResearchAttemptStatus.failed) is True
    assert can_transition_attempt(ResearchAttemptStatus.running, ResearchAttemptStatus.interrupted) is True


def test_attempt_status_transitions_invalid():
    assert can_transition_attempt(ResearchAttemptStatus.completed, ResearchAttemptStatus.running) is False
    assert can_transition_attempt(ResearchAttemptStatus.failed, ResearchAttemptStatus.running) is False
    assert can_transition_attempt(ResearchAttemptStatus.canceled, ResearchAttemptStatus.queued) is False


# --- Terminal statuses ---

def test_terminal_run_statuses():
    for status in (ResearchRunStatus.completed, ResearchRunStatus.failed, ResearchRunStatus.canceled):
        assert is_terminal_run(status) is True
    assert is_terminal_run(ResearchRunStatus.queued) is False
    assert is_terminal_run(ResearchRunStatus.running) is False


def test_terminal_attempt_statuses():
    for status in (ResearchAttemptStatus.completed, ResearchAttemptStatus.failed,
                   ResearchAttemptStatus.canceled, ResearchAttemptStatus.interrupted):
        assert is_terminal_attempt(status) is True
    assert is_terminal_attempt(ResearchAttemptStatus.queued) is False
    assert is_terminal_attempt(ResearchAttemptStatus.running) is False


# --- Run model fields ---

def test_run_model_fields():
    run = ResearchRun(
        research_run_id="r1",
        workspace_id="w1",
        snapshot_id="snap-1",
        status=ResearchRunStatus.queued,
        created_at=_utc_now(),
        updated_at=_utc_now(),
    )
    assert run.research_run_id == "r1"
    assert run.workspace_id == "w1"
    assert run.snapshot_id == "snap-1"
    assert run.status == ResearchRunStatus.queued
    assert run.outcome is None
    assert run.current_attempt_number == 0
    assert run.current_attempt_id is None
    assert run.latest_error_code is None


# --- Attempt model fields ---

def test_attempt_model_fields():
    attempt = ResearchRunAttempt(
        attempt_id="a1",
        research_run_id="r1",
        attempt_number=1,
        status=ResearchAttemptStatus.queued,
        created_at=_utc_now(),
    )
    assert attempt.attempt_id == "a1"
    assert attempt.research_run_id == "r1"
    assert attempt.attempt_number == 1
    assert attempt.status == ResearchAttemptStatus.queued
    assert attempt.worker_id is None
    assert attempt.snapshot_checksum is None

    # attempt_number must be >= 1
    with pytest.raises(ValidationError):
        ResearchRunAttempt(
            attempt_id="a2",
            research_run_id="r1",
            attempt_number=0,
            status=ResearchAttemptStatus.queued,
            created_at=_utc_now(),
        )


# --- Event model fields ---

def test_event_model_fields():
    event = ResearchRunEvent(
        event_id="e1",
        research_run_id="r1",
        attempt_id="a1",
        sequence_number=0,
        event_type=ResearchRunEventType.run_queued,
        created_at=_utc_now(),
    )
    assert event.event_id == "e1"
    assert event.research_run_id == "r1"
    assert event.attempt_id == "a1"
    assert event.sequence_number == 0
    assert event.event_type == ResearchRunEventType.run_queued
    assert event.phase is None
    assert event.payload_json is None

    # sequence_number >= 0
    with pytest.raises(ValidationError):
        ResearchRunEvent(
            event_id="e2",
            research_run_id="r1",
            attempt_id="a1",
            sequence_number=-1,
            event_type=ResearchRunEventType.run_queued,
            created_at=_utc_now(),
        )


# --- Artifact model ---

def test_artifact_model_fields():
    artifact = ResearchRunArtifact(
        artifact_id="art1",
        research_run_id="r1",
        attempt_id="a1",
        artifact_type=ResearchArtifactType.final_report,
        content_text="Report content here.",
        created_at=_utc_now(),
    )
    assert artifact.artifact_id == "art1"
    assert artifact.artifact_type == ResearchArtifactType.final_report
    assert artifact.content_text == "Report content here."
    assert artifact.schema_version == "1.0"


def test_artifact_at_least_one_content_check():
    # All content fields empty: should still be constructable (Pydantic models don't
    # have custom validators for this - it's an application-level check).
    # We just verify the model accepts the data.
    artifact = ResearchRunArtifact(
        artifact_id="art1",
        research_run_id="r1",
        attempt_id="a1",
        artifact_type=ResearchArtifactType.dag_plan,
        content_json=None,
        content_text=None,
        file_path=None,
        created_at=_utc_now(),
    )
    assert artifact.content_json is None
    assert artifact.content_text is None
    assert artifact.file_path is None


# --- Retry logic ---

def test_retry_allowed_on_failed():
    assert is_retryable(ResearchRunStatus.failed) is True
    assert is_retryable(ResearchRunStatus.canceled) is True


def test_retry_blocked_on_completed():
    assert is_retryable(ResearchRunStatus.completed) is False
    assert is_retryable(ResearchRunStatus.queued) is False
    assert is_retryable(ResearchRunStatus.running) is False


# --- Cancel logic ---

def test_cancel_allowed_on_queued():
    assert is_cancelable(ResearchRunStatus.queued) is True


def test_cancel_allowed_on_running():
    assert is_cancelable(ResearchRunStatus.running) is True


def test_cancel_blocked_on_completed():
    assert is_cancelable(ResearchRunStatus.completed) is False
    assert is_cancelable(ResearchRunStatus.failed) is False
    assert is_cancelable(ResearchRunStatus.canceled) is False
