"""Phase 5 domain models."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from open_deep_research_app.research_runs.domain.enums import (
    ResearchArtifactType,
    ResearchAttemptStatus,
    ResearchRunEventType,
    ResearchRunOutcome,
    ResearchRunStatus,
)


class ResearchRun(BaseModel):
    research_run_id: str
    workspace_id: str
    snapshot_id: str
    conversation_id: str | None = None
    trigger_message_id: str | None = None
    result_message_id: str | None = None
    status: ResearchRunStatus = ResearchRunStatus.queued
    outcome: ResearchRunOutcome | None = None
    current_attempt_id: str | None = None
    current_attempt_number: int = 0
    idempotency_key: str | None = None
    final_report_artifact_id: str | None = None
    latest_error_code: str | None = None
    latest_error_message: str | None = None
    created_at: datetime
    updated_at: datetime
    started_at: datetime | None = None
    completed_at: datetime | None = None
    canceled_at: datetime | None = None


class ResearchRunAttempt(BaseModel):
    attempt_id: str
    research_run_id: str
    attempt_number: int = Field(ge=1)
    status: ResearchAttemptStatus = ResearchAttemptStatus.queued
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


class ResearchRunEvent(BaseModel):
    event_id: str
    research_run_id: str
    attempt_id: str
    sequence_number: int = Field(ge=0)
    event_type: ResearchRunEventType
    phase: str | None = None
    payload_json: str | None = None
    created_at: datetime


class ResearchRunArtifact(BaseModel):
    artifact_id: str
    research_run_id: str
    attempt_id: str
    artifact_type: ResearchArtifactType
    schema_version: str = "1.0"
    content_json: str | None = None
    content_text: str | None = None
    file_path: str | None = None
    checksum: str | None = None
    metadata_json: str | None = None
    created_at: datetime


class FrozenSourceReference(BaseModel):
    workspace_source_id: str
    document_id: str
    source_type: str
    source_title: str | None = None


class AgentXRuntimeConfig(BaseModel):
    search_api: str = "tavily"
    max_dag_tasks: int = 8
    max_dag_concurrency: int = 3
    allow_external_search: bool = True


class RetrievalResult(BaseModel):
    chunk_id: str = ""
    document_id: str = ""
    content: str = ""
    score: float = 0.0
    source_type: str = ""
    url: str = ""
    title: str = ""


class RetrievalBatchResult(BaseModel):
    results: list[RetrievalResult] = Field(default_factory=list)
    task_id: str = ""
    query: str = ""
    latency_ms: float = 0.0
    provider_trace: dict[str, object] = Field(default_factory=dict)


class ResearchExecutionInput(BaseModel):
    research_run_id: str
    attempt_id: str
    workspace_id: str
    snapshot_id: str
    settings_version_id: str = ""
    snapshot_checksum: str
    snapshot_schema_version: str
    compiler_version: str
    research_brief: str
    coverage_plan: dict[str, Any]
    coverage_id_map: dict[str, str]
    coverage_dependency_order: list[str]
    frozen_sources: list[FrozenSourceReference]
    allow_external_search: bool = True
    source_policy: Any = Field(default_factory=lambda: None)
    frozen_document_ids: list[str] = Field(default_factory=list)
    runtime_config: AgentXRuntimeConfig = Field(default_factory=AgentXRuntimeConfig)
    evidence_store_path: str = ""
    trace_dir: str = ""
    artifact_dir: str = ""
    conversation_id: str | None = None
    trigger_message_id: str | None = None
