from enum import StrEnum


class WorkspaceStatus(StrEnum):
    ACTIVE = "active"
    ARCHIVED = "archived"
    DELETING = "deleting"
    DELETED = "deleted"


class WorkspaceVisibility(StrEnum):
    PRIVATE = "private"


class ConversationType(StrEnum):
    WORKSPACE_QA = "workspace_qa"
    RESEARCH_PREPARATION = "research_preparation"
    REPORT_FOLLOWUP = "report_followup"
    COVERAGE_FOLLOWUP = "coverage_followup"


class ConversationStatus(StrEnum):
    ACTIVE = "active"
    ARCHIVED = "archived"


class MessageRole(StrEnum):
    USER = "user"
    ASSISTANT = "assistant"
    SYSTEM = "system"


class SourceType(StrEnum):
    URL = "url"
    PDF = "pdf"
    FILE = "file"
    TEXT = "text"


class WorkspaceSourceIngestionStatus(StrEnum):
    PENDING = "pending"
    QUEUED = "queued"
    INGESTING = "ingesting"
    READY = "ready"
    FAILED = "failed"


class WorkspaceSourceBusinessStatus(StrEnum):
    ACTIVE = "active"
    INACTIVE = "inactive"
    DELETED = "deleted"


class IngestionJobStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"


class IngestionStage(StrEnum):
    QUEUED = "queued"
    FETCHING = "fetching"
    PARSING = "parsing"
    NORMALIZING = "normalizing"
    CHUNKING = "chunking"
    EMBEDDING = "embedding"
    INDEXING = "indexing"
    FINALIZING = "finalizing"
    COMPLETED = "completed"
    FAILED = "failed"


class IngestionEventType(StrEnum):
    JOB_STARTED = "job_started"
    STAGE_CHANGED = "stage_changed"
    PROGRESS_UPDATED = "progress_updated"
    ASSET_CREATED = "asset_created"
    DOCUMENT_CREATED = "document_created"
    CHUNKS_CREATED = "chunks_created"
    INDEX_COMPLETED = "index_completed"
    JOB_COMPLETED = "job_completed"
    JOB_FAILED = "job_failed"


class AttachmentProcessingStatus(StrEnum):
    PENDING = "pending"
    READY = "ready"
    FAILED = "failed"


class AttachmentContextMode(StrEnum):
    TEMPORARY_CONTEXT = "temporary_context"
    SELECTED_CONTEXT = "selected_context"
