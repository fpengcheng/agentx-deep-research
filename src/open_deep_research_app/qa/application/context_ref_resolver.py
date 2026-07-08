"""Resolve Phase 3 source scope from explicit refs and workspace state."""

from __future__ import annotations

from open_deep_research_app.core.errors import AppError
from open_deep_research_app.qa.domain.errors import (
    ATTACHMENT_NOT_SEARCHABLE,
    CONTEXT_REF_UNRESOLVABLE,
    SOURCE_SCOPE_EMPTY,
)
from open_deep_research_app.qa.domain.models import ResolvedContext, SourceScope
from open_deep_research_app.workspace.application.access_guard import (
    WorkspaceAccessGuard,
)
from open_deep_research_app.workspace.domain.errors import (
    CROSS_WORKSPACE_RESOURCE_ACCESS,
)
from open_deep_research_app.workspace.infrastructure.repositories import (
    ConversationAttachmentRepository,
    ConversationRepository,
    MessageRepository,
    WorkspaceSourceRepository,
)


class ContextRefResolver:
    def __init__(
        self,
        *,
        access_guard: WorkspaceAccessGuard,
        source_repo: WorkspaceSourceRepository,
        conversation_repo: ConversationRepository,
        message_repo: MessageRepository,
        attachment_repo: ConversationAttachmentRepository,
    ) -> None:
        self.access_guard = access_guard
        self.source_repo = source_repo
        self.conversation_repo = conversation_repo
        self.message_repo = message_repo
        self.attachment_repo = attachment_repo

    def resolve(
        self,
        *,
        workspace_id: str,
        conversation_id: str,
        context_refs: list[dict],
        explicit_workspace_source_ids: list[str] | None = None,
        ) -> ResolvedContext:
        workspace = self.access_guard.require_workspace(workspace_id)
        conversation = self.conversation_repo.get_by_id(conversation_id)
        if conversation is None or conversation["workspace_id"] != workspace["workspace_id"]:
            raise AppError(
                code=CONTEXT_REF_UNRESOLVABLE,
                message="Conversation context is invalid for this workspace.",
                status_code=404,
            )

        scoped_source_ids: list[str] = []
        explicit_message_ids: list[str] = []
        attachment_ids: list[str] = []
        warnings: list[str] = []

        for source_id in explicit_workspace_source_ids or []:
            source = self.source_repo.get_by_id(source_id)
            if source is None:
                    raise AppError(
                        code=CONTEXT_REF_UNRESOLVABLE,
                        message="Explicit source scope could not be resolved.",
                        status_code=404,
                    )
            if source["workspace_id"] != workspace["workspace_id"]:
                raise AppError(
                    code=CROSS_WORKSPACE_RESOURCE_ACCESS,
                    message="Explicit source scope does not belong to this workspace.",
                    status_code=404,
                )
            if source["business_status"] != "active" or source["ingestion_status"] != "ready":
                raise AppError(
                    code=CONTEXT_REF_UNRESOLVABLE,
                    message="Explicit source scope is not ready for retrieval.",
                    status_code=409,
                )
            if source_id not in scoped_source_ids:
                scoped_source_ids.append(source_id)

        for ref in context_refs:
            resource_type = str(ref.get("resource_type") or "").strip()
            resource_id = str(ref.get("resource_id") or "").strip()
            if not resource_type or not resource_id:
                continue
            if resource_type == "workspace_source":
                source = self.source_repo.get_by_id(resource_id)
                if source is None:
                    raise AppError(
                        code=CONTEXT_REF_UNRESOLVABLE,
                        message="Workspace source context ref could not be resolved.",
                        status_code=404,
                    )
                if source["workspace_id"] != workspace["workspace_id"]:
                    raise AppError(
                        code=CROSS_WORKSPACE_RESOURCE_ACCESS,
                        message="Workspace source context ref crosses workspace boundary.",
                        status_code=404,
                    )
                if source["business_status"] != "active" or source["ingestion_status"] != "ready":
                    raise AppError(
                        code=CONTEXT_REF_UNRESOLVABLE,
                        message="Workspace source context ref is not ready for retrieval.",
                        status_code=409,
                    )
                if resource_id not in scoped_source_ids:
                    scoped_source_ids.append(resource_id)
                continue
            if resource_type == "message":
                message = self.message_repo.get_by_id(resource_id)
                if message is None:
                    raise AppError(
                        code=CONTEXT_REF_UNRESOLVABLE,
                        message="Message context ref could not be resolved.",
                        status_code=404,
                    )
                target_conversation = self.conversation_repo.get_by_id(message["conversation_id"])
                if (
                    target_conversation is None
                    or target_conversation["workspace_id"] != workspace["workspace_id"]
                ):
                    raise AppError(
                        code=CROSS_WORKSPACE_RESOURCE_ACCESS,
                        message="Message context ref crosses workspace boundary.",
                        status_code=404,
                    )
                explicit_message_ids.append(resource_id)
                continue
            if resource_type == "conversation":
                target_conversation = self.conversation_repo.get_by_id(resource_id)
                if (
                    target_conversation is None
                    or target_conversation["workspace_id"] != workspace["workspace_id"]
                ):
                    raise AppError(
                        code=CROSS_WORKSPACE_RESOURCE_ACCESS,
                        message="Conversation context ref crosses workspace boundary.",
                        status_code=404,
                    )
                continue
            if resource_type == "attachment":
                attachment = self.attachment_repo.get_by_id(resource_id)
                if attachment is None:
                    raise AppError(
                        code=CONTEXT_REF_UNRESOLVABLE,
                        message="Attachment context ref could not be resolved.",
                        status_code=404,
                    )
                target_conversation = self.conversation_repo.get_by_id(attachment["conversation_id"])
                if (
                    target_conversation is None
                    or target_conversation["workspace_id"] != workspace["workspace_id"]
                ):
                    raise AppError(
                        code=CROSS_WORKSPACE_RESOURCE_ACCESS,
                        message="Attachment context ref crosses workspace boundary.",
                        status_code=404,
                    )
                if not attachment.get("promoted_workspace_source_id"):
                    raise AppError(
                        code=ATTACHMENT_NOT_SEARCHABLE,
                        message="Attachment has not been promoted into the workspace evidence store.",
                        status_code=409,
                    )
                attachment_ids.append(resource_id)
                promoted_source_id = str(attachment["promoted_workspace_source_id"])
                if promoted_source_id not in scoped_source_ids:
                    scoped_source_ids.append(promoted_source_id)
                continue

        use_all_ready_sources = not scoped_source_ids
        if use_all_ready_sources:
            for source in self.source_repo.list_for_workspace(workspace["workspace_id"]):
                if source["business_status"] == "active" and source["ingestion_status"] == "ready":
                    scoped_source_ids.append(source["workspace_source_id"])

        if not scoped_source_ids:
            raise AppError(
                code=SOURCE_SCOPE_EMPTY,
                message="No ready workspace source is available for this query.",
                status_code=409,
            )

        document_ids = []
        for source_id in scoped_source_ids:
            source = self.source_repo.get_by_id(source_id)
            if source and source.get("document_id"):
                document_ids.append(str(source["document_id"]))
            else:
                warnings.append(f"SOURCE_DOCUMENT_MAPPING_MISSING:{source_id}")

        return ResolvedContext(
            workspace_id=workspace["workspace_id"],
            conversation_id=conversation["conversation_id"],
            source_scope=SourceScope(
                workspace_source_ids=scoped_source_ids,
                document_ids=document_ids,
                use_all_ready_sources=use_all_ready_sources,
            ),
            explicit_message_ids=explicit_message_ids,
            history_message_ids=[],
            attachment_ids=attachment_ids,
            warnings=warnings,
        )

    def resolve_source_scope_only(
        self,
        *,
        workspace_id: str,
        explicit_workspace_source_ids: list[str] | None = None,
    ) -> SourceScope:
        workspace = self.access_guard.require_workspace(workspace_id)
        scoped_source_ids: list[str] = []
        for source_id in explicit_workspace_source_ids or []:
            source = self.source_repo.get_by_id(source_id)
            if source is None:
                raise AppError(
                    code=CONTEXT_REF_UNRESOLVABLE,
                    message="Explicit source scope could not be resolved.",
                    status_code=404,
                )
            if source["workspace_id"] != workspace["workspace_id"]:
                raise AppError(
                    code=CROSS_WORKSPACE_RESOURCE_ACCESS,
                    message="Explicit source scope does not belong to this workspace.",
                    status_code=404,
                )
            if source["business_status"] != "active" or source["ingestion_status"] != "ready":
                raise AppError(
                    code=CONTEXT_REF_UNRESOLVABLE,
                    message="Explicit source scope is not ready for retrieval.",
                    status_code=409,
                )
            if source_id not in scoped_source_ids:
                scoped_source_ids.append(source_id)

        use_all_ready_sources = not scoped_source_ids
        if use_all_ready_sources:
            for source in self.source_repo.list_for_workspace(workspace["workspace_id"]):
                if source["business_status"] == "active" and source["ingestion_status"] == "ready":
                    scoped_source_ids.append(source["workspace_source_id"])

        if not scoped_source_ids:
            raise AppError(
                code=SOURCE_SCOPE_EMPTY,
                message="No ready workspace source is available for this query.",
                status_code=409,
            )

        document_ids = []
        for source_id in scoped_source_ids:
            source = self.source_repo.get_by_id(source_id)
            if source and source.get("document_id"):
                document_ids.append(str(source["document_id"]))
        return SourceScope(
            workspace_source_ids=scoped_source_ids,
            document_ids=document_ids,
            use_all_ready_sources=use_all_ready_sources,
        )
