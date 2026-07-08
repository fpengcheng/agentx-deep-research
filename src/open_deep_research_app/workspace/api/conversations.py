from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, File, UploadFile

from open_deep_research_app.db.app_db import get_app_db_path
from open_deep_research_app.storage.paths import get_data_dir
from open_deep_research_app.workspace.application.access_guard import (
    WorkspaceAccessGuard,
)
from open_deep_research_app.workspace.application.conversation_service import (
    ConversationService,
)
from open_deep_research_app.workspace.application.source_service import (
    WorkspaceSourceService,
)
from open_deep_research_app.workspace.domain.schemas import (
    AttachmentListResponse,
    AttachmentPromoteResponse,
    AttachmentResponse,
    ConversationCreateRequest,
    ConversationListResponse,
    ConversationResponse,
    ConversationUpdateRequest,
    IngestionJobResponse,
    MessageCreateRequest,
    MessageListResponse,
    MessageResponse,
    WorkspaceSourceResponse,
)
from open_deep_research_app.workspace.infrastructure.evidence_store_factory import (
    WorkspaceEvidenceStoreFactory,
)
from open_deep_research_app.workspace.infrastructure.path_resolver import (
    WorkspacePathResolver,
)
from open_deep_research_app.workspace.infrastructure.repositories import (
    ConversationAttachmentRepository,
    ConversationRepository,
    IngestionEventRepository,
    IngestionJobRepository,
    MessageRepository,
    SourceAssetRepository,
    WorkspaceRepository,
    WorkspaceSettingsVersionRepository,
    WorkspaceSourceRepository,
)
from open_deep_research_app.workspace.infrastructure.storage import LocalStorageAdapter

router = APIRouter(tags=["conversations"])


def _conversation_service() -> ConversationService:
    storage = LocalStorageAdapter(get_data_dir())
    path_resolver = WorkspacePathResolver()
    workspace_repo = WorkspaceRepository(get_app_db_path())
    access_guard = WorkspaceAccessGuard(workspace_repo=workspace_repo)
    source_service = WorkspaceSourceService(
        access_guard=access_guard,
        settings_repo=WorkspaceSettingsVersionRepository(get_app_db_path()),
        source_repo=WorkspaceSourceRepository(get_app_db_path()),
        asset_repo=SourceAssetRepository(get_app_db_path()),
        job_repo=IngestionJobRepository(get_app_db_path()),
        event_repo=IngestionEventRepository(get_app_db_path()),
        storage=storage,
        path_resolver=path_resolver,
        evidence_factory=WorkspaceEvidenceStoreFactory(
            storage=storage,
            path_resolver=path_resolver,
        ),
    )
    return ConversationService(
        access_guard=access_guard,
        conversation_repo=ConversationRepository(get_app_db_path()),
        message_repo=MessageRepository(get_app_db_path()),
        attachment_repo=ConversationAttachmentRepository(get_app_db_path()),
        asset_repo=SourceAssetRepository(get_app_db_path()),
        source_service=source_service,
        path_resolver=path_resolver,
    )


@router.post(
    "/workspaces/{workspace_id}/conversations",
    response_model=ConversationResponse,
)
def create_conversation(
    workspace_id: str,
    request: ConversationCreateRequest,
    service: Annotated[ConversationService, Depends(_conversation_service)],
) -> ConversationResponse:
    return ConversationResponse.model_validate(
        service.create_conversation(
            workspace_id,
            title=request.title,
            conversation_type=request.conversation_type.value,
        )
    )


@router.get(
    "/workspaces/{workspace_id}/conversations",
    response_model=ConversationListResponse,
)
def list_conversations(
    workspace_id: str,
    service: Annotated[ConversationService, Depends(_conversation_service)],
) -> ConversationListResponse:
    return ConversationListResponse(
        items=[
            ConversationResponse.model_validate(item)
            for item in service.list_conversations(workspace_id)
        ]
    )


@router.get(
    "/workspaces/{workspace_id}/conversations/{conversation_id}",
    response_model=ConversationResponse,
)
def get_conversation(
    workspace_id: str,
    conversation_id: str,
    service: Annotated[ConversationService, Depends(_conversation_service)],
) -> ConversationResponse:
    return ConversationResponse.model_validate(
        service.get_conversation(workspace_id, conversation_id)
    )


@router.patch(
    "/workspaces/{workspace_id}/conversations/{conversation_id}",
    response_model=ConversationResponse,
)
def update_conversation(
    workspace_id: str,
    conversation_id: str,
    request: ConversationUpdateRequest,
    service: Annotated[ConversationService, Depends(_conversation_service)],
) -> ConversationResponse:
    return ConversationResponse.model_validate(
        service.update_conversation(
            workspace_id,
            conversation_id,
            title=request.title,
        )
    )


@router.post(
    "/workspaces/{workspace_id}/conversations/{conversation_id}/archive",
    response_model=ConversationResponse,
)
def archive_conversation(
    workspace_id: str,
    conversation_id: str,
    service: Annotated[ConversationService, Depends(_conversation_service)],
) -> ConversationResponse:
    return ConversationResponse.model_validate(
        service.archive_conversation(workspace_id, conversation_id)
    )


@router.post(
    "/workspaces/{workspace_id}/conversations/{conversation_id}/restore",
    response_model=ConversationResponse,
)
def restore_conversation(
    workspace_id: str,
    conversation_id: str,
    service: Annotated[ConversationService, Depends(_conversation_service)],
) -> ConversationResponse:
    return ConversationResponse.model_validate(
        service.restore_conversation(workspace_id, conversation_id)
    )


@router.post(
    "/workspaces/{workspace_id}/conversations/{conversation_id}/messages",
    response_model=MessageResponse,
)
def create_message(
    workspace_id: str,
    conversation_id: str,
    request: MessageCreateRequest,
    service: Annotated[ConversationService, Depends(_conversation_service)],
) -> MessageResponse:
    return MessageResponse.model_validate(
        service.create_message(
            workspace_id,
            conversation_id,
            role=request.role.value,
            content=request.content,
            citations=request.citations,
            context_refs=request.context_refs,
            model_metadata=request.model_metadata,
        )
    )


@router.get(
    "/workspaces/{workspace_id}/conversations/{conversation_id}/messages",
    response_model=MessageListResponse,
)
def list_messages(
    workspace_id: str,
    conversation_id: str,
    service: Annotated[ConversationService, Depends(_conversation_service)],
) -> MessageListResponse:
    return MessageListResponse(
        items=[
            MessageResponse.model_validate(item)
            for item in service.list_messages(workspace_id, conversation_id)
        ]
    )


@router.post(
    "/workspaces/{workspace_id}/conversations/{conversation_id}/attachments",
    response_model=AttachmentResponse,
)
def create_attachment(
    workspace_id: str,
    conversation_id: str,
    file: Annotated[UploadFile, File(...)],
    service: Annotated[ConversationService, Depends(_conversation_service)],
) -> AttachmentResponse:
    return AttachmentResponse.model_validate(
        service.create_attachment(
            workspace_id,
            conversation_id,
            filename=file.filename or "attachment.bin",
            raw_bytes=file.file.read(),
            content_type=file.content_type,
        )
    )


@router.get(
    "/workspaces/{workspace_id}/conversations/{conversation_id}/attachments",
    response_model=AttachmentListResponse,
)
def list_attachments(
    workspace_id: str,
    conversation_id: str,
    service: Annotated[ConversationService, Depends(_conversation_service)],
) -> AttachmentListResponse:
    return AttachmentListResponse(
        items=[
            AttachmentResponse.model_validate(item)
            for item in service.list_attachments(workspace_id, conversation_id)
        ]
    )


@router.post(
    "/workspaces/{workspace_id}/attachments/{attachment_id}/promote",
    response_model=AttachmentPromoteResponse,
)
def promote_attachment(
    workspace_id: str,
    attachment_id: str,
    service: Annotated[ConversationService, Depends(_conversation_service)],
) -> AttachmentPromoteResponse:
    result = service.promote_attachment(workspace_id, attachment_id)
    return AttachmentPromoteResponse(
        attachment=AttachmentResponse.model_validate(result["attachment"]),
        source=WorkspaceSourceResponse.model_validate(result["source"]),
        job=IngestionJobResponse.model_validate(result["job"]),
    )
