"""API and persistence-facing schemas for workspace flows."""

from __future__ import annotations

from pydantic import BaseModel, Field

from open_deep_research_app.workspace.domain.enums import (
    AttachmentContextMode,
    AttachmentProcessingStatus,
    ConversationStatus,
    ConversationType,
    IngestionJobStatus,
    IngestionStage,
    MessageRole,
    SourceType,
    WorkspaceSourceBusinessStatus,
    WorkspaceSourceIngestionStatus,
    WorkspaceStatus,
    WorkspaceVisibility,
)
from open_deep_research_app.workspace.domain.settings import WorkspaceSettingsPayload


class WorkspaceCreateRequest(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=4000)
    slug: str | None = Field(default=None, max_length=200)
    settings: WorkspaceSettingsPayload = Field(default_factory=WorkspaceSettingsPayload)


class WorkspaceUpdateRequest(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=4000)


class WorkspaceResponse(BaseModel):
    workspace_id: str
    slug: str
    title: str
    description: str | None = None
    status: WorkspaceStatus
    visibility: WorkspaceVisibility
    protected_at: str | None = None
    archived_at: str | None = None
    deleted_at: str | None = None
    active_settings_version_id: str | None = None
    created_at: str
    updated_at: str


class WorkspaceListResponse(BaseModel):
    items: list[WorkspaceResponse]


class SettingsVersionResponse(BaseModel):
    settings_version_id: str
    workspace_id: str
    version: int
    settings: WorkspaceSettingsPayload
    created_at: str
    activated_at: str | None = None


class WorkspaceSettingsResponse(BaseModel):
    workspace_id: str
    active_settings_version_id: str
    active_version: int
    settings: WorkspaceSettingsPayload


class WorkspaceSettingsUpdateRequest(BaseModel):
    settings: WorkspaceSettingsPayload


class WorkspaceSettingsVersionsResponse(BaseModel):
    items: list[SettingsVersionResponse]


class WorkspaceHealthDatabase(BaseModel):
    workspace_row: bool
    active_settings: bool


class WorkspaceHealthStorage(BaseModel):
    manifest: bool
    root_readable: bool
    root_writable: bool


class WorkspaceHealthEvidenceStore(BaseModel):
    exists: bool
    readable: bool
    writable: bool
    schema_version: int | None = None


class WorkspaceHealthResponse(BaseModel):
    workspace_id: str
    status: str
    database: WorkspaceHealthDatabase
    storage: WorkspaceHealthStorage
    evidence_store: WorkspaceHealthEvidenceStore
    issues: list[str] = Field(default_factory=list)


class UrlSourceCreateRequest(BaseModel):
    url: str = Field(min_length=1, max_length=4000)
    title: str | None = Field(default=None, max_length=255)
    promotion_metadata: dict | None = None


class RunSourcePromotionRequest(BaseModel):
    run_source_id: str = Field(min_length=1, max_length=255)
    reason: str | None = Field(default=None, max_length=1000)


class RunSourceBatchPromotionRequest(BaseModel):
    mode: str = Field(default="selected", max_length=64)
    run_source_ids: list[str] = Field(default_factory=list, max_length=200)
    reason: str | None = Field(default=None, max_length=1000)


class TextSourceCreateRequest(BaseModel):
    text: str = Field(min_length=1)
    title: str | None = Field(default=None, max_length=255)


class WorkspaceSourceResponse(BaseModel):
    workspace_source_id: str
    workspace_id: str
    current_asset_id: str | None = None
    title: str
    source_type: SourceType
    source_locator: dict
    ingestion_status: WorkspaceSourceIngestionStatus
    business_status: WorkspaceSourceBusinessStatus
    document_id: str | None = None
    chunk_count: int
    error_code: str | None = None
    error_message: str | None = None
    created_at: str
    updated_at: str


class WorkspaceSourceListResponse(BaseModel):
    items: list[WorkspaceSourceResponse]


class IngestionJobResponse(BaseModel):
    ingestion_job_id: str
    workspace_source_id: str
    asset_id: str | None = None
    status: IngestionJobStatus
    current_stage: IngestionStage
    progress_current: int
    progress_total: int
    parser_version: str
    chunker_version: str
    embedding_profile_id: str | None = None
    idempotency_key: str
    error_code: str | None = None
    error_message: str | None = None
    created_at: str
    started_at: str | None = None
    completed_at: str | None = None


class IngestionJobListResponse(BaseModel):
    items: list[IngestionJobResponse]


class IngestionEventResponse(BaseModel):
    ingestion_event_id: str
    ingestion_job_id: str
    event_type: str
    payload: dict
    created_at: str


class IngestionEventListResponse(BaseModel):
    items: list[IngestionEventResponse]


class SourceCreateResponse(BaseModel):
    source: WorkspaceSourceResponse
    job: IngestionJobResponse


class RunSourcePromotionResponse(BaseModel):
    run_source_id: str
    status: str
    source: WorkspaceSourceResponse
    job: IngestionJobResponse | None = None
    promotion_metadata: dict = Field(default_factory=dict)


class RunSourceBatchPromotionResponse(BaseModel):
    mode: str
    requested_count: int
    promoted_count: int
    already_promoted_count: int
    skipped_count: int
    results: list[RunSourcePromotionResponse] = Field(default_factory=list)
    skipped: list[dict] = Field(default_factory=list)


class ConversationCreateRequest(BaseModel):
    title: str = Field(min_length=1, max_length=255)
    conversation_type: ConversationType = Field(
        default=ConversationType.WORKSPACE_QA
    )


class ConversationUpdateRequest(BaseModel):
    title: str = Field(min_length=1, max_length=255)


class ConversationResponse(BaseModel):
    conversation_id: str
    workspace_id: str
    conversation_type: ConversationType
    title: str
    run_id: str | None = None
    report_id: str | None = None
    parent_conversation_id: str | None = None
    forked_from_message_id: str | None = None
    status: ConversationStatus
    created_at: str
    updated_at: str


class ConversationListResponse(BaseModel):
    items: list[ConversationResponse]


class MessageCreateRequest(BaseModel):
    role: MessageRole = Field(default=MessageRole.USER)
    content: str = Field(min_length=1)
    citations: list[dict] = Field(default_factory=list)
    context_refs: list[dict] = Field(default_factory=list)
    model_metadata: dict | None = None


class MessageResponse(BaseModel):
    message_id: str
    conversation_id: str
    role: MessageRole
    content: str
    citations: list[dict]
    context_refs: list[dict]
    model_metadata: dict | None = None
    created_at: str
    updated_at: str


class MessageListResponse(BaseModel):
    items: list[MessageResponse]


class AttachmentResponse(BaseModel):
    attachment_id: str
    conversation_id: str
    asset_id: str
    processing_status: AttachmentProcessingStatus
    context_mode: AttachmentContextMode
    expires_at: str | None = None
    promoted_workspace_source_id: str | None = None
    created_at: str
    updated_at: str


class AttachmentListResponse(BaseModel):
    items: list[AttachmentResponse]


class AttachmentPromoteResponse(BaseModel):
    attachment: AttachmentResponse
    source: WorkspaceSourceResponse
    job: IngestionJobResponse
