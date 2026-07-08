"""Phase 5 API request/response schemas."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field

from open_deep_research_app.research_runs.domain.models import (
    ResearchRun,
    ResearchRunArtifact,
    ResearchRunAttempt,
    ResearchRunEvent,
)


class CreateRunRequest(BaseModel):
    snapshot_id: str = Field(min_length=1)
    conversation_id: str | None = None
    trigger_message_id: str | None = None
    idempotency_key: str | None = None


class RunResponse(BaseModel):
    research_run_id: str
    workspace_id: str
    snapshot_id: str
    conversation_id: str | None = None
    trigger_message_id: str | None = None
    result_message_id: str | None = None
    status: str
    outcome: str | None = None
    current_attempt_id: str | None = None
    current_attempt_number: int
    idempotency_key: str | None = None
    final_report_artifact_id: str | None = None
    latest_error_code: str | None = None
    latest_error_message: str | None = None
    created_at: datetime
    updated_at: datetime
    started_at: datetime | None = None
    completed_at: datetime | None = None
    canceled_at: datetime | None = None

    @classmethod
    def from_domain(cls, r: ResearchRun) -> RunResponse:
        return cls(
            research_run_id=r.research_run_id,
            workspace_id=r.workspace_id,
            snapshot_id=r.snapshot_id,
            conversation_id=r.conversation_id,
            trigger_message_id=r.trigger_message_id,
            result_message_id=r.result_message_id,
            status=r.status.value,
            outcome=r.outcome.value if r.outcome else None,
            current_attempt_id=r.current_attempt_id,
            current_attempt_number=r.current_attempt_number,
            idempotency_key=r.idempotency_key,
            final_report_artifact_id=r.final_report_artifact_id,
            latest_error_code=r.latest_error_code,
            latest_error_message=r.latest_error_message,
            created_at=r.created_at,
            updated_at=r.updated_at,
            started_at=r.started_at,
            completed_at=r.completed_at,
            canceled_at=r.canceled_at,
        )


class RunListResponse(BaseModel):
    runs: list[RunResponse]

    @classmethod
    def from_domain(cls, runs: list[ResearchRun]) -> RunListResponse:
        return cls(runs=[RunResponse.from_domain(r) for r in runs])


class AttemptResponse(BaseModel):
    attempt_id: str
    research_run_id: str
    attempt_number: int
    status: str
    worker_id: str | None = None
    heartbeat_at: datetime | None = None
    snapshot_checksum: str | None = None
    snapshot_schema_version: str | None = None
    compiler_version: str | None = None
    engine_version: str | None = None
    evidence_store_path: str | None = None
    trace_dir: str | None = None
    artifact_dir: str | None = None
    error_code: str | None = None
    error_message: str | None = None
    failure_phase: str | None = None
    metrics_json: str | None = None
    created_at: datetime
    started_at: datetime | None = None
    finished_at: datetime | None = None

    @classmethod
    def from_domain(cls, a: ResearchRunAttempt) -> AttemptResponse:
        return cls(
            attempt_id=a.attempt_id,
            research_run_id=a.research_run_id,
            attempt_number=a.attempt_number,
            status=a.status.value,
            worker_id=a.worker_id,
            heartbeat_at=a.heartbeat_at,
            snapshot_checksum=a.snapshot_checksum,
            snapshot_schema_version=a.snapshot_schema_version,
            compiler_version=a.compiler_version,
            engine_version=a.engine_version,
            evidence_store_path=a.evidence_store_path,
            trace_dir=a.trace_dir,
            artifact_dir=a.artifact_dir,
            error_code=a.error_code,
            error_message=a.error_message,
            failure_phase=a.failure_phase,
            metrics_json=a.metrics_json,
            created_at=a.created_at,
            started_at=a.started_at,
            finished_at=a.finished_at,
        )


class EventResponse(BaseModel):
    event_id: str
    research_run_id: str
    attempt_id: str
    sequence_number: int
    event_type: str
    phase: str | None = None
    payload_json: str | None = None
    created_at: datetime

    @classmethod
    def from_domain(cls, e: ResearchRunEvent) -> EventResponse:
        return cls(
            event_id=e.event_id,
            research_run_id=e.research_run_id,
            attempt_id=e.attempt_id,
            sequence_number=e.sequence_number,
            event_type=e.event_type.value,
            phase=e.phase,
            payload_json=e.payload_json,
            created_at=e.created_at,
        )


class ArtifactResponse(BaseModel):
    artifact_id: str
    research_run_id: str
    attempt_id: str
    artifact_type: str
    schema_version: str
    content_json: str | None = None
    content_text: str | None = None
    file_path: str | None = None
    checksum: str | None = None
    metadata_json: str | None = None
    created_at: datetime

    @classmethod
    def from_domain(cls, a: ResearchRunArtifact) -> ArtifactResponse:
        return cls(
            artifact_id=a.artifact_id,
            research_run_id=a.research_run_id,
            attempt_id=a.attempt_id,
            artifact_type=a.artifact_type.value,
            schema_version=a.schema_version,
            content_json=a.content_json,
            content_text=a.content_text,
            file_path=a.file_path,
            checksum=a.checksum,
            metadata_json=a.metadata_json,
            created_at=a.created_at,
        )


class ReportResponse(BaseModel):
    artifact_id: str
    content_text: str | None = None
    file_path: str | None = None
    generated_at: datetime


class CancelResponse(BaseModel):
    research_run_id: str
    status: str


class RetryResponse(BaseModel):
    research_run_id: str
    status: str
    new_attempt_id: str
    new_attempt_number: int
