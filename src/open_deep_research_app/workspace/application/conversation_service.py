"""Conversation, message, and attachment services."""

from __future__ import annotations

import logging

from open_deep_research_app.core.errors import AppError
from open_deep_research_app.workspace.application.access_guard import (
    WorkspaceAccessGuard,
)
from open_deep_research_app.workspace.application.context import WorkspaceContext
from open_deep_research_app.workspace.application.lifecycle_service import utc_now_iso
from open_deep_research_app.workspace.application.source_service import (
    WorkspaceSourceService,
)
from open_deep_research_app.workspace.domain.enums import (
    AttachmentContextMode,
    AttachmentProcessingStatus,
    ConversationStatus,
    ConversationType,
)
from open_deep_research_app.workspace.domain.errors import (
    ATTACHMENT_NOT_FOUND,
    CONVERSATION_ARCHIVED,
    CONVERSATION_NOT_FOUND,
    CROSS_WORKSPACE_RESOURCE_ACCESS,
    INVALID_STATE_TRANSITION,
)
from open_deep_research_app.workspace.domain.transitions import (
    ensure_conversation_transition,
)
from open_deep_research_app.workspace.infrastructure.ids import uuid7_str
from open_deep_research_app.workspace.infrastructure.path_resolver import (
    WorkspacePathResolver,
)
from open_deep_research_app.workspace.infrastructure.repositories import (
    ConversationAttachmentRepository,
    ConversationRepository,
    MessageRepository,
    SourceAssetRepository,
)

logger = logging.getLogger(__name__)


class ConversationService:
    def __init__(
        self,
        *,
        access_guard: WorkspaceAccessGuard,
        conversation_repo: ConversationRepository,
        message_repo: MessageRepository,
        attachment_repo: ConversationAttachmentRepository,
        asset_repo: SourceAssetRepository,
        source_service: WorkspaceSourceService,
        path_resolver: WorkspacePathResolver,
    ) -> None:
        self.access_guard = access_guard
        self.conversation_repo = conversation_repo
        self.message_repo = message_repo
        self.attachment_repo = attachment_repo
        self.asset_repo = asset_repo
        self.source_service = source_service
        self.path_resolver = path_resolver

    def create_conversation(
        self,
        workspace_id: str,
        *,
        title: str,
        conversation_type: str,
    ) -> dict:
        context = self._mutable_workspace_context(workspace_id)
        if conversation_type not in {
            ConversationType.WORKSPACE_QA.value,
            ConversationType.RESEARCH_PREPARATION.value,
            ConversationType.REPORT_FOLLOWUP.value,
        }:
            raise AppError(
                code=INVALID_STATE_TRANSITION,
                message="Unsupported conversation type.",
                status_code=400,
            )
        timestamp = utc_now_iso()
        return self.conversation_repo.create(
            conversation_id=uuid7_str(),
            workspace_id=context.workspace_id,
            conversation_type=conversation_type,
            title=title,
            run_id=None,
            report_id=None,
            parent_conversation_id=None,
            forked_from_message_id=None,
            status=ConversationStatus.ACTIVE.value,
            created_at=timestamp,
            updated_at=timestamp,
        )

    def list_conversations(self, workspace_id: str) -> list[dict]:
        context = self._workspace_context(workspace_id)
        return self.conversation_repo.list_for_workspace(context.workspace_id)

    def get_conversation(self, workspace_id: str, conversation_id: str) -> dict:
        context = self._workspace_context(workspace_id)
        conversation = self.conversation_repo.get_by_id(conversation_id)
        if conversation is None or conversation["workspace_id"] != context.workspace_id:
            raise AppError(
                code=CONVERSATION_NOT_FOUND,
                message="Conversation was not found.",
                status_code=404,
            )
        return conversation

    def update_conversation(
        self, workspace_id: str, conversation_id: str, *, title: str
    ) -> dict:
        conversation = self.get_conversation(workspace_id, conversation_id)
        self.access_guard.require_mutable_workspace(workspace_id)
        return self.conversation_repo.update_fields(
            conversation["conversation_id"],
            fields={"title": title, "updated_at": utc_now_iso()},
        )

    def archive_conversation(self, workspace_id: str, conversation_id: str) -> dict:
        conversation = self.get_conversation(workspace_id, conversation_id)
        ensure_conversation_transition(
            conversation["status"],
            ConversationStatus.ARCHIVED.value,
        )
        logger.info(
            "conversation_archived",
            extra={
                "workspace_id": workspace_id,
                "conversation_id": conversation["conversation_id"],
                "operation": "archive_conversation",
            },
        )
        return self.conversation_repo.update_fields(
            conversation["conversation_id"],
            fields={
                "status": ConversationStatus.ARCHIVED.value,
                "updated_at": utc_now_iso(),
            },
        )

    def restore_conversation(self, workspace_id: str, conversation_id: str) -> dict:
        conversation = self.get_conversation(workspace_id, conversation_id)
        self.access_guard.require_mutable_workspace(workspace_id)
        ensure_conversation_transition(
            conversation["status"],
            ConversationStatus.ACTIVE.value,
        )
        logger.info(
            "conversation_restored",
            extra={
                "workspace_id": workspace_id,
                "conversation_id": conversation["conversation_id"],
                "operation": "restore_conversation",
            },
        )
        return self.conversation_repo.update_fields(
            conversation["conversation_id"],
            fields={
                "status": ConversationStatus.ACTIVE.value,
                "updated_at": utc_now_iso(),
            },
        )

    def create_message(
        self,
        workspace_id: str,
        conversation_id: str,
        *,
        role: str,
        content: str,
        citations: list[dict],
        context_refs: list[dict],
        model_metadata: dict | None,
    ) -> dict:
        conversation = self.get_conversation(workspace_id, conversation_id)
        if conversation["status"] != ConversationStatus.ACTIVE.value:
            raise AppError(
                code=CONVERSATION_ARCHIVED,
                message="Archived conversations cannot accept new messages.",
                status_code=409,
            )
        self._validate_context_refs(
            workspace_id=workspace_id,
            context_refs=context_refs,
        )
        timestamp = utc_now_iso()
        return self.message_repo.create(
            message_id=uuid7_str(),
            conversation_id=conversation["conversation_id"],
            role=role,
            content=content,
            citations=citations,
            context_refs=context_refs,
            model_metadata=model_metadata,
            created_at=timestamp,
            updated_at=timestamp,
        )

    def list_messages(self, workspace_id: str, conversation_id: str) -> list[dict]:
        conversation = self.get_conversation(workspace_id, conversation_id)
        return self.message_repo.list_for_conversation(conversation["conversation_id"])

    def create_attachment(
        self,
        workspace_id: str,
        conversation_id: str,
        *,
        filename: str,
        raw_bytes: bytes,
        content_type: str | None,
    ) -> dict:
        conversation = self.get_conversation(workspace_id, conversation_id)
        self.access_guard.require_mutable_workspace(workspace_id)
        if conversation["status"] != ConversationStatus.ACTIVE.value:
            raise AppError(
                code=CONVERSATION_ARCHIVED,
                message="Archived conversations cannot accept new attachments.",
                status_code=409,
            )
        asset = self.source_service._get_or_create_asset(
            source_type="attachment",
            raw_bytes=raw_bytes,
            mime_type=content_type or "application/octet-stream",
            original_filename=filename,
            canonical_url=None,
            metadata={"attachment": True},
        )
        existing = self.attachment_repo.find_by_conversation_and_asset(
            conversation_id=conversation["conversation_id"],
            asset_id=asset["asset_id"],
        )
        if existing is not None:
            return existing
        timestamp = utc_now_iso()
        return self.attachment_repo.create(
            attachment_id=uuid7_str(),
            conversation_id=conversation["conversation_id"],
            asset_id=asset["asset_id"],
            processing_status=AttachmentProcessingStatus.READY.value,
            context_mode=AttachmentContextMode.TEMPORARY_CONTEXT.value,
            expires_at=None,
            promoted_workspace_source_id=None,
            created_at=timestamp,
            updated_at=timestamp,
        )

    def list_attachments(self, workspace_id: str, conversation_id: str) -> list[dict]:
        conversation = self.get_conversation(workspace_id, conversation_id)
        return self.attachment_repo.list_for_conversation(conversation["conversation_id"])

    def promote_attachment(self, workspace_id: str, attachment_id: str) -> dict:
        workspace = self.access_guard.require_mutable_workspace(workspace_id)
        attachment = self.attachment_repo.get_by_id(attachment_id)
        if attachment is None:
            raise AppError(
                code=ATTACHMENT_NOT_FOUND,
                message="Attachment was not found.",
                status_code=404,
            )
        conversation = self.conversation_repo.get_by_id(attachment["conversation_id"])
        if conversation is None or conversation["workspace_id"] != workspace["workspace_id"]:
            raise AppError(
                code=CROSS_WORKSPACE_RESOURCE_ACCESS,
                message="Attachment does not belong to the requested workspace.",
                status_code=404,
            )
        if attachment["promoted_workspace_source_id"]:
            source = self.source_service.get_source(
                workspace["workspace_id"],
                attachment["promoted_workspace_source_id"],
            )
            jobs = self.source_service.job_repo.list_for_workspace_source(
                source["workspace_source_id"]
            )
            job = jobs[0]
            return {"attachment": attachment, "source": source, "job": job}

        asset = self.asset_repo.get_by_id(attachment["asset_id"])
        if asset is None:
            raise AppError(
                code=ATTACHMENT_NOT_FOUND,
                message="Attachment asset was not found.",
                status_code=404,
            )
        mime_type = (asset["mime_type"] or "").lower()
        if "pdf" in mime_type:
            result = self.source_service.create_pdf_source(
                workspace["workspace_id"],
                filename=asset["original_filename"] or "attachment.pdf",
                raw_bytes=self.source_service.storage.read_bytes(asset["storage_key"]),
                content_type=asset["mime_type"],
                title=asset["original_filename"],
            )
        else:
            result = self.source_service.create_text_source(
                workspace["workspace_id"],
                title=asset["original_filename"] or "Attachment",
                text=self.source_service.storage.read_text(asset["storage_key"]),
            )
        updated_attachment = self.attachment_repo.update_fields(
            attachment["attachment_id"],
            fields={
                "promoted_workspace_source_id": result["source"]["workspace_source_id"],
                "updated_at": utc_now_iso(),
            },
        )
        logger.info(
            "attachment_promoted",
            extra={
                "workspace_id": workspace["workspace_id"],
                "conversation_id": conversation["conversation_id"],
                "attachment_id": attachment["attachment_id"],
                "workspace_source_id": result["source"]["workspace_source_id"],
                "operation": "promote_attachment",
            },
        )
        return {
            "attachment": updated_attachment,
            "source": result["source"],
            "job": result["job"],
        }

    def _validate_context_refs(
        self,
        *,
        workspace_id: str,
        context_refs: list[dict],
    ) -> None:
        for ref in context_refs:
            if not isinstance(ref, dict):
                continue
            resource_type = str(ref.get("resource_type") or "").strip()
            resource_id = str(ref.get("resource_id") or "").strip()

            if not resource_type or not resource_id:
                if ref.get("workspace_source_id"):
                    resource_type = "workspace_source"
                    resource_id = str(ref["workspace_source_id"])
                elif ref.get("conversation_id"):
                    resource_type = "conversation"
                    resource_id = str(ref["conversation_id"])
                elif ref.get("attachment_id"):
                    resource_type = "attachment"
                    resource_id = str(ref["attachment_id"])

            if resource_type == "workspace_source" and resource_id:
                source = self.source_service.source_repo.get_by_id(resource_id)
                if source is None:
                    raise AppError(
                        code="SOURCE_NOT_FOUND",
                        message="Context reference source was not found.",
                        status_code=404,
                    )
                if source["workspace_id"] != workspace_id:
                    raise AppError(
                        code=CROSS_WORKSPACE_RESOURCE_ACCESS,
                        message="Context reference source does not belong to this workspace.",
                        status_code=404,
                    )
                continue

            if resource_type == "conversation" and resource_id:
                conversation = self.conversation_repo.get_by_id(resource_id)
                if conversation is None:
                    raise AppError(
                        code=CONVERSATION_NOT_FOUND,
                        message="Context reference conversation was not found.",
                        status_code=404,
                    )
                if conversation["workspace_id"] != workspace_id:
                    raise AppError(
                        code=CROSS_WORKSPACE_RESOURCE_ACCESS,
                        message="Context reference conversation does not belong to this workspace.",
                        status_code=404,
                    )
                continue

            if resource_type == "attachment" and resource_id:
                attachment = self.attachment_repo.get_by_id(resource_id)
                if attachment is None:
                    raise AppError(
                        code=ATTACHMENT_NOT_FOUND,
                        message="Context reference attachment was not found.",
                        status_code=404,
                    )
                conversation = self.conversation_repo.get_by_id(attachment["conversation_id"])
                if conversation is None or conversation["workspace_id"] != workspace_id:
                    raise AppError(
                        code=CROSS_WORKSPACE_RESOURCE_ACCESS,
                        message="Context reference attachment does not belong to this workspace.",
                        status_code=404,
                    )

    def _workspace_context(self, workspace_id: str) -> WorkspaceContext:
        workspace = self.access_guard.require_workspace(workspace_id)
        return WorkspaceContext(
            workspace_id=workspace["workspace_id"],
            evidence_store_key=self.path_resolver.workspace_evidence_store_key(
                workspace["workspace_id"]
            ),
            source_root_key=self.path_resolver.workspace_source_root_key(
                workspace["workspace_id"]
            ),
            run_root_key=self.path_resolver.workspace_run_root_key(
                workspace["workspace_id"]
            ),
            active_settings_version_id=workspace["active_settings_version_id"],
        )

    def _mutable_workspace_context(self, workspace_id: str) -> WorkspaceContext:
        workspace = self.access_guard.require_mutable_workspace(workspace_id)
        return WorkspaceContext(
            workspace_id=workspace["workspace_id"],
            evidence_store_key=self.path_resolver.workspace_evidence_store_key(
                workspace["workspace_id"]
            ),
            source_root_key=self.path_resolver.workspace_source_root_key(
                workspace["workspace_id"]
            ),
            run_root_key=self.path_resolver.workspace_run_root_key(
                workspace["workspace_id"]
            ),
            active_settings_version_id=workspace["active_settings_version_id"],
        )
