"""Guided Research Session model."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field

from open_deep_research_app.workspace.infrastructure.ids import uuid7_str


class GuidedResearchSession(BaseModel):
    session_id: str = Field(default_factory=uuid7_str)
    workspace_id: str

    question: str
    title: str | None = None

    source_scope_mode: str = "all_ready"
    selected_workspace_source_ids: list[str] = Field(default_factory=list)
    allow_external_search: bool = False

    status: str = "created"

    coverage_id: str | None = None
    coverage_version_id: str | None = None
    plan_version_id: str | None = None
    dag_plan_id: str | None = None
    snapshot_id: str | None = None
    research_run_id: str | None = None
    report_version_id: str | None = None

    review_deadline_at: datetime | None = None
    review_seconds: int = 60
    auto_confirm: bool = True

    error_code: str | None = None
    error_message: str | None = None

    created_at: datetime = Field(default_factory=lambda: datetime.now())
    updated_at: datetime | None = None
    completed_at: datetime | None = None
