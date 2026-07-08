from typing import Literal

from pydantic import BaseModel, Field, model_validator

from open_deep_research_app.research_flow.domain.enums import ResearchSessionStatus
from open_deep_research_app.workspace.domain.settings import WorkspaceModelMatrix


class DAGTaskDraft(BaseModel):
    task_id: str = ""
    title: str = ""
    description: str = ""
    task_type: str = "research"
    depends_on: list[str] = Field(default_factory=list)
    expected_output: str = ""
    priority: str = "medium"
    coverage_ids: list[str] = Field(default_factory=list)
    preferred_source_families: list[str] = Field(default_factory=list)
    objective: str = ""


class DAGPlanDraft(BaseModel):
    plan_id: str = ""
    title: str = ""
    tasks: list[DAGTaskDraft] = Field(default_factory=list)
    open_questions: list[str] = Field(default_factory=list)
    planning_rationale: str = ""


class ResearchSession(BaseModel):
    research_session_id: str
    workspace_id: str
    question: str
    title: str | None = None

    source_scope_mode: str = "all_ready"
    selected_workspace_source_ids: list[str] = Field(default_factory=list)
    allow_external_search: bool = False
    depth: Literal[
        "deep",
        "verified_lite",
        "verified_standard",
        "verified_full",
    ] = "deep"
    review_mode: Literal["guided", "auto"] = "auto"
    source_scope: Literal[
        "workspace_only",
        "workspace_web",
        "web_for_gaps",
    ] = "workspace_only"
    model_matrix: WorkspaceModelMatrix = Field(default_factory=WorkspaceModelMatrix)

    status: str = ResearchSessionStatus.CREATED.value
    current_stage: str = ResearchSessionStatus.CREATED.value

    plan_id: str | None = None
    plan_version_id: str | None = None
    coverage_plan_id: str | None = None
    coverage_version_id: str | None = None
    dag_plan_draft: DAGPlanDraft | None = None

    snapshot_id: str | None = None
    research_run_id: str | None = None
    report_version_id: str | None = None
    verification_id: str | None = None

    coverage_plan_review_deadline_at: str | None = None
    dag_plan_review_deadline_at: str | None = None

    auto_confirm_coverage_plan: bool = True
    auto_confirm_dag_plan: bool = True

    coverage_plan_review_seconds: int = 60
    dag_plan_review_seconds: int = 60

    failed_stage: str | None = None
    error_code: str | None = None
    error_message: str | None = None
    retryable: bool = True

    assistant_conversation_id: str | None = None

    created_at: str | None = None
    updated_at: str | None = None
    completed_at: str | None = None


class CreateSessionRequest(BaseModel):
    question: str = Field(min_length=1)
    depth: Literal[
        "deep",
        "verified_lite",
        "verified_standard",
        "verified_full",
    ] = "deep"
    review_mode: Literal["guided", "auto"] = "auto"
    source_scope: Literal[
        "workspace_only",
        "workspace_web",
        "web_for_gaps",
    ] | None = None
    model_matrix: WorkspaceModelMatrix = Field(default_factory=WorkspaceModelMatrix)
    source_scope_mode: Literal["all_ready", "explicit", "external_allowed"] = "all_ready"
    selected_workspace_source_ids: list[str] = Field(default_factory=list)
    allow_external_search: bool = False
    coverage_plan_review_seconds: int = 60
    dag_plan_review_seconds: int = 60

    @model_validator(mode="after")
    def validate_source_policy(self) -> "CreateSessionRequest":
        if self.review_mode == "auto":
            self.coverage_plan_review_seconds = 0
            self.dag_plan_review_seconds = 0

        # Backward compatibility: older clients used source_scope as the only
        # source-control field. Newer clients can combine source_scope_mode
        # (workspace source set) with source_scope (external retrieval policy).
        if self.source_scope is not None and "source_scope_mode" not in self.model_fields_set:
            if self.source_scope == "workspace_only":
                self.source_scope_mode = "all_ready"
            elif self.source_scope == "workspace_web":
                self.source_scope_mode = "external_allowed"
            else:
                self.source_scope_mode = "all_ready"

        if self.source_scope is not None:
            self.allow_external_search = self.source_scope in {
                "workspace_web",
                "web_for_gaps",
            }
            if self.source_scope_mode == "external_allowed" and not self.allow_external_search:
                raise ValueError(
                    "source_scope_mode='external_allowed' requires source_scope to allow web search."
                )
        elif self.source_scope_mode == "external_allowed":
            self.allow_external_search = True
            self.source_scope = "workspace_web"
        elif self.allow_external_search:
            raise ValueError("External search requires source_scope_mode='external_allowed'.")
        else:
            self.source_scope = "workspace_only"

        if self.source_scope_mode == "explicit" and not self.selected_workspace_source_ids:
            raise ValueError("Explicit source scope requires selected workspace sources.")
        if self.source_scope_mode != "explicit":
            self.selected_workspace_source_ids = []
        return self


class UpdateCoveragePlanRequest(BaseModel):
    items: list[dict] = Field(default_factory=list)


class UpdateDAGPlanRequest(BaseModel):
    tasks: list[dict] = Field(default_factory=list)


class AssistantMessageRequest(BaseModel):
    content: str = Field(min_length=1)
