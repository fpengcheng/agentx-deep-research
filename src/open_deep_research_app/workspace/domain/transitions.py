"""State transition guards for workspace product entities."""

from __future__ import annotations

from open_deep_research_app.core.errors import AppError
from open_deep_research_app.workspace.domain.enums import (
    ConversationStatus,
    WorkspaceSourceBusinessStatus,
    WorkspaceSourceIngestionStatus,
    WorkspaceStatus,
)
from open_deep_research_app.workspace.domain.errors import INVALID_STATE_TRANSITION


def ensure_workspace_transition(current: str, target: str) -> None:
    allowed = {
        WorkspaceStatus.ACTIVE.value: {
            WorkspaceStatus.ARCHIVED.value,
            WorkspaceStatus.DELETING.value,
        },
        WorkspaceStatus.ARCHIVED.value: {
            WorkspaceStatus.ACTIVE.value,
            WorkspaceStatus.DELETING.value,
        },
        WorkspaceStatus.DELETING.value: {WorkspaceStatus.DELETED.value},
        WorkspaceStatus.DELETED.value: set(),
    }
    if target not in allowed.get(current, set()):
        raise AppError(
            code=INVALID_STATE_TRANSITION,
            message=f"Workspace transition {current} -> {target} is not allowed.",
            status_code=409,
        )


def ensure_workspace_source_ingestion_transition(current: str, target: str) -> None:
    allowed = {
        WorkspaceSourceIngestionStatus.PENDING.value: {
            WorkspaceSourceIngestionStatus.QUEUED.value,
        },
        WorkspaceSourceIngestionStatus.QUEUED.value: {
            WorkspaceSourceIngestionStatus.INGESTING.value,
        },
        WorkspaceSourceIngestionStatus.INGESTING.value: {
            WorkspaceSourceIngestionStatus.READY.value,
            WorkspaceSourceIngestionStatus.FAILED.value,
        },
        WorkspaceSourceIngestionStatus.FAILED.value: {
            WorkspaceSourceIngestionStatus.QUEUED.value,
        },
        WorkspaceSourceIngestionStatus.READY.value: {
            WorkspaceSourceIngestionStatus.QUEUED.value,
        },
    }
    if target not in allowed.get(current, set()):
        raise AppError(
            code=INVALID_STATE_TRANSITION,
            message=(
                f"Workspace source ingestion transition {current} -> {target} "
                "is not allowed."
            ),
            status_code=409,
        )


def ensure_workspace_source_business_transition(current: str, target: str) -> None:
    allowed = {
        WorkspaceSourceBusinessStatus.ACTIVE.value: {
            WorkspaceSourceBusinessStatus.INACTIVE.value,
            WorkspaceSourceBusinessStatus.DELETED.value,
        },
        WorkspaceSourceBusinessStatus.INACTIVE.value: {
            WorkspaceSourceBusinessStatus.ACTIVE.value,
            WorkspaceSourceBusinessStatus.DELETED.value,
        },
        WorkspaceSourceBusinessStatus.DELETED.value: set(),
    }
    if target not in allowed.get(current, set()):
        raise AppError(
            code=INVALID_STATE_TRANSITION,
            message=(
                f"Workspace source business transition {current} -> {target} "
                "is not allowed."
            ),
            status_code=409,
        )


def ensure_conversation_transition(current: str, target: str) -> None:
    allowed = {
        ConversationStatus.ACTIVE.value: {ConversationStatus.ARCHIVED.value},
        ConversationStatus.ARCHIVED.value: {ConversationStatus.ACTIVE.value},
    }
    if target not in allowed.get(current, set()):
        raise AppError(
            code=INVALID_STATE_TRANSITION,
            message=f"Conversation transition {current} -> {target} is not allowed.",
            status_code=409,
        )
